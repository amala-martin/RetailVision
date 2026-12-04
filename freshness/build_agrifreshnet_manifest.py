"""Build data/annotations/agrifreshnet_manifest.csv from the extracted AgriFreshNET "Processed Data".

AgriFreshNET (Mendeley Data, DOI 10.17632/42m5tb7yv9.1, CC BY 4.0) has 24 folders named
"<Fresh|Semi fresh|Rotten> <Product>(<d0>-<d1>)", where d0-d1 is the authors' approximate
post-harvest shelf-life range in days for that class.

Leakage controls applied here (verified 2026-12-04):
- 8,943 of 14,160 files are augmented copies named "aug_<n>_<original>". Each copy shares
  its original's `original` key and group, and is never used for evaluation.
- 17 originals appear byte-identical in both Fresh and Semi-Fresh Orange (label conflict):
  every copy of them, augmented ones included, is excluded.
- Byte-identical originals within one class keep only the first copy.
- Photos are grouped into capture sessions: same product and class, with capture dates
  (from the camera filename) no more than SESSION_GAP_DAYS apart. Splits keep whole
  sessions together, so burst shots and consecutive days of one batch never straddle
  train and test. Undated originals form one session per folder.

Usage:  python -m freshness.build_agrifreshnet_manifest
"""

import hashlib
import logging
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

import pandas as pd

from core.config import PROJECT_ROOT
from core.logging_config import setup_logging

logger = logging.getLogger(__name__)

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "AgriFreshNET" / "Processed Data"
MANIFEST_PATH = PROJECT_ROOT / "data" / "annotations" / "agrifreshnet_manifest.csv"
SESSION_GAP_DAYS = 2
FOLDER_RE = re.compile(r"(Fresh|Semi[ _]?fresh|Rotten)\s*(\w+?)\s*\(\s*(\d+)\s*-\s*(\d+)\)", re.IGNORECASE)
LABELS = {"fresh": "Fresh", "rotten": "Rotten"}  # any "semi fresh" variant -> Mild
PRODUCTS = {"bittermelon": "Bitter melon"}


def parse_folder(name: str) -> tuple[str, str, int, int]:
    m = FOLDER_RE.fullmatch(name.strip())
    if not m:
        raise ValueError(f"Unexpected AgriFreshNET folder name: {name!r}")
    label = LABELS.get(m.group(1).lower(), "Mild")
    raw_product = m.group(2).lower()
    product = PRODUCTS.get(raw_product, raw_product.capitalize())
    return label, product, int(m.group(3)), int(m.group(4))


def capture_date(filename: str) -> date | None:
    m = re.search(r"(20\d{2})(\d{2})(\d{2})", filename)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def assign_sessions(df: pd.DataFrame) -> pd.Series:
    """Session id per row: product/label + run of capture dates with gaps <= SESSION_GAP_DAYS."""
    session = pd.Series(index=df.index, dtype=object)
    originals = df[~df["augmented"]]
    for (product, label), part in originals.groupby(["product", "label"]):
        dated = part.dropna(subset=["capture_date"]).sort_values("capture_date")
        run, prev = 0, None
        for idx, d in zip(dated.index, dated["capture_date"]):
            if prev is not None and (d - prev).days > SESSION_GAP_DAYS:
                run += 1
            session[idx] = f"{product}|{label}|s{run:02d}"
            prev = d
        session[part.index[part["capture_date"].isna()]] = f"{product}|{label}|undated"
    # Augmented copies inherit their original's session.
    key_to_session = dict(zip(zip(originals["folder"], originals["original"]), session[originals.index]))
    aug = df[df["augmented"]]
    session[aug.index] = [key_to_session[(f, o)] for f, o in zip(aug["folder"], aug["original"])]
    return session


def build_manifest(raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    rows = []
    for folder in sorted(p for p in raw_dir.iterdir() if p.is_dir()):
        label, product, d0, d1 = parse_folder(folder.name)
        for f in sorted(folder.iterdir()):
            if f.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            m = re.fullmatch(r"aug_\d+_(.+)", f.name)
            original = m.group(1) if m else f.name
            rows.append({
                "path": f.relative_to(raw_dir).as_posix(), "folder": folder.name, "label": label,
                "product": product, "shelf_life_days_min": d0, "shelf_life_days_max": d1,
                "original": original, "augmented": bool(m), "capture_date": capture_date(original),
            })
    df = pd.DataFrame(rows)
    originals = df[~df["augmented"]]
    missing = set(zip(df.loc[df["augmented"], "folder"], df.loc[df["augmented"], "original"])) - set(
        zip(originals["folder"], originals["original"]))
    if missing:
        raise RuntimeError(f"{len(missing)} augmented files have no original in their folder")

    # Exact-duplicate handling on original images.
    by_hash = defaultdict(list)
    for idx, rel in zip(originals.index, originals["path"]):
        by_hash[hashlib.md5((raw_dir / rel).read_bytes()).hexdigest()].append(idx)
    exclude_keys, conflicts, within = set(), 0, 0
    for idxs in by_hash.values():
        if len(idxs) < 2:
            continue
        if df.loc[idxs, "label"].nunique() > 1:
            conflicts += 1
            exclude_keys |= set(zip(df.loc[idxs, "folder"], df.loc[idxs, "original"]))
        else:
            within += len(idxs) - 1
            exclude_keys |= set(zip(df.loc[idxs[1:], "folder"], df.loc[idxs[1:], "original"]))
    keys = list(zip(df["folder"], df["original"]))
    df["excluded"] = [k in exclude_keys for k in keys]
    logger.info("Excluded %d cross-label duplicate groups and %d within-label duplicates (with their augmentations)",
                conflicts, within)

    df = df[~df["excluded"]].drop(columns="excluded").reset_index(drop=True)
    df["group"] = assign_sessions(df)
    df["capture_date"] = df["capture_date"].astype(str).replace("None", "")
    return df


def main() -> None:
    setup_logging()
    df = build_manifest()
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(MANIFEST_PATH, index=False)
    orig = df[~df["augmented"]]
    logger.info("Wrote %d rows (%d originals, %d augmented, %d sessions) to %s",
                len(df), len(orig), int(df["augmented"].sum()), orig["group"].nunique(), MANIFEST_PATH)


if __name__ == "__main__":
    main()
