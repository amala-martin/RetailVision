# Freshness Classifier v1 — Model Card

**Status:** prototype. Trained and evaluated 2026-11-20. Not validated on real shop images.
Full metrics: [`evaluation.json`](evaluation.json). Model files (git-ignored): `models/freshness/v1/`.

## What it does
Classifies the **visible condition** of one produce image as `Fresh`, `Mild` (shown as *Semi-Fresh*) or `Rotten`,
and derives an **experimental 0–100 freshness score** from those probabilities.
It does **not** identify the product, estimate shelf life, measure damaged area or assess food safety.

## Architecture
ImageNet-pretrained **MobileNetV3Small** (frozen, global-average-pooled, 576 features) → standardised
**multinomial logistic regression** (`C=0.1`, balanced class weights). The scaler and regression are folded
exactly into one Dense softmax layer, so the model is a single 4.3 MB `.keras` file (fold error 1.8×10⁻⁷).

Input: RGB, letterboxed onto white to a square, resized to 224×224, pixel range 0–255
(`freshness/preprocessing.py`, shared by training and inference). JPEG/PNG/WEBP only, minimum side 64 px.

## Data
FruQ-DB (CC BY 4.0, DOI 10.5281/zenodo.7224690): 5,647 images that are time-lapse frames of **13 physical
items** (11 products). See [`data/DATASETS.md`](../../data/DATASETS.md).

## Evaluation protocol
**Leave-one-item-out:** 13 folds, each testing on one item never seen in training. Predictions are pooled.
This measures generalisation to *new produce items*. A random image split would leak near-duplicate frames
and overstate accuracy. Hyperparameters were fixed beforehand, not tuned on these folds.

## Results (pooled over held-out items)

| Model | Accuracy | Macro-F1 | Rotten→Fresh errors |
|---|---|---|---|
| Colour histogram + LR (baseline) | 45.3% | 0.432 | 32.2% |
| **MobileNetV3Small + LR (selected)** | **66.3%** | **0.627** | **1.5%** |
| MobileNetV3Large + LR | 54.6% | 0.510 | 6.1% |

Selected model, per class:

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| Fresh | 0.737 | 0.627 | 0.677 | 2,182 |
| Mild / Semi-Fresh | 0.395 | 0.392 | 0.394 | 1,364 |
| Rotten | 0.755 | 0.875 | 0.810 | 2,101 |

Confusion matrix (rows = true, columns = predicted; order Fresh, Mild, Rotten):
`[[1368, 588, 226], [457, 535, 372], [32, 231, 1838]]`

Held-out accuracy varies widely by item: peppers 100%, peach 98%, tomato_half 89%, orange_oval (kaki) 83%,
citrus_half 82%, watermelon 82%, orange_tomatoes_vine 68%, papaya 54%, banana 53%, strawberry 50%,
cucumber 46%, avocado 29%, red_tomatoes_x3 20%.

## Freshness score (experimental heuristic)
`score = 100·P(Fresh) + 50·P(Mild) + 0·P(Rotten)` (`freshness/scoring.py`). Score is **not** confidence:
a 60% Fresh / 40% Rotten prediction scores 60, while 60% Fresh / 40% Mild scores 80.

Check on held-out items: mean score by true class is **Fresh 76.4, Mild 55.0, Rotten 8.3**, so the score
orders conditions correctly on average. Spread is large, especially for Mild (10th–90th percentile 1.3–100).
The anchors (100/50/0) and the UI bands (90/75/50/25) are design choices, not calibrated to measured quality.

## Known limitations
- 13 items is a very small effective sample. Metrics have high variance, and the per-item spread shows it.
- Semi-Fresh is weakly separable (F1 0.39). Treat it as uncertain.
- Lab images with plain backgrounds. Real shop photos (clutter, multiple items, lighting) are untested.
- Strawberry has no Fresh training examples.
- The model accepts any image. It has no "not produce" detection yet.

## Reproduce
```bash
python -m freshness.build_manifest        # optional: re-derive item manifest (committed)
python -m freshness.train evaluate        # writes reports/freshness/evaluation.json
python -m freshness.train export mnv3s    # writes models/freshness/v1/{model.keras,metadata.json}
python -m freshness.inference image.jpg   # predict
```
