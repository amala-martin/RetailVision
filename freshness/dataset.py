"""FruQ-DB manifest loading and leakage-safe (item-grouped) splitting.

FruQ-DB images are time-lapse frames of 13 physical produce items, so neighbouring
frames are near-duplicates. Every split here keeps all frames of one item together;
a random per-image split would leak near-identical frames into the test set.
"""

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import LeaveOneGroupOut

from core.config import PROJECT_ROOT
from freshness import CLASS_NAMES

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "FruQ-DB"
MANIFEST_PATH = PROJECT_ROOT / "data" / "annotations" / "fruqdb_manifest.csv"
MANIFEST_COLUMNS = ["path", "label", "item", "product"]


def load_manifest(path: Path = MANIFEST_PATH, raw_dir: Path = RAW_DIR, check_files: bool = True) -> pd.DataFrame:
    """Load the manifest; `path` column is relative to `raw_dir` and is resolved to absolute."""
    df = pd.read_csv(path)
    missing_cols = set(MANIFEST_COLUMNS) - set(df.columns)
    if missing_cols:
        raise ValueError(f"Manifest missing columns: {sorted(missing_cols)}")
    unknown = set(df["label"]) - set(CLASS_NAMES)
    if unknown:
        raise ValueError(f"Unknown labels in manifest: {sorted(unknown)}")
    df["abs_path"] = [str(raw_dir / p) for p in df["path"]]
    if check_files:
        absent = [p for p in df["abs_path"] if not Path(p).is_file()]
        if absent:
            raise FileNotFoundError(
                f"{len(absent)} manifest images not found under {raw_dir} (first: {absent[0]}). "
                "Download and extract FruQ-DB as described in data/DATASETS.md."
            )
    return df


def label_indices(labels: pd.Series) -> np.ndarray:
    return labels.map({name: i for i, name in enumerate(CLASS_NAMES)}).to_numpy()


def leave_one_item_out(df: pd.DataFrame) -> Iterator[tuple[str, np.ndarray, np.ndarray]]:
    """Yield (held_out_item, train_idx, test_idx): each fold tests on one unseen physical item."""
    groups = df["item"].to_numpy()
    for train_idx, test_idx in LeaveOneGroupOut().split(df, groups=groups):
        yield groups[test_idx[0]], train_idx, test_idx
