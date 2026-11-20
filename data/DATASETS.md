# Dataset Provenance and Status

Status ladder: Candidate → Source verified → Downloaded → Extracted → Inspected → Preprocessed → Ready for training.
Dataset files live in `data/raw/` and `data/processed/` and are **git-ignored**. Only this record is committed.

## FruQ-DB (Fruit Quality Datasets)

| Field | Value |
|---|---|
| Status | **Ready for training** (2026-11-20): downloaded, checksum verified, extracted, inspected, item-grouped manifest built |
| Official source | https://zenodo.org/records/7224690, DOI 10.5281/zenodo.7224690 |
| Authors | Abayomi-Alli Olusola, Damaševičius Robertas (Kaunas University of Technology) |
| Published | 2022-10-19 (v1) |
| License | CC BY 4.0: academic and commercial use allowed **with attribution** |
| Files | `FruQ-DB.zip` (241.1 MB, preprocessed 224×224), `FruQ-multi.zip` (4.7 GB) |
| Products (per record page) | Avocado, banana, cucumber, kaki, papaya, peach, pepper, strawberry, tomato, watermelon. Inspection also found grapefruit (11 products in total) |
| Labels (per record page) | Fresh 2,182 · Mild 1,364 · Rotten 2,101 (total 5,647) |
| Annotation | Image-level class labels. No segmentation |
| Fit | Has a 3-level grade (fresh / mild / rotten), which matches Fresh / Semi-Fresh / Rotten |

**Download (reproducible):**
```bash
curl -L -o data/raw/FruQ-DB.zip https://zenodo.org/api/records/7224690/files/FruQ-DB.zip/content
# expected md5 1a942c2d49dc302bacef155561e1f9a8 (from the Zenodo API)
```
Extract the PNGs to `data/raw/FruQ-DB/{Fresh,Mild,Rotten}/`. The zip also contains a stray Windows shortcut
(`Rotten/Image521 - Shortcut.lnk`), which is skipped.

**Inspection findings (2026-11-20, verified):**
- 5,647 PNG images, all 224×224 RGB. Folders `Fresh` 2,182 · `Mild` 1,364 · `Rotten` 2,101. The labels are **Fresh/Mild/Rotten**
  (not "Good"). The project displays `Mild` as **Semi-Fresh**.
- **No product labels and no item/video IDs.** Filenames are reused across folders (e.g. 647 names occur in both
  Fresh and Rotten), so they carry no grouping information.
- **The dataset is time-lapse footage of only 13 physical items**, each photographed as it decays. Neighbouring frames are
  near-duplicates, so the effective sample size is 13 items, not 5,647 images.
- Lab setting: single items on plain backgrounds (mostly white; the grapefruit and halved tomato are on black).
  A model can partly learn background/item identity. Generalisation to shop photos is **unverified**.
- Product coverage is uneven, and Strawberry has **no Fresh images**.

**Item grouping (`data/annotations/fruqdb_manifest.csv`, committed):**
Items were recovered from image content with `python -m freshness.build_manifest`: MobileNetV3Small embeddings →
40 agglomerative clusters → each cluster visually reviewed and mapped to an item. Cross-check: 0 images have a
majority of their 5 nearest neighbours in another item. **Product names are visual identifications made during curation (2026-11-20), not
dataset-provided labels** (e.g. `orange_oval` was identified as kaki/persimmon from its calyx).

| Item | Product | Fresh | Mild | Rotten | Total |
|---|---|---|---|---|---|
| citrus_half | Grapefruit | 302 | 49 | 288 | 639 |
| tomato_half | Tomato | 49 | 14 | 60 | 123 |
| red_tomatoes_x3 | Tomato | 62 | 31 | 63 | 156 |
| orange_tomatoes_vine | Tomato | 62 | 115 | 60 | 237 |
| strawberry | Strawberry | 0 | 119 | 97 | 216 |
| avocado | Avocado | 188 | 140 | 100 | 428 |
| watermelon | Watermelon | 60 | 45 | 70 | 175 |
| orange_oval | Kaki | 325 | 100 | 180 | 605 |
| banana | Banana | 254 | 96 | 337 | 687 |
| cucumber | Cucumber | 395 | 345 | 116 | 856 |
| peppers | Pepper | 56 | 24 | 410 | 490 |
| papaya | Papaya | 204 | 150 | 175 | 529 |
| peach | Peach | 225 | 136 | 145 | 506 |

**Split policy:** all evaluation is leave-one-item-out (`freshness/dataset.py`). A random per-image split is not used.

## Other candidates (not yet researched)
AgriFreshNET, VegNet, FruitNet (Indian fruits, good/bad/mixed), AFruitDB, banana defect datasets, strawberry/avocado ripening datasets.
