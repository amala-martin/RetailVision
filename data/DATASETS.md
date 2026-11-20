# Dataset Provenance and Status

Status ladder: Candidate → Source verified → Downloaded → Extracted → Inspected → Preprocessed → Ready for training.
Dataset files live in `data/raw/` and `data/processed/` and are **git-ignored**. Only this record is committed.

## FruQ-DB (Fruit Quality Datasets)

| Field | Value |
|---|---|
| Status | **Source verified** (Zenodo record page read 2026-11-20). Not downloaded |
| Official source | https://zenodo.org/records/7224690, DOI 10.5281/zenodo.7224690 |
| Authors | Abayomi-Alli Olusola, Damaševičius Robertas (Kaunas University of Technology) |
| Published | 2022-10-19 (v1) |
| License | CC BY 4.0: academic and commercial use allowed **with attribution** |
| Files | `FruQ-DB.zip` (241.1 MB, preprocessed 224×224), `FruQ-multi.zip` (4.7 GB) |
| Products (per record page) | Avocado, banana, cucumber, kaki, papaya, peach, pepper, strawberry, tomato, watermelon |
| Labels (per record page) | Fresh 2,182 · Mild 1,364 · Rotten 2,101 (total 5,647) |
| Annotation | Image-level class labels. No segmentation |
| Fit | Has a 3-level grade (fresh / mild / rotten), which matches Fresh / Semi-Fresh / Rotten |

**To check after download (not yet confirmed):**
- The actual folder structure and label names. The record page says "Fresh" while secondary sources say "Good", and secondary sources say 11 fruits while the page lists 10.
- **Leakage risk:** images are frames from time-lapse videos, so neighbouring frames are near-duplicates. Train/val/test splits must be grouped by video or sequence, not made with a random per-image split. Otherwise test accuracy will be inflated.
- Background and lighting uniformity (lab setup), which affects generalisation to shop photos.

## Other candidates (not yet researched)
AgriFreshNET, VegNet, FruitNet (Indian fruits, good/bad/mixed), AFruitDB, banana defect datasets, strawberry/avocado ripening datasets.
