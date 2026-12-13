"""Get and check the trained model files that Git does not store.

Model weights (``model.keras``) are git-ignored; only each version's ``metadata.json`` is committed.
This module records the expected size and SHA-256 of each distributed model file, checks a local
copy against them, and installs a copy from a URL or a local file. The file is only put in place
after it has passed the check, so a failed or interrupted download never replaces a good model.

Nothing here runs during API startup: the API only loads a model that is already on disk (and
``FreshnessPredictor`` refuses a registered version whose file fails the checksum).

Usage (from the project root, inside the virtual environment):
    python -m freshness.model_store verify                       # check models/freshness/v3/model.keras
    python -m freshness.model_store fetch --file D:\\path\\model.keras   # copy from USB / shared folder
    python -m freshness.model_store fetch --url https://...      # download (or set RETAILVISION_MODEL_URL)

Exit codes: 0 = verified, 1 = file missing or failed verification, 2 = could not obtain the file.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

MODEL_URL_ENV = "RETAILVISION_MODEL_URL"
CHUNK_BYTES = 1024 * 1024
ALLOWED_SCHEMES = {"https", "http", "file"}  # integrity comes from the SHA-256 check, not the transport


@dataclass(frozen=True)
class ModelArtifact:
    version: str
    filename: str
    size: int
    sha256: str  # lowercase hex


# Expected files, recorded from the copy that produced the reported v3 evaluation
# (reports/freshness/MODEL_CARD.md). A new version must be added here before it can be fetched.
KNOWN_ARTIFACTS: dict[str, ModelArtifact] = {
    "v3": ModelArtifact(
        version="v3",
        filename="model.keras",
        size=17_103_563,
        sha256="b5a7c245426f4330bf13f40f2c0ecf904441a5f186fc5b3271d5df48aeedea41",
    ),
}


class ModelStoreError(RuntimeError):
    """The model file could not be obtained (network, missing source, bad URL)."""


class ModelVerificationError(ModelStoreError):
    """A file did not match the expected size or SHA-256."""


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    status: str  # verified | missing | size_mismatch | checksum_mismatch | metadata_mismatch
    message: str
    sha256: str | None = None


def artifact_for(version: str) -> ModelArtifact:
    try:
        return KNOWN_ARTIFACTS[version]
    except KeyError:
        raise ModelStoreError(
            f"No checksum is recorded for model version {version!r}; known: {', '.join(sorted(KNOWN_ARTIFACTS))}."
        ) from None


def default_model_dir(version: str) -> Path:
    from core.config import get_settings

    return get_settings().models_dir / "freshness" / version


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def check_file(path: Path, artifact: ModelArtifact) -> VerifyResult:
    """Compare one file with the recorded size and SHA-256 (size first: it is cheap)."""
    if not path.is_file():
        return VerifyResult(False, "missing", f"{artifact.filename} for {artifact.version} is missing.")
    size = path.stat().st_size
    if size != artifact.size:
        return VerifyResult(False, "size_mismatch",
                            f"{artifact.filename} is {size:,} bytes; expected {artifact.size:,} bytes.")
    digest = sha256_file(path)
    if digest != artifact.sha256:
        return VerifyResult(False, "checksum_mismatch",
                            f"{artifact.filename} SHA-256 is {digest}; expected {artifact.sha256}.", digest)
    return VerifyResult(True, "verified", f"{artifact.filename} for {artifact.version} matches the recorded SHA-256.",
                        digest)


def verify_model_dir(model_dir: Path, version: str) -> VerifyResult:
    """Check the weights file and that the committed metadata.json is for the same version.

    metadata.json is tracked by Git, so it is compared by content (its version field), not by hash:
    Git may change its line endings on checkout.
    """
    artifact = artifact_for(version)
    result = check_file(model_dir / artifact.filename, artifact)
    if not result.ok:
        return result
    meta_path = model_dir / "metadata.json"
    try:
        meta_version = json.loads(meta_path.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        return VerifyResult(False, "metadata_mismatch", f"{meta_path.name} is missing or unreadable.", result.sha256)
    if meta_version != version:
        return VerifyResult(False, "metadata_mismatch",
                            f"metadata.json is for {meta_version!r}, not {version!r}.", result.sha256)
    return result


def _open_source(url: str | None, file: Path | None, timeout: float) -> tuple[BinaryIO, int | None, str]:
    """Open the download/copy source. Returns (stream, announced length or None, label for messages)."""
    if file is not None:
        if not file.is_file():
            raise ModelStoreError(f"Source file not found: {file}")
        return file.open("rb"), file.stat().st_size, str(file)
    if not url:
        raise ModelStoreError(
            f"No source given. Pass --file PATH (a copy of model.keras) or --url URL, or set {MODEL_URL_ENV}. "
            "No public download location is configured yet; ask the project owner for the file."
        )
    scheme = urllib.parse.urlsplit(url).scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise ModelStoreError(f"Unsupported URL scheme {scheme!r}; use https:// (or file://).")
    request = urllib.request.Request(url, headers={"User-Agent": "RetailVision-model-fetch"})
    try:
        response = urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 - scheme checked above
    except urllib.error.HTTPError as exc:
        raise ModelStoreError(f"Download failed: HTTP {exc.code} {exc.reason}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ModelStoreError(f"Download failed: {reason}") from None
    length = response.headers.get("Content-Length") if hasattr(response, "headers") else None
    return response, int(length) if length and length.isdigit() else None, urllib.parse.urlsplit(url).netloc or url


def _copy_verified(stream: BinaryIO, announced: int | None, artifact: ModelArtifact, target: Path) -> str:
    """Stream into a temporary file next to the target, verify, then atomically move it into place."""
    if announced is not None and announced != artifact.size:
        raise ModelVerificationError(f"Source is {announced:,} bytes; expected {artifact.size:,} bytes. Nothing changed.")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{artifact.filename}.", suffix=".part", dir=target.parent)
    tmp = Path(tmp_name)
    try:
        digest, written = hashlib.sha256(), 0
        with os.fdopen(fd, "wb") as out:
            while chunk := stream.read(CHUNK_BYTES):
                written += len(chunk)
                if written > artifact.size:
                    raise ModelVerificationError(
                        f"Source is larger than the expected {artifact.size:,} bytes. Nothing changed.")
                digest.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if written != artifact.size:
            raise ModelVerificationError(
                f"Received {written:,} of {artifact.size:,} bytes (incomplete transfer). Nothing changed.")
        if digest.hexdigest() != artifact.sha256:
            raise ModelVerificationError(
                f"SHA-256 mismatch: got {digest.hexdigest()}, expected {artifact.sha256}. Nothing changed.")
        os.replace(tmp, target)  # atomic on the same volume; the old file stays until this succeeds
        return digest.hexdigest()
    except BaseException:  # includes Ctrl+C: never leave a partial file behind
        tmp.unlink(missing_ok=True)
        raise
    finally:
        stream.close()


def fetch_model(version: str, *, url: str | None = None, file: Path | None = None,
                model_dir: Path | None = None, force: bool = False, timeout: float = 60.0) -> VerifyResult:
    """Install a verified model file. A valid existing file is kept unless ``force`` is set."""
    artifact = artifact_for(version)
    model_dir = model_dir or default_model_dir(version)
    target = model_dir / artifact.filename
    current = check_file(target, artifact)
    if current.ok and not force:
        return VerifyResult(True, "verified", f"Already present and verified: {target}", current.sha256)
    stream, announced, _label = _open_source(url, file, timeout)
    try:
        digest = _copy_verified(stream, announced, artifact, target)
    except (OSError, http.client.HTTPException) as exc:  # connection reset, timeout, truncated response, disk
        raise ModelStoreError(f"Transfer failed: {exc!r}. Nothing changed.") from None
    return VerifyResult(True, "verified", f"Installed and verified: {target}", digest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m freshness.model_store", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("verify", "fetch", "info"):
        p = sub.add_parser(name)
        p.add_argument("--version", default="v3")
        p.add_argument("--model-dir", type=Path, help="default: models/freshness/<version>")
        if name == "fetch":
            src = p.add_mutually_exclusive_group()
            src.add_argument("--url", default=os.getenv(MODEL_URL_ENV) or None,
                             help=f"https:// or file:// URL (default: ${MODEL_URL_ENV})")
            src.add_argument("--file", type=Path, help="local copy of model.keras, e.g. from a USB drive")
            p.add_argument("--force", action="store_true", help="re-install even if the current file is valid")
            p.add_argument("--timeout", type=float, default=60.0, help="network timeout in seconds")
    args = parser.parse_args(argv)

    try:
        artifact = artifact_for(args.version)
        model_dir = args.model_dir or default_model_dir(args.version)
        if args.command == "info":
            print(f"version:  {artifact.version}\nfile:     {model_dir / artifact.filename}\n"
                  f"size:     {artifact.size:,} bytes\nsha256:   {artifact.sha256}")
            return 0
        if args.command == "verify":
            result = verify_model_dir(model_dir, args.version)
        else:
            result = fetch_model(args.version, url=args.url, file=args.file, model_dir=model_dir,
                                 force=args.force, timeout=args.timeout)
            if result.ok:
                result = verify_model_dir(model_dir, args.version)
    except ModelVerificationError as exc:
        print(f"REJECTED: {exc}", file=sys.stderr)
        return 1
    except ModelStoreError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(("OK: " if result.ok else "FAILED: ") + result.message, file=sys.stdout if result.ok else sys.stderr)
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
