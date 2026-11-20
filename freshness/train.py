"""Train and evaluate freshness classifiers on FruQ-DB with leave-one-item-out validation.

Candidates (all use a balanced, standardised multinomial logistic-regression head):
  hist   - HSV colour histogram (non-deep baseline)
  mnv3s  - frozen ImageNet MobileNetV3Small features
  mnv3l  - frozen ImageNet MobileNetV3Large features

Every fold holds out one of the 13 physical items, so scores measure generalisation to
produce the model has never seen, not recall of near-duplicate time-lapse frames.

Usage:
  python -m freshness.train evaluate            # compare all candidates, write report
  python -m freshness.train export mnv3l        # fit on all data, save Keras model
"""

import argparse
import json
import logging
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from core.config import PROJECT_ROOT
from core.logging_config import setup_logging
from freshness import CLASS_NAMES, IMAGE_SIZE
from freshness.dataset import label_indices, leave_one_item_out, load_manifest
from freshness.preprocessing import load_image, to_model_input
from freshness.scoring import freshness_score

logger = logging.getLogger(__name__)

SEED = 42
FEATURE_CACHE_DIR = PROJECT_ROOT / "data" / "processed" / "features"
REPORT_DIR = PROJECT_ROOT / "reports" / "freshness"
MODEL_DIR = PROJECT_ROOT / "models" / "freshness"
BACKBONES = {"mnv3s": "MobileNetV3Small", "mnv3l": "MobileNetV3Large"}
CANDIDATES = ("hist", "mnv3s", "mnv3l")
ROTTEN, FRESH = CLASS_NAMES.index("Rotten"), CLASS_NAMES.index("Fresh")


def build_backbone(kind: str):
    import tensorflow as tf

    cls = getattr(tf.keras.applications, BACKBONES[kind])
    return cls(include_top=False, pooling="avg", input_shape=(*IMAGE_SIZE, 3), weights="imagenet")


def load_pixels(paths: list[str]) -> np.ndarray:
    return np.stack([to_model_input(load_image(p)) for p in paths])


def hist_features(pixels: np.ndarray) -> np.ndarray:
    import cv2

    feats = []
    for img in pixels.astype(np.uint8):
        hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
        h = cv2.calcHist([hsv], [0, 1, 2], None, [8, 8, 8], [0, 180, 0, 256, 0, 256]).flatten()
        feats.append(h / h.sum())
    return np.array(feats, dtype=np.float32)


def extract_features(kind: str, df: pd.DataFrame) -> np.ndarray:
    """Compute (or load cached) features in manifest order."""
    cache = FEATURE_CACHE_DIR / f"{kind}.npz"
    if cache.exists():
        data = np.load(cache, allow_pickle=False)
        if list(data["paths"]) == list(df["path"]):
            return data["features"]
    logger.info("Extracting %s features for %d images", kind, len(df))
    pixels = load_pixels(list(df["abs_path"]))
    feats = hist_features(pixels) if kind == "hist" else build_backbone(kind).predict(pixels, batch_size=64, verbose=0)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, features=feats, paths=df["path"].to_numpy(dtype=str))
    return feats


def make_classifier():
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(C=0.1, class_weight="balanced", max_iter=3000, random_state=SEED),
    )


def summarise(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=range(len(CLASS_NAMES)), zero_division=0)
    cm = confusion_matrix(y_true, y_pred, labels=range(len(CLASS_NAMES)))
    rotten_total = int((y_true == ROTTEN).sum())
    return {
        "n": int(len(y_true)),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "per_class": {
            name: {"precision": round(float(p[i]), 4), "recall": round(float(r[i]), 4),
                   "f1": round(float(f[i]), 4), "support": int(s[i])}
            for i, name in enumerate(CLASS_NAMES)
        },
        "confusion_matrix": {"labels": list(CLASS_NAMES), "rows_true_cols_pred": cm.tolist()},
        # Safety-critical error: spoiled produce reported as fresh.
        "rotten_predicted_fresh_rate": round(int(cm[ROTTEN, FRESH]) / rotten_total, 4) if rotten_total else None,
    }


def evaluate_candidate(kind: str, df: pd.DataFrame) -> dict:
    X, y = extract_features(kind, df), label_indices(df["label"])
    probs = np.zeros((len(y), len(CLASS_NAMES)))
    per_item = {}
    for item, tr, te in leave_one_item_out(df):
        clf = make_classifier().fit(X[tr], y[tr])
        probs[te] = clf.predict_proba(X[te])
        per_item[item] = round(float(accuracy_score(y[te], probs[te].argmax(axis=1))), 4)
    result = summarise(y, probs.argmax(axis=1))
    result["per_held_out_item_accuracy"] = per_item
    # Sanity check for the heuristic score: on unseen items it should order Fresh > Mild > Rotten.
    scores = freshness_score(probs)
    result["heuristic_score_by_true_class"] = {
        name: {"mean": round(float(scores[y == i].mean()), 1),
               "p10": round(float(np.percentile(scores[y == i], 10)), 1),
               "p90": round(float(np.percentile(scores[y == i], 90)), 1)}
        for i, name in enumerate(CLASS_NAMES)
    }
    return result


def evaluate(candidates=CANDIDATES) -> dict:
    df = load_manifest()
    report = {
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": "FruQ-DB (Zenodo 10.5281/zenodo.7224690), manifest data/annotations/fruqdb_manifest.csv",
        "protocol": "leave-one-item-out over 13 physical items; predictions pooled across folds",
        "classifier": "StandardScaler + LogisticRegression(C=0.1, class_weight=balanced)",
        "seed": SEED,
        "results": {},
    }
    for kind in candidates:
        report["results"][kind] = evaluate_candidate(kind, df)
        r = report["results"][kind]
        logger.info("%-6s acc=%.3f macroF1=%.3f rotten->fresh=%.3f", kind, r["accuracy"], r["macro_f1"],
                    r["rotten_predicted_fresh_rate"])
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def export(kind: str, version: str = "v1") -> Path:
    """Fit the head on all items and save one Keras model: backbone -> softmax.

    The StandardScaler + logistic regression is linear, so it is folded exactly into a
    Dense softmax layer, giving a single self-contained .keras file for inference.
    """
    import tensorflow as tf

    if kind not in BACKBONES:
        raise ValueError(f"Only backbone candidates can be exported: {list(BACKBONES)}")
    df = load_manifest()
    X, y = extract_features(kind, df), label_indices(df["label"])
    clf = make_classifier().fit(X, y)
    scaler, lr = clf.named_steps["standardscaler"], clf.named_steps["logisticregression"]
    kernel = (lr.coef_ / scaler.scale_).T
    bias = lr.intercept_ - (lr.coef_ * scaler.mean_ / scaler.scale_).sum(axis=1)

    backbone = build_backbone(kind)
    head = tf.keras.layers.Dense(len(CLASS_NAMES), activation="softmax", name="freshness_head")
    model = tf.keras.Sequential([tf.keras.Input((*IMAGE_SIZE, 3)), backbone, head], name=f"freshness_{kind}")
    head.set_weights([kernel.astype(np.float32), bias.astype(np.float32)])

    # The folded Keras head must reproduce the sklearn probabilities on cached features.
    keras_probs = head(X[:256].astype(np.float32)).numpy()
    max_diff = float(np.abs(keras_probs - clf.predict_proba(X[:256])).max())
    if max_diff > 1e-4:
        raise RuntimeError(f"Folded head disagrees with sklearn (max diff {max_diff})")

    out = MODEL_DIR / version
    out.mkdir(parents=True, exist_ok=True)
    model.save(out / "model.keras")
    eval_report = json.loads((REPORT_DIR / "evaluation.json").read_text(encoding="utf-8"))
    metadata = {
        "version": version,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "backbone": BACKBONES[kind],
        "class_names": list(CLASS_NAMES),
        "display_names": {"Fresh": "Fresh", "Mild": "Semi-Fresh", "Rotten": "Rotten"},
        "input": {"size": list(IMAGE_SIZE), "channels": "RGB", "range": "0-255 float",
                  "resize": "letterbox on white, bilinear"},
        "trained_on": {"dataset": "FruQ-DB", "images": int(len(df)), "items": int(df["item"].nunique()),
                       "products": sorted(df["product"].unique().tolist())},
        "head_fold_max_abs_diff": max_diff,
        "cross_validation": eval_report["results"].get(kind),
        "environment": {"python": platform.python_version(), "tensorflow": tf.__version__},
        "seed": SEED,
    }
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    logger.info("Saved %s (head fold diff %.2e)", out / "model.keras", max_diff)
    return out


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    ev = sub.add_parser("evaluate")
    ev.add_argument("--candidates", nargs="+", default=list(CANDIDATES), choices=CANDIDATES)
    ex = sub.add_parser("export")
    ex.add_argument("kind", choices=list(BACKBONES))
    ex.add_argument("--version", default="v1")
    args = parser.parse_args()
    if args.cmd == "evaluate":
        evaluate(args.candidates)
    else:
        export(args.kind, args.version)


if __name__ == "__main__":
    main()
