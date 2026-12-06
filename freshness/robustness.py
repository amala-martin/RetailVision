"""Offline robustness check of a trained freshness model (default: v3).

Measures how STABLE the model's answer is when the same photo is degraded (blur, heavy JPEG
compression, low resolution, darkness, rotation) and how often non-produce photos are rejected.

Important: the produce images come from the training datasets, which the exported model has
seen. So this measures stability under degradation, NOT accuracy; it is offline evaluation,
not real-world validation.

Usage:
  python -m freshness.robustness --non-produce-dir C:\\Windows\\Web    # any folder of non-produce photos
"""

import argparse
import io
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from core.config import get_settings
from core.logging_config import setup_logging
from freshness.dataset import load_dataset
from freshness.inference import DEFAULT_MODEL_VERSION, FreshnessPredictor
from freshness.preprocessing import ImageValidationError
from freshness.train import REPORT_DIR, SEED

logger = logging.getLogger(__name__)
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def _jpeg(img: Image.Image, quality: int = 92, exif: Image.Exif | None = None) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, **({"exif": exif} if exif is not None else {}))
    return buf.getvalue()


def _rotated_with_exif_tag(img: Image.Image) -> bytes:
    """Pixels stored sideways plus Orientation=6, as many phones save photos: should match the clean result."""
    exif = Image.Exif()
    exif[0x0112] = 6
    return _jpeg(img.rotate(90, expand=True), exif=exif)


DEGRADATIONS = {
    "clean": lambda im: _jpeg(im),
    "blur_r3": lambda im: _jpeg(im.filter(ImageFilter.GaussianBlur(3))),
    "blur_r8": lambda im: _jpeg(im.filter(ImageFilter.GaussianBlur(8))),
    "jpeg_q10": lambda im: _jpeg(im, quality=10),
    "low_res_80px": lambda im: _jpeg(im.resize((80, max(64, round(80 * im.height / im.width))))),
    "dark_40pct": lambda im: _jpeg(ImageEnhance.Brightness(im).enhance(0.4)),
    "rotated_exif_tagged": _rotated_with_exif_tag,
    "rotated_90_no_tag": lambda im: _jpeg(im.rotate(90, expand=True)),
}


def _sample(n_per_dataset: int) -> list[tuple[str, str]]:
    afn = load_dataset("agrifreshnet")
    afn = afn[afn["is_eval"]]
    fq = load_dataset("fruqdb")
    supported = set(afn["product"])
    fq_sup = fq[fq["product"].isin(supported)]
    rows = [("agrifreshnet", p) for p in afn.sample(n_per_dataset, random_state=SEED)["abs_path"]]
    rows += [("fruqdb", p) for p in fq_sup.sample(n_per_dataset, random_state=SEED)["abs_path"]]
    return rows


def run(version: str, n_per_dataset: int, non_produce_dir: Path | None) -> dict:
    predictor = FreshnessPredictor(get_settings().models_dir / "freshness" / version)
    rows = _sample(n_per_dataset)
    results: dict[str, list] = {name: [] for name in DEGRADATIONS}
    for _, path in rows:
        img = Image.open(path).convert("RGB")
        for name, fn in DEGRADATIONS.items():
            results[name].append(predictor.predict(fn(img)))
    clean = results["clean"]
    report_rows = {}
    for name, res in results.items():
        report_rows[name] = {
            "rejected_as_unrecognised": round(float(np.mean([r.product_recognised is False for r in res])), 4),
            "same_condition_as_clean": round(float(np.mean([r.condition == c.condition for r, c in zip(res, clean)])), 4),
            "same_product_as_clean": round(float(np.mean([r.suggested_product == c.suggested_product
                                                          for r, c in zip(res, clean)])), 4),
            "mean_abs_score_change": round(float(np.mean([abs(r.freshness_score - c.freshness_score)
                                                         for r, c in zip(res, clean)])), 2),
        }
    report = {
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_version": predictor.version,
        "kind": "offline robustness/stability check (NOT accuracy; images were in the model's training data)",
        "n_supported_images": len(rows),
        "degradations_vs_clean": report_rows,
    }
    if non_produce_dir is not None:
        files = sorted({p.resolve() for p in non_produce_dir.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES})
        outcomes = []
        for p in files:
            try:
                outcomes.append(predictor.predict(p).product_recognised is False)
            except ImageValidationError:
                continue  # unreadable/too small: rejected earlier, not counted
        report["non_produce"] = {
            "source": "local folder of non-produce photos/wallpapers (landscapes, abstract art); folder name not "
                      "recorded to avoid storing local paths",
            "n": len(outcomes),
            "rejected_as_unrecognised": round(float(np.mean(outcomes)), 4) if outcomes else None,
        }
    out = REPORT_DIR / f"robustness_{predictor.version}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Wrote %s", out)
    return report


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", default=DEFAULT_MODEL_VERSION)
    parser.add_argument("--n", type=int, default=150, help="supported images sampled per dataset")
    parser.add_argument("--non-produce-dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.version, args.n, args.non_produce_dir), indent=2))


if __name__ == "__main__":
    main()
