"""Model weight distribution: checksum verification, safe install, and refusal of bad files."""

import hashlib
import http.server
import io
import json
import threading
from functools import partial
from pathlib import Path

import pytest

from freshness import model_store
from freshness.model_store import (
    KNOWN_ARTIFACTS,
    ModelArtifact,
    ModelStoreError,
    ModelVerificationError,
    fetch_model,
    verify_model_dir,
)

PAYLOAD = b"retailvision test weights " * 4000  # ~100 KB, several read chunks with a small CHUNK_BYTES


@pytest.fixture
def artifact(monkeypatch):
    """Register a small fake version 'vt' so the mechanism is tested without touching real weights."""
    art = ModelArtifact("vt", "model.keras", len(PAYLOAD), hashlib.sha256(PAYLOAD).hexdigest())
    monkeypatch.setitem(KNOWN_ARTIFACTS, "vt", art)
    monkeypatch.setattr(model_store, "CHUNK_BYTES", 8192)
    return art


@pytest.fixture
def model_dir(tmp_path):
    d = tmp_path / "models" / "freshness" / "vt"
    d.mkdir(parents=True)
    (d / "metadata.json").write_text(json.dumps({"version": "vt"}))
    return d


def source_file(tmp_path, data: bytes, name="source.keras") -> Path:
    p = tmp_path / name
    p.write_bytes(data)
    return p


def leftovers(d: Path) -> list[str]:
    return [p.name for p in d.iterdir() if p.name.endswith(".part")]


@pytest.fixture
def http_dir(tmp_path):
    """A real local HTTP server (no internet) serving files from a directory."""
    root = tmp_path / "served"
    root.mkdir()
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *a, **k: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield root, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


# ---------------------------------------------------------------- the real v3 file

@pytest.mark.skipif(not (model_store.default_model_dir("v3") / "model.keras").exists(),
                    reason="model v3 weights not installed (python -m freshness.model_store fetch)")
def test_real_v3_model_matches_recorded_checksum():  # present but wrong -> fails, never skipped
    result = verify_model_dir(model_store.default_model_dir("v3"), "v3")
    assert result.ok, result.message
    assert result.sha256 == KNOWN_ARTIFACTS["v3"].sha256


def test_recorded_v3_values_are_well_formed():
    art = KNOWN_ARTIFACTS["v3"]
    assert art.filename == "model.keras" and art.size > 1_000_000
    assert len(art.sha256) == 64 and art.sha256 == art.sha256.lower()


# ---------------------------------------------------------------- successful installs

def test_fetch_from_local_file_installs_and_verifies(artifact, model_dir, tmp_path):
    result = fetch_model("vt", file=source_file(tmp_path, PAYLOAD), model_dir=model_dir)
    assert result.ok and "Installed" in result.message
    assert (model_dir / "model.keras").read_bytes() == PAYLOAD
    assert verify_model_dir(model_dir, "vt").ok
    assert leftovers(model_dir) == []


def test_fetch_from_file_url(artifact, model_dir, tmp_path):
    url = source_file(tmp_path, PAYLOAD).as_uri()
    assert fetch_model("vt", url=url, model_dir=model_dir).ok
    assert (model_dir / "model.keras").read_bytes() == PAYLOAD


def test_fetch_over_http(artifact, model_dir, http_dir):
    root, base = http_dir
    (root / "model.keras").write_bytes(PAYLOAD)
    assert fetch_model("vt", url=f"{base}/model.keras", model_dir=model_dir).ok
    assert (model_dir / "model.keras").read_bytes() == PAYLOAD


def test_valid_existing_file_is_kept_without_opening_source(artifact, model_dir, tmp_path):
    (model_dir / "model.keras").write_bytes(PAYLOAD)
    result = fetch_model("vt", file=tmp_path / "does-not-exist", model_dir=model_dir)
    assert result.ok and "Already present" in result.message


def test_invalid_existing_file_is_replaced_by_verified_copy(artifact, model_dir, tmp_path):
    (model_dir / "model.keras").write_bytes(b"damaged")
    assert fetch_model("vt", file=source_file(tmp_path, PAYLOAD), model_dir=model_dir).ok
    assert (model_dir / "model.keras").read_bytes() == PAYLOAD


# ---------------------------------------------------------------- rejected sources

def corrupted(data: bytes) -> bytes:
    return data[:100] + bytes([data[100] ^ 0xFF]) + data[101:]  # same size, one byte changed


@pytest.mark.parametrize("bad", [corrupted(PAYLOAD), PAYLOAD[:-10], PAYLOAD + b"extra"],
                         ids=["checksum", "truncated", "oversized"])
def test_bad_source_is_rejected_and_nothing_installed(artifact, model_dir, tmp_path, bad):
    with pytest.raises(ModelVerificationError, match="Nothing changed"):
        fetch_model("vt", file=source_file(tmp_path, bad), model_dir=model_dir)
    assert not (model_dir / "model.keras").exists()
    assert leftovers(model_dir) == []


@pytest.mark.parametrize("bad", [corrupted(PAYLOAD), PAYLOAD[:-10]], ids=["checksum", "truncated"])
def test_forced_bad_download_never_replaces_valid_model(artifact, model_dir, http_dir, bad):
    (model_dir / "model.keras").write_bytes(PAYLOAD)
    root, base = http_dir
    (root / "model.keras").write_bytes(bad)
    with pytest.raises(ModelVerificationError):
        fetch_model("vt", url=f"{base}/model.keras", model_dir=model_dir, force=True)
    assert (model_dir / "model.keras").read_bytes() == PAYLOAD
    assert leftovers(model_dir) == []


def test_interrupted_transfer_leaves_existing_file_and_no_partial(artifact, model_dir, monkeypatch):
    (model_dir / "model.keras").write_bytes(b"old file")

    class Interrupted(io.BytesIO):
        def read(self, n=-1):
            if self.tell() >= 20_000:
                raise ConnectionResetError("connection reset by peer")
            return super().read(n)

    monkeypatch.setattr(model_store, "_open_source", lambda *a: (Interrupted(PAYLOAD), None, "test"))
    with pytest.raises(ModelStoreError, match="Transfer failed"):
        fetch_model("vt", url="https://example.invalid/m", model_dir=model_dir)
    assert (model_dir / "model.keras").read_bytes() == b"old file"
    assert leftovers(model_dir) == []


def test_http_404_is_a_clear_error(artifact, model_dir, http_dir):
    _, base = http_dir
    with pytest.raises(ModelStoreError, match="HTTP 404"):
        fetch_model("vt", url=f"{base}/missing.keras", model_dir=model_dir)
    assert not (model_dir / "model.keras").exists()


def test_unreachable_server_is_a_clear_error(artifact, model_dir):
    with pytest.raises(ModelStoreError, match="Download failed"):
        fetch_model("vt", url="http://127.0.0.1:1/model.keras", model_dir=model_dir, timeout=5)


@pytest.mark.parametrize("kwargs, message", [
    ({}, "No source given"),
    ({"url": "ftp://host/model.keras"}, "Unsupported URL scheme"),
    ({"file": Path("Z:/no/such/file.keras")}, "Source file not found"),
])
def test_missing_or_unsupported_source(artifact, model_dir, kwargs, message):
    with pytest.raises(ModelStoreError, match=message):
        fetch_model("vt", model_dir=model_dir, **kwargs)


def test_unknown_version_is_refused(model_dir):
    with pytest.raises(ModelStoreError, match="No checksum is recorded"):
        fetch_model("v99", file=Path("x"), model_dir=model_dir)


def test_verify_reports_missing_and_metadata_mismatch(artifact, model_dir):
    assert verify_model_dir(model_dir, "vt").status == "missing"
    (model_dir / "model.keras").write_bytes(PAYLOAD)
    (model_dir / "metadata.json").write_text(json.dumps({"version": "v2"}))
    assert verify_model_dir(model_dir, "vt").status == "metadata_mismatch"


# ---------------------------------------------------------------- command line

def test_cli_exit_codes(artifact, model_dir, tmp_path, capsys):
    common = ["--version", "vt", "--model-dir", str(model_dir)]
    assert model_store.main(["verify", *common]) == 1                      # missing
    assert model_store.main(["fetch", *common, "--url", ""]) == 2           # no source configured
    bad = source_file(tmp_path, corrupted(PAYLOAD), "bad.keras")
    assert model_store.main(["fetch", *common, "--file", str(bad)]) == 1    # rejected
    good = source_file(tmp_path, PAYLOAD, "good.keras")
    assert model_store.main(["fetch", *common, "--file", str(good)]) == 0
    assert model_store.main(["verify", *common]) == 0
    assert "REJECTED" in capsys.readouterr().err


# ---------------------------------------------------------------- loader refuses an unverified distributed model

def test_predictor_refuses_registered_version_with_wrong_weights(artifact, model_dir):
    from freshness import CLASS_NAMES
    from freshness.inference import FreshnessPredictor, ModelNotAvailableError

    (model_dir / "metadata.json").write_text(json.dumps({"version": "vt", "class_names": list(CLASS_NAMES)}))
    (model_dir / "model.keras").write_bytes(corrupted(PAYLOAD))
    with pytest.raises(ModelNotAvailableError, match="failed verification"):
        FreshnessPredictor(model_dir)


def test_missing_model_message_explains_how_to_get_it(tmp_path):
    from freshness.inference import FreshnessPredictor, ModelNotAvailableError

    with pytest.raises(ModelNotAvailableError, match="freshness.model_store fetch"):
        FreshnessPredictor(tmp_path / "absent")
