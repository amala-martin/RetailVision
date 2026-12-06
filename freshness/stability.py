"""Model stabilisation: probability calibration and the unsupported-product check.

Both are fitted and evaluated on cached EfficientNet-B0 embeddings with the same
leakage-safe splits as freshness/train.py (AgriFreshNET: by capture session; FruQ-DB:
by physical item). Nothing here retrains the backbone.

1. Temperature scaling (freshness head). The logistic-regression head is overconfident on
   unseen sessions (ECE ~0.42). Dividing its logits by one temperature T > 1 softens the
   probabilities without changing which class wins, so accuracy is unchanged. T is fitted on
   out-of-fold logits; the reported before/after ECE is cross-fitted (T fitted on one dataset,
   measured on the other) so the improvement is not measured on the data T was fitted on.

2. Unsupported-product check. The product head is trained on the 8 supported products
   (AgriFreshNET plus the FruQ-DB images of the same products). A photo is accepted only if
   the head's top product probability is at least `min_product_probability`. Unsupported
   produce is simulated with the 7 FruQ-DB fruits outside the 8; each is held out entirely
   when it is tested, so the check never saw that fruit type (like a mango in the shop).
   The threshold is chosen by a pre-declared rule (see THRESHOLD_RULE) from the trade-off
   table. It is tuned on these same held-out results, so treat the rates as optimistic.

Usage:
  python -m freshness.stability evaluate        # -> reports/freshness/evaluation_stability.json
  python -m freshness.stability export --version v3
"""

import argparse
import json
import logging
from datetime import datetime, timezone

import numpy as np
from scipy.optimize import minimize_scalar

from core.logging_config import setup_logging
from freshness import CLASS_NAMES
from freshness.dataset import grouped_folds, label_indices, load_dataset
from freshness.train import REPORT_DIR, SEED, expected_calibration_error, extract_features, make_classifier

logger = logging.getLogger(__name__)

KIND = "effb0"
REPORT_PATH = REPORT_DIR / "evaluation_stability.json"
THRESHOLDS = (0.70, 0.80, 0.85, 0.90, 0.95)
MAX_FALSE_REJECT = 0.11  # rule: highest catch rate with <= ~10% wrongful rejection in BOTH supported sets
THRESHOLD_RULE = ("Choose the minimum product probability that catches the most unseen unsupported produce "
                  f"while wrongly rejecting at most {MAX_FALSE_REJECT:.0%} of supported produce in each dataset "
                  "(AgriFreshNET held-out sessions and FruQ-DB held-out items).")


# ---------------------------------------------------------------- temperature scaling

def softmax(logits: np.ndarray) -> np.ndarray:
    z = logits - logits.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def nll(logits: np.ndarray, y: np.ndarray, temperature: float = 1.0) -> float:
    p = softmax(logits / temperature)
    return float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-12, None)).mean())


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    """Single temperature minimising negative log-likelihood (Guo et al., 2017)."""
    res = minimize_scalar(lambda t: nll(logits, y, t), bounds=(0.05, 50.0), method="bounded")
    return float(res.x)


def _out_of_fold_logits(target, X_t, other, X_o) -> np.ndarray:
    """Freshness logits for `target`'s eval rows; each fold trains on the rest of target + all of other."""
    y_t, y_o = label_indices(target["label"]), label_indices(other["label"])
    logits = np.full((len(target), len(CLASS_NAMES)), np.nan)
    for _, tr, te in grouped_folds(target):
        clf = make_classifier().fit(np.r_[X_t[tr], X_o], np.r_[y_t[tr], y_o])
        logits[te] = clf.decision_function(X_t[te])
    ev = target["is_eval"].to_numpy()
    return logits[ev], y_t[ev]


def evaluate_calibration(afn, Xa, fq, Xf) -> dict:
    la, ya = _out_of_fold_logits(afn, Xa, fq, Xf)
    lf, yf = _out_of_fold_logits(fq, Xf, afn, Xa)
    t_afn, t_fq = fit_temperature(la, ya), fit_temperature(lf, yf)
    t_all = fit_temperature(np.r_[la, lf], np.r_[ya, yf])

    def stats(logits, y, t):
        p = softmax(logits / t)
        return {"ece": round(expected_calibration_error(p, y), 4), "nll": round(nll(logits, y, t), 4),
                "mean_confidence": round(float(p.max(1).mean()), 4),
                "accuracy": round(float((p.argmax(1) == y).mean()), 4)}

    return {
        "method": "temperature scaling of the freshness head logits (one scalar T, fitted by NLL)",
        "temperature": round(t_all, 4),
        "fitted_on": "out-of-fold logits of all evaluation images (AgriFreshNET originals + FruQ-DB)",
        "cross_fitted_check": {
            "agrifreshnet": {"temperature_from_fruqdb": round(t_fq, 4),
                             "before": stats(la, ya, 1.0), "after": stats(la, ya, t_fq)},
            "fruqdb": {"temperature_from_agrifreshnet": round(t_afn, 4),
                       "before": stats(lf, yf, 1.0), "after": stats(lf, yf, t_afn)},
        },
        "note": "Accuracy is unchanged by design; only how sure the model claims to be changes.",
    }


# ---------------------------------------------------------------- unsupported-product check

def product_training_rows(afn, Xa, fq, Xf, exclude: np.ndarray | None = None):
    """X, y and product names for the product head: AgriFreshNET + FruQ-DB images of the same products."""
    names = sorted(afn["product"].unique())
    keep = fq["product"].isin(names).to_numpy()
    if exclude is not None:
        keep = keep & ~exclude
    X = np.r_[Xa, Xf[keep]]
    y = np.array([names.index(p) for p in np.r_[afn["product"].to_numpy(), fq["product"].to_numpy()[keep]]])
    return X, y, names


def evaluate_unsupported(afn, Xa, fq, Xf) -> dict:
    names = sorted(afn["product"].unique())
    fp, items = fq["product"].to_numpy(), fq["item"].to_numpy()
    supported_fq = np.isin(fp, names)
    ev = afn["is_eval"].to_numpy()

    # Supported, same dataset: AgriFreshNET held-out capture sessions.
    top_a = np.full(len(afn), np.nan)
    correct_a = np.zeros(len(afn), bool)
    for _, tr, te in grouped_folds(afn):
        sub = afn.iloc[tr]
        X, y, _ = product_training_rows(sub, Xa[tr], fq, Xf)
        p = make_classifier().fit(X, y).predict_proba(Xa[te])
        top_a[te] = p.max(1)
        correct_a[te] = np.array(names)[p.argmax(1)] == afn["product"].to_numpy()[te]
    top_a, correct_a = top_a[ev], correct_a[ev]

    # FruQ-DB: supported items held out one at a time; unsupported fruits held out as a whole type.
    top_f = np.full(len(fq), np.nan)
    for item in sorted(set(items)):
        m = items == item
        test_rows = m if supported_fq[m][0] else (fp == fp[m][0])
        if not np.isnan(top_f[test_rows]).all():
            continue  # this unsupported fruit type was already scored with another of its items
        X, y, _ = product_training_rows(afn, Xa, fq, Xf, exclude=test_rows)
        top_f[test_rows] = make_classifier().fit(X, y).predict_proba(Xf[test_rows]).max(1)

    table = []
    for t in THRESHOLDS:
        row = {"min_product_probability": t,
               "wrongly_rejected_agrifreshnet_supported": round(float((top_a < t).mean()), 4),
               "wrongly_rejected_fruqdb_supported": round(float((top_f[supported_fq] < t).mean()), 4),
               "caught_unseen_unsupported": round(float((top_f[~supported_fq] < t).mean()), 4),
               "per_fruqdb_product_rejected": {p: round(float((top_f[fp == p] < t).mean()), 3)
                                               for p in sorted(set(fp))}}
        table.append(row)
    ok = [r for r in table if r["wrongly_rejected_agrifreshnet_supported"] <= MAX_FALSE_REJECT
          and r["wrongly_rejected_fruqdb_supported"] <= MAX_FALSE_REJECT]
    chosen = max(ok, key=lambda r: r["caught_unseen_unsupported"]) if ok else table[0]
    return {
        "method": "reject when the product head's top probability is below min_product_probability",
        "supported_products": names,
        "unsupported_test_products": sorted(set(fp[~supported_fq])),
        "n": {"agrifreshnet_supported_eval": int(ev.sum()), "fruqdb_supported": int(supported_fq.sum()),
              "fruqdb_unsupported": int((~supported_fq).sum())},
        "product_accuracy_agrifreshnet_heldout": round(float(correct_a.mean()), 4),
        "threshold_rule": THRESHOLD_RULE,
        "chosen": chosen,
        "tradeoff": table,
        "baselines_tried": {
            "mahalanobis_pca": "worse than product-probability check (exploration, not kept)",
            "knn_embedding_distance": "rejected most supported FruQ-DB images (detects camera/background, "
                                      "not product); not kept",
            "explicit_other_class": "caught more unseen fruit but wrongly rejected ~38% of supported FruQ-DB "
                                    "images at a comparable in-domain rate; not kept",
        },
        "not_evaluated": "Non-produce photos (people, packaging, objects) and real shop photos: no labelled "
                         "local data. Out-of-scope fruit that looks like a supported one (e.g. Kaki vs orange/"
                         "tomato) is often missed.",
    }


# ---------------------------------------------------------------- commands

def _load():
    afn, fq = load_dataset("agrifreshnet"), load_dataset("fruqdb")
    return afn, extract_features(afn, [KIND])[KIND], fq, extract_features(fq, [KIND])[KIND]


def evaluate() -> dict:
    afn, Xa, fq, Xf = _load()
    logger.info("Calibration (out-of-fold freshness logits)...")
    calibration = evaluate_calibration(afn, Xa, fq, Xf)
    logger.info("Unsupported-product check (held-out fruit types)...")
    unsupported = evaluate_unsupported(afn, Xa, fq, Xf)
    report = {"created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "backbone": KIND,
              "seed": SEED, "calibration": calibration, "unsupported_check": unsupported}
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("T=%.3f; chosen min product probability %.2f; wrote %s", calibration["temperature"],
                unsupported["chosen"]["min_product_probability"], REPORT_PATH)
    return report


def export_stabilised(version: str = "v3"):
    """Export a model with the calibrated freshness head and the unsupported-product check."""
    from freshness.train import export

    if not REPORT_PATH.exists():
        raise FileNotFoundError(f"Run 'python -m freshness.stability evaluate' first ({REPORT_PATH} missing)")
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    chosen = report["unsupported_check"]["chosen"]
    return export(KIND, ("agrifreshnet", "fruqdb"), version, product_head=True,
                  freshness_temperature=report["calibration"]["temperature"],
                  unsupported_check={"method": report["unsupported_check"]["method"],
                                     "min_product_probability": chosen["min_product_probability"],
                                     "evaluation": {k: v for k, v in chosen.items()
                                                    if k != "per_fruqdb_product_rejected"}},
                  calibration=report["calibration"])


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("evaluate")
    ex = sub.add_parser("export")
    ex.add_argument("--version", default="v3")
    args = parser.parse_args()
    if args.cmd == "evaluate":
        evaluate()
    else:
        export_stabilised(args.version)


if __name__ == "__main__":
    main()
