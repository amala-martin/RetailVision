# Freshness Classifier v3 — Model Card (stabilised v2)

**Status:** prototype, default model since 2026-12-06. Same backbone, data and accuracy as v2 (below), plus three
stability fixes. Not validated on photos from the project's own shops.
Full metrics: [`evaluation_stability.json`](evaluation_stability.json). Code: `freshness/stability.py`.
Model files (git-ignored): `models/freshness/v3/`.

## What changed from v2
| Fix | How | Held-out result |
|---|---|---|
| **Overconfident probabilities** | Temperature scaling: freshness logits ÷ T, T = 9.49 fitted by NLL on out-of-fold logits (grouped splits). Winning class unchanged, so **accuracy is unchanged (49.0% / 50.8%)** | ECE 0.42 → **0.05** (AgriFreshNET, T fitted on FruQ-DB) and 0.42 → **0.13** (FruQ-DB, T fitted on AgriFreshNET). Mean confidence 0.91 → ~0.53 |
| **Unsupported produce got a result** | Product head now trained on AgriFreshNET + FruQ-DB images of the same 8 products. A photo is **rejected (no result, nothing saved)** if the top product probability is < **0.90** | Supported, wrongly rejected: **4.5%** (AgriFreshNET held-out sessions), **10.5%** (FruQ-DB held-out items). Unseen unsupported fruit caught: **55%** (each of 7 fruit types held out entirely). Product accuracy 98.6% |
| **Sideways phone photos** | EXIF orientation applied before preprocessing (training images carry no orientation tag, so features are unchanged) | Rotated-with-tag photo gives the same probabilities as the upright photo (±0.004) |

### Unsupported-product check: trade-off (held-out)
| Min product probability | Supported wrongly rejected (AgriFreshNET / FruQ-DB) | Unseen unsupported caught |
|---|---|---|
| 0.70 | 1.6% / 2.6% | 36.8% |
| 0.80 | 2.6% / 4.9% | 47.7% |
| 0.85 | 3.3% / 7.0% | 49.8% |
| **0.90 (chosen)** | **4.5% / 10.5%** | **55.0%** |
| 0.95 | 6.7% / 22.5% | 72.5% |

Rule (declared before choosing): highest catch rate with ≤ 11% wrongful rejection in both supported sets. The threshold
was picked on these same held-out results, so the rates are optimistic. Caught per unseen fruit at 0.90: Strawberry 100%,
Watermelon 100%, Pepper 100%, Avocado 87%, Peach 81%, **Kaki 3%, Grapefruit 0%** (they look like tomato/orange).
Alternatives tried and dropped: Mahalanobis distance (worse); nearest-neighbour embedding distance (rejected 64% of
supported FruQ-DB images, so it detects camera/background, not product); an explicit "Other produce" class (caught 86%
but wrongly rejected 38% of supported FruQ-DB images).

### Effect on the experimental score
Same formula (100·P(Fresh) + 50·P(Semi-Fresh)), applied to calibrated probabilities. Scores move toward the middle:
mean score for truly Fresh produce ~61 (was ~75), Semi-Fresh ~56–61, Rotten ~33. Ranking improves slightly
(AUC fresh-vs-rest 0.745 → 0.776, rotten-vs-rest 0.903 → 0.916 on AgriFreshNET). The score bands were not re-tuned,
so "High" (≥ 75) is now rare; this reflects the model's real uncertainty.

## Robustness and non-produce check (offline, 2026-12-06)
[`robustness_v3.json`](robustness_v3.json), `python -m freshness.robustness --non-produce-dir <folder>`.
**Stability, not accuracy:** 300 supported images (150 per dataset) that v3 was trained on, each degraded and compared with
the model's answer on the clean photo.

| Degradation | Rejected as unrecognised | Same condition as clean | Same product | Mean score change |
|---|---|---|---|---|
| Rotated + EXIF tag (phone style) | 0% | 100% | 100% | 0.3 |
| Rotated, no tag | 0% | 87% | 100% | 6.2 |
| Dark (40% brightness) | 0.3% | 87% | 100% | 4.8 |
| JPEG quality 10 | 0.3% | 81% | 100% | 7.3 |
| Low resolution (80 px) | 2.3% | 80% | 99% | 6.1 |
| Blur radius 3 | 11% | 75% | 95% | 7.8 |
| Blur radius 8 (very blurry) | 44% | 51% | 73% | 16.4 |

Non-produce: **62 of 68 (91%)** real non-produce images (Windows wallpapers: landscapes, abstract art) were rejected.
The other 6 still received a (meaningless) freshness result.
**Mango and other lookalike fruit: not tested**, because no such images are available locally. This needs real photos.

## Known limitations (v3)
- Freshness accuracy is still ~50%; calibration makes the model honest about that, not more accurate.
- Lookalike unsupported produce (orange-coloured round fruit: kaki, grapefruit, probably mango) is often **not** caught.
- Non-produce photos: 91% of 68 local wallpaper photos rejected; people, packaging and shop scenes not tested.
- The freshness label changes for 13–25% of photos under moderate blur, compression, darkness or low resolution: retake unclear photos.
- A supported product photographed differently from the training data (cut, on the vine, unusual background) can be
  rejected (~10% in the FruQ-DB test).

## Reproduce
```bash
python -m freshness.stability evaluate          # -> evaluation_stability.json (~10 min CPU, uses cached features)
python -m freshness.stability export --version v3
```

---

# Freshness Classifier v2 — Model Card

**Status:** prototype; default 2026-12-04 to 2026-12-06, superseded by v3 (above). Not validated on photos from the project's own shops.
Full metrics: [`evaluation_agrifreshnet.json`](evaluation_agrifreshnet.json), [`evaluation_fruqdb.json`](evaluation_fruqdb.json).
Model files (git-ignored): `models/freshness/v2/` (17 MB `.keras` + `metadata.json`).

## What it does
One image → (a) visible condition `Fresh` / `Mild` (shown as *Semi-Fresh*) / `Rotten` with probabilities,
(b) the experimental 0–100 freshness score from those probabilities, and (c) a **suggested product** among the
8 AgriFreshNET products. The user should confirm the product. The product head always picks one of the 8, even for other produce.
It does **not** estimate shelf life, measure damaged area or assess food safety.

## Architecture
ImageNet-pretrained **EfficientNet-B0** (frozen, pooled, 1,280 features) → two standardised logistic-regression heads
(`C=0.1`, balanced class weights, seed 42), each folded exactly into a Dense softmax (fold error 1.6×10⁻⁶).
The freshness head is trained on AgriFreshNET + FruQ-DB (19,717 rows incl. AgriFreshNET's pre-augmented copies). The product head is trained on AgriFreshNET only.
Preprocessing is unchanged from v1 (`freshness/preprocessing.py`).

## Evaluation protocol (no leakage)
- **AgriFreshNET:** 5-fold `StratifiedGroupKFold` by **capture session** (same product + class, dates ≤2 days apart; 101 sessions).
  Pre-augmented `aug_` copies are training-only. Metrics are on the 5,174 original photos, each tested once from a session never seen in training.
- **FruQ-DB:** leave-one-item-out over 13 physical items, as in v1.
- "Combined" = train on all of the other dataset plus the training folds of the tested dataset.
- Hyperparameters were fixed beforehand. The only choice made on these results is the backbone and training set.

## Why session grouping matters (measured)
With the same features and head, a **random image split of AgriFreshNET originals gives 91.9% accuracy**, but the
session-grouped split gives **48.2%**. Photos from the same session share fruit batch, background and lighting, so a random
split mostly measures recognising the session. The grouped number is the honest estimate for new produce
batches. Changing regularisation (C = 0.01–1) or adding the product as an input changed accuracy by less than 1 point.

## Model comparison (held-out; Acc / macro-F1 / rotten→fresh)

| Backbone | Training set | AgriFreshNET (sessions) | FruQ-DB (items) |
|---|---|---|---|
| Colour histogram (baseline) | both | 36.8% / 0.375 / 18.6% | 45.8% / 0.430 / 30.6% |
| MobileNetV3Small (= v1 recipe) | FruQ-DB only | 49.2% / 0.419 / 13.1% | 66.2% / 0.627 / 1.5% |
| MobileNetV3Small | both | 45.7% / 0.466 / 10.1% | **68.8% / 0.670** / 17.7% |
| MobileNetV3Large | both | 45.7% / 0.464 / 8.4% | 46.8% / 0.456 / 22.3% |
| EfficientNet-B0 | AgriFreshNET only | 48.2% / 0.489 / 5.6% | 45.9% / 0.436 / 13.2% |
| **EfficientNet-B0 (selected v2)** | **both** | **49.0% / 0.498 / 4.4%** | 50.8% / 0.486 / 7.4% |

**Selection rule:** best macro-F1 on AgriFreshNET (market/smartphone photos, closest to the target use), with the lowest
rotten→fresh rate across both datasets. Rotten→fresh is the costliest error for pricing. MobileNetV3Small (both) is better on
FruQ-DB lab images but calls 10–18% of rotten produce fresh. v1 remains in `models/freshness/v1` for comparison.

## Selected model, per class

| Class | AgriFreshNET P / R / F1 (n) | FruQ-DB P / R / F1 (n) |
|---|---|---|
| Fresh | 0.517 / 0.544 / 0.530 (1,911) | 0.553 / 0.519 / 0.535 (2,182) |
| Semi-Fresh | 0.259 / 0.287 / 0.272 (1,640) | 0.230 / 0.281 / 0.253 (1,364) |
| Rotten | 0.763 / 0.634 / 0.693 (1,623) | 0.700 / 0.645 / 0.671 (2,101) |

Confusion (rows true, cols predicted; Fresh, Mild, Rotten). AgriFreshNET `[[1039, 822, 50], [900, 470, 270], [71, 523, 1029]]`;
FruQ-DB `[[1132, 689, 361], [761, 383, 220], [155, 591, 1355]]`.

Held-out accuracy by product varies a lot. AgriFreshNET: bitter melon 72%, banana 64%, tomato 59%, pineapple 53%, orange 43%,
papaya 39%, cucumber 34%, **eggplant 19%** (below chance). FruQ-DB: peach 87%, watermelon 85%, pepper 84%, tomato 70%, papaya 69%, avocado 59%,
cucumber 48%, grapefruit 45%, kaki 16%, banana 14%, strawberry 0% (no Fresh examples).

**Product identification** (AgriFreshNET, session-held-out): accuracy **98.5%**, macro-F1 0.983. The worst products are papaya
(precision 0.91) and cucumber (recall 0.95).

## Freshness score (experimental heuristic, unchanged)
`score = 100·P(Fresh) + 50·P(Mild)` (`heuristic_expected_class_anchor_v1`). Held-out checks for the selected model:

| | AgriFreshNET | FruQ-DB |
|---|---|---|
| Mean score Fresh / Semi-Fresh / Rotten | 75.1 / 68.4 / 20.8 | 68.1 / 70.2 / 22.1 |
| AUC: score separates Rotten from the rest | 0.903 | 0.866 |
| AUC: score separates Fresh from the rest | 0.745 | 0.710 |
| Probability ECE | 0.42 | 0.42 |

What this shows: the score reliably separates **rotten vs not rotten**. It separates **fresh vs semi-fresh** poorly, and on
FruQ-DB Semi-Fresh images score slightly higher than Fresh on average. ECE 0.42 means the probabilities are **badly calibrated**,
so "confidence 0.99" does not mean 99% correct. The score is a ranking aid, not a measurement of freshness.

## Known limitations
- Semi-Fresh is close to unpredictable (F1 ≈ 0.26). AgriFreshNET's Fresh/Semi-Fresh boundary is a per-batch human label with
  only ~4 sessions per product-class, so the model has few independent examples of it.
- Effective sample size is ~101 AgriFreshNET sessions + 13 FruQ-DB items, not 19,717 images.
- Probabilities are overconfident (ECE 0.42). Calibrate (e.g. temperature scaling on grouped folds) before using them in decisions.
- AgriFreshNET folder day ranges are class-level, so they are **not** used as shelf-life targets.
- There is no "not produce" or "unsupported product" detection. The product head always picks one of 8 products.
- Not yet tested on the project's own shop photos. Collecting and labelling them is the most valuable next data step.

## Reproduce
```bash
python -m freshness.build_agrifreshnet_manifest                 # manifest (committed)
python -m freshness.train evaluate --dataset agrifreshnet       # -> evaluation_agrifreshnet.json (~1.5 h CPU first run)
python -m freshness.train evaluate --dataset fruqdb             # -> evaluation_fruqdb.json
python -m freshness.train export effb0 --train-on agrifreshnet fruqdb --version v2
python -m freshness.inference image.jpg
```

---

# Freshness Classifier v1 — Model Card (superseded)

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
python -m freshness.train evaluate --dataset fruqdb --within-only   # v1 used the older script that wrote evaluation.json
python -m freshness.train export mnv3s --train-on fruqdb --version v1 --no-product-head
python -m freshness.inference image.jpg   # predict
```
