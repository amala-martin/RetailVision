"""Train and evaluate freshness (and product) classifiers with leakage-safe validation.

Candidates (each a frozen ImageNet backbone or colour histogram, followed by a balanced,
standardised multinomial logistic-regression head):
  hist   - HSV colour histogram (non-deep baseline)
  mnv3s  - MobileNetV3Small        mnv3l - MobileNetV3Large        effb0 - EfficientNetB0

Experiments (see freshness/dataset.py for the split rules):
  within    - grouped CV inside one dataset (FruQ-DB: leave-one-item-out;
              AgriFreshNET: 5-fold by capture session, tested on original photos only)
  cross     - train on all of one dataset, test on the other (domain shift)
  combined  - grouped CV on the target dataset with all of the other dataset added to training

Usage:
  python -m freshness.train evaluate --dataset agrifreshnet
  python -m freshness.train evaluate --dataset fruqdb --candidates hist mnv3s
  python -m freshness.train export mnv3s --train-on agrifreshnet fruqdb --version v2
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
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from core.config import PROJECT_ROOT
from core.logging_config import setup_logging
from freshness import CLASS_NAMES, IMAGE_SIZE
from freshness.dataset import DATASETS, grouped_folds, label_indices, load_dataset
from freshness.preprocessing import load_image, to_model_input
from freshness.scoring import freshness_score

logger = logging.getLogger(__name__)

SEED = 42
FEATURE_CACHE_DIR = PROJECT_ROOT / "data" / "processed" / "features"
REPORT_DIR = PROJECT_ROOT / "reports" / "freshness"
MODEL_DIR = PROJECT_ROOT / "models" / "freshness"
BACKBONES = {"mnv3s": "MobileNetV3Small", "mnv3l": "MobileNetV3Large", "effb0": "EfficientNetB0"}
CANDIDATES = ("hist", "mnv3s", "mnv3l", "effb0")
ROTTEN, FRESH = CLASS_NAMES.index("Rotten"), CLASS_NAMES.index("Fresh")
BATCH = 128


# ---------------------------------------------------------------- features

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


def _cache_path(dataset: str, kind: str) -> Path:
    return FEATURE_CACHE_DIR / f"{dataset}_{kind}.npz"


def _load_cache(dataset: str, kind: str, paths: list[str]) -> np.ndarray | None:
    cache = _cache_path(dataset, kind)
    if cache.exists():
        data = np.load(cache, allow_pickle=False)
        if list(data["paths"]) == paths:
            return data["features"]
    return None


def extract_features(df: pd.DataFrame, kinds) -> dict[str, np.ndarray]:
    """Features for one dataset frame, in row order, cached per (dataset, kind).

    Images are decoded once per batch and passed to every backbone still missing,
    so memory stays bounded and JPEGs are not re-read per model.
    """
    dataset = df["dataset"].iloc[0]
    paths = list(df["path"])
    out = {k: f for k in kinds if (f := _load_cache(dataset, k, paths)) is not None}
    todo = [k for k in kinds if k not in out]
    if not todo:
        return out
    logger.info("Extracting %s features for %d %s images", todo, len(df), dataset)
    models = {k: build_backbone(k) for k in todo if k != "hist"}
    parts = {k: [] for k in todo}
    abs_paths = list(df["abs_path"])
    for start in range(0, len(abs_paths), BATCH):
        pixels = load_pixels(abs_paths[start:start + BATCH])
        for k in todo:
            parts[k].append(hist_features(pixels) if k == "hist" else models[k].predict(pixels, verbose=0))
        if (start // BATCH) % 20 == 0:
            logger.info("  %d / %d", min(start + BATCH, len(abs_paths)), len(abs_paths))
    FEATURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for k in todo:
        out[k] = np.concatenate(parts[k]).astype(np.float32)
        np.savez_compressed(_cache_path(dataset, k), features=out[k], paths=np.array(paths, dtype=str))
    return out


# ---------------------------------------------------------------- metrics

def make_classifier():
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(C=0.1, class_weight="balanced", max_iter=3000, random_state=SEED),
    )


def expected_calibration_error(probs: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    conf, pred = probs.max(axis=1), probs.argmax(axis=1)
    edges = np.linspace(0, 1, bins + 1)
    ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            ece += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return float(ece)


def summarise(y_true: np.ndarray, y_pred: np.ndarray, names=CLASS_NAMES) -> dict:
    labels = range(len(names))
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, zero_division=0)
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    return {
        "n": int(len(y_true)),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0)), 4),
        "per_class": {
            name: {"precision": round(float(p[i]), 4), "recall": round(float(r[i]), 4),
                   "f1": round(float(f[i]), 4), "support": int(s[i])}
            for i, name in enumerate(names)
        },
        "confusion_matrix": {"labels": list(names), "rows_true_cols_pred": cm.tolist()},
    }


def freshness_report(y: np.ndarray, probs: np.ndarray, products: np.ndarray | None = None) -> dict:
    result = summarise(y, probs.argmax(axis=1))
    cm = np.array(result["confusion_matrix"]["rows_true_cols_pred"])
    rotten_total = int((y == ROTTEN).sum())
    # Safety-critical error: spoiled produce reported as fresh.
    result["rotten_predicted_fresh_rate"] = round(int(cm[ROTTEN, FRESH]) / rotten_total, 4) if rotten_total else None
    result["probability_ece"] = round(expected_calibration_error(probs, y), 4)
    scores = freshness_score(probs)
    result["heuristic_score"] = {
        "by_true_class": {
            name: {"mean": round(float(scores[y == i].mean()), 1),
                   "p10": round(float(np.percentile(scores[y == i], 10)), 1),
                   "p90": round(float(np.percentile(scores[y == i], 90)), 1)}
            for i, name in enumerate(CLASS_NAMES) if (y == i).any()
        },
        # How well the 0-100 score alone ranks produce (1.0 = perfect ordering).
        "auc_fresh_vs_rest": round(float(roc_auc_score(y == FRESH, scores)), 4) if 0 < (y == FRESH).sum() < len(y) else None,
        "auc_rotten_vs_rest": round(float(roc_auc_score(y == ROTTEN, -scores)), 4) if 0 < rotten_total < len(y) else None,
    }
    if products is not None:
        result["per_product"] = {
            p: {"n": int((products == p).sum()),
                "accuracy": round(float(accuracy_score(y[products == p], probs[products == p].argmax(axis=1))), 4),
                "macro_f1": round(float(f1_score(y[products == p], probs[products == p].argmax(axis=1),
                                                 labels=range(3), average="macro", zero_division=0)), 4)}
            for p in sorted(set(products))
        }
    return result


def _log(tag: str, r: dict) -> None:
    logger.info("%-34s acc=%.3f macroF1=%.3f rotten->fresh=%s ece=%.3f", tag, r["accuracy"], r["macro_f1"],
                r["rotten_predicted_fresh_rate"], r["probability_ece"])


# ---------------------------------------------------------------- experiments

def run_within(df: pd.DataFrame, feats: dict, kinds) -> dict:
    y, products = label_indices(df["label"]), df["product"].to_numpy()
    product_names = sorted(set(products))
    yp = np.array([product_names.index(p) for p in products])
    folds = list(grouped_folds(df))
    results = {}
    for kind in kinds:
        X = feats[kind]
        probs = np.full((len(df), len(CLASS_NAMES)), np.nan)
        prod_pred = np.full(len(df), -1)
        for _, tr, te in folds:
            probs[te] = make_classifier().fit(X[tr], y[tr]).predict_proba(X[te])
            if len(product_names) > 1 and df["dataset"].iloc[0] == "agrifreshnet":
                prod_pred[te] = make_classifier().fit(X[tr], yp[tr]).predict(X[te])
        ev = df["is_eval"].to_numpy()
        r = freshness_report(y[ev], probs[ev], products[ev])
        if (prod_pred[ev] >= 0).all():
            r["product_identification"] = summarise(yp[ev], prod_pred[ev], names=product_names)
        results[kind] = r
        _log(f"within/{kind}", r)
    return results


def run_cross(train_df, train_feats, test_df, test_feats, kinds) -> dict:
    results = {}
    ev = test_df["is_eval"].to_numpy()
    for kind in kinds:
        clf = make_classifier().fit(train_feats[kind], label_indices(train_df["label"]))
        probs = clf.predict_proba(test_feats[kind][ev])
        r = freshness_report(label_indices(test_df["label"])[ev], probs, test_df["product"].to_numpy()[ev])
        results[kind] = r
        _log(f"cross {train_df['dataset'].iloc[0]}->{test_df['dataset'].iloc[0]}/{kind}", r)
    return results


def run_combined(target_df, target_feats, extra_df, extra_feats, kinds) -> dict:
    y = label_indices(target_df["label"])
    y_extra = label_indices(extra_df["label"])
    folds = list(grouped_folds(target_df))
    results = {}
    for kind in kinds:
        probs = np.full((len(target_df), len(CLASS_NAMES)), np.nan)
        for _, tr, te in folds:
            X_tr = np.concatenate([target_feats[kind][tr], extra_feats[kind]])
            y_tr = np.concatenate([y[tr], y_extra])
            probs[te] = make_classifier().fit(X_tr, y_tr).predict_proba(target_feats[kind][te])
        ev = target_df["is_eval"].to_numpy()
        r = freshness_report(y[ev], probs[ev], target_df["product"].to_numpy()[ev])
        results[kind] = r
        _log(f"combined (+{extra_df['dataset'].iloc[0]})/{kind}", r)
    return results


def evaluate(dataset: str, kinds=CANDIDATES, with_other: bool = True) -> dict:
    df = load_dataset(dataset)
    feats = extract_features(df, kinds)
    report = {
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": dataset,
        "protocol": {
            "fruqdb": "leave-one-item-out over 13 physical items",
            "agrifreshnet": "5-fold StratifiedGroupKFold by capture session; augmented copies train-only; "
                            "metrics on original photos",
        }[dataset],
        "classifier": "StandardScaler + LogisticRegression(C=0.1, class_weight=balanced)",
        "seed": SEED,
        "n_eval_images": int(df["is_eval"].sum()),
        "within": run_within(df, feats, kinds),
    }
    if with_other:
        other = next(d for d in DATASETS if d != dataset)
        odf = load_dataset(other)
        ofeats = extract_features(odf, kinds)
        report[f"cross_train_on_{other}"] = run_cross(odf, ofeats, df, feats, kinds)
        report[f"combined_plus_{other}"] = run_combined(df, feats, odf, ofeats, kinds)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / f"evaluation_{dataset}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


# ---------------------------------------------------------------- export

def _fold_head(clf) -> tuple[np.ndarray, np.ndarray]:
    """Fold StandardScaler + LogisticRegression into one Dense layer's (kernel, bias)."""
    scaler, lr = clf.named_steps["standardscaler"], clf.named_steps["logisticregression"]
    kernel = (lr.coef_ / scaler.scale_).T
    bias = lr.intercept_ - (lr.coef_ * scaler.mean_ / scaler.scale_).sum(axis=1)
    return kernel.astype(np.float32), bias.astype(np.float32)


def export(kind: str, train_on=("agrifreshnet",), version: str = "v2", product_head: bool = True,
           freshness_temperature: float | None = None, unsupported_check: dict | None = None,
           calibration: dict | None = None) -> Path:
    """Fit heads on all rows of `train_on` and save one Keras model.

    Outputs: freshness softmax (Fresh/Mild/Rotten) and, if `product_head`, a product softmax
    over AgriFreshNET's 8 products (the only ones with enough independent sessions to evaluate
    product identification). Without a temperature/unsupported check (v2) the product head uses
    AgriFreshNET only; with them (v3, see freshness/stability.py) it also uses FruQ-DB images of
    the same 8 products and the freshness logits are divided by `freshness_temperature`.
    """
    import tensorflow as tf

    if kind not in BACKBONES:
        raise ValueError(f"Only backbone candidates can be exported: {list(BACKBONES)}")
    frames = [load_dataset(d) for d in train_on]
    feats = [extract_features(f, [kind])[kind] for f in frames]
    X, y = np.concatenate(feats), np.concatenate([label_indices(f["label"]) for f in frames])
    fresh_clf = make_classifier().fit(X, y)

    backbone = build_backbone(kind)
    inp = tf.keras.Input((*IMAGE_SIZE, 3))
    emb = backbone(inp)
    fresh_layer = tf.keras.layers.Dense(len(CLASS_NAMES), activation="softmax", name="freshness")
    outputs = [fresh_layer(emb)]
    checks = [(fresh_layer, fresh_clf, X)]
    product_names = None
    if product_head:
        afn = next((f, x) for f, x in zip(frames, feats) if f["dataset"].iloc[0] == "agrifreshnet")
        fq = next(((f, x) for f, x in zip(frames, feats) if f["dataset"].iloc[0] == "fruqdb"), None)
        if fq is not None and unsupported_check is not None:
            from freshness.stability import product_training_rows

            Xp, yp, product_names = product_training_rows(afn[0], afn[1], fq[0], fq[1])
        else:
            product_names = sorted(afn[0]["product"].unique())
            Xp = afn[1]
            yp = afn[0]["product"].map({p: i for i, p in enumerate(product_names)}).to_numpy()
        prod_clf = make_classifier().fit(Xp, yp)
        afn = (afn[0], Xp)
        prod_layer = tf.keras.layers.Dense(len(product_names), activation="softmax", name="product")
        outputs.append(prod_layer(emb))
        checks.append((prod_layer, prod_clf, afn[1]))
    model = tf.keras.Model(inp, outputs if len(outputs) > 1 else outputs[0], name=f"freshness_{kind}_{version}")

    max_diff = 0.0
    for layer, clf, Xc in checks:
        kernel, bias = _fold_head(clf)
        expected = clf.predict_proba(Xc[:256])
        if layer is fresh_layer and freshness_temperature:
            # softmax(logits / T): same winning class, softer probabilities.
            kernel, bias = kernel / freshness_temperature, bias / freshness_temperature
            logits = clf.decision_function(Xc[:256]) / freshness_temperature
            expected = np.exp(logits - logits.max(1, keepdims=True))
            expected /= expected.sum(1, keepdims=True)
        layer.set_weights([kernel, bias])
        diff = float(np.abs(layer(Xc[:256]).numpy() - expected).max())
        max_diff = max(max_diff, diff)
    if max_diff > 1e-4:
        raise RuntimeError(f"Folded head disagrees with sklearn (max diff {max_diff})")

    out = MODEL_DIR / version
    out.mkdir(parents=True, exist_ok=True)
    model.save(out / "model.keras")
    evaluations = {}
    for d in DATASETS:
        p = REPORT_DIR / f"evaluation_{d}.json"
        if p.exists():
            rep = json.loads(p.read_text(encoding="utf-8"))
            evaluations[d] = {k: v.get(kind) for k, v in rep.items() if isinstance(v, dict) and kind in v}
    metadata = {
        "version": version,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "backbone": BACKBONES[kind],
        "class_names": list(CLASS_NAMES),
        "display_names": {"Fresh": "Fresh", "Mild": "Semi-Fresh", "Rotten": "Rotten"},
        "product_names": product_names,
        "input": {"size": list(IMAGE_SIZE), "channels": "RGB", "range": "0-255 float",
                  "resize": "letterbox on white, bilinear"},
        "trained_on": {f["dataset"].iloc[0]: {"rows": int(len(f)), "products": sorted(f["product"].unique().tolist())}
                       for f in frames},
        "head_fold_max_abs_diff": max_diff,
        "freshness_temperature": freshness_temperature,
        "calibration": calibration,
        "unsupported_check": unsupported_check,
        "evaluation": evaluations,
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
    ev.add_argument("--dataset", choices=DATASETS, default="agrifreshnet")
    ev.add_argument("--candidates", nargs="+", default=list(CANDIDATES), choices=CANDIDATES)
    ev.add_argument("--within-only", action="store_true", help="skip cross-dataset and combined experiments")
    ex = sub.add_parser("export")
    ex.add_argument("kind", choices=list(BACKBONES))
    ex.add_argument("--train-on", nargs="+", choices=DATASETS, default=["agrifreshnet"])
    ex.add_argument("--version", default="v2")
    ex.add_argument("--no-product-head", action="store_true")
    args = parser.parse_args()
    if args.cmd == "evaluate":
        evaluate(args.dataset, args.candidates, with_other=not args.within_only)
    else:
        export(args.kind, args.train_on, args.version, product_head=not args.no_product_head)


if __name__ == "__main__":
    main()
