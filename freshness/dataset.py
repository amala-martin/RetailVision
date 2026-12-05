"""Dataset manifests and leakage-safe splits for FruQ-DB and AgriFreshNET.

Both datasets are loaded into one frame shape:
  path, abs_path, label (Fresh/Mild/Rotten), product, group, is_eval

`group` is the unit that must never straddle train and test:
- FruQ-DB: one of 13 physical items (time-lapse frames are near-duplicates).
- AgriFreshNET: one capture session (product + class + run of nearby dates).
`is_eval` marks rows allowed in a test fold; AgriFreshNET's pre-augmented copies are
training-only, so held-out scores are measured on original photos.
"""

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import LeaveOneGroupOut, StratifiedGroupKFold

from core.config import PROJECT_ROOT
from freshness import CLASS_NAMES

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "FruQ-DB"
MANIFEST_PATH = PROJECT_ROOT / "data" / "annotations" / "fruqdb_manifest.csv"
MANIFEST_COLUMNS = ["path", "label", "item", "product"]

AFN_RAW_DIR = PROJECT_ROOT / "data" / "raw" / "AgriFreshNET" / "Processed Data"
AFN_MANIFEST_PATH = PROJECT_ROOT / "data" / "annotations" / "agrifreshnet_manifest.csv"
AFN_FOLDS = 5
SPLIT_SEED = 42

DATASETS = ("fruqdb", "agrifreshnet")


def _check_files(df: pd.DataFrame, raw_dir: Path, name: str) -> None:
    absent = [p for p in df["abs_path"] if not Path(p).is_file()]
    if absent:
        raise FileNotFoundError(
            f"{len(absent)} manifest images not found under {raw_dir} (first: {absent[0]}). "
            f"Download and extract {name} as described in data/DATASETS.md."
        )


def _check_labels(df: pd.DataFrame) -> None:
    unknown = set(df["label"]) - set(CLASS_NAMES)
    if unknown:
        raise ValueError(f"Unknown labels in manifest: {sorted(unknown)}")


def load_manifest(path: Path = MANIFEST_PATH, raw_dir: Path = RAW_DIR, check_files: bool = True) -> pd.DataFrame:
    """Load the FruQ-DB manifest; `path` column is relative to `raw_dir` and is resolved to absolute."""
    df = pd.read_csv(path)
    missing_cols = set(MANIFEST_COLUMNS) - set(df.columns)
    if missing_cols:
        raise ValueError(f"Manifest missing columns: {sorted(missing_cols)}")
    _check_labels(df)
    df["abs_path"] = [str(raw_dir / p) for p in df["path"]]
    if check_files:
        _check_files(df, raw_dir, "FruQ-DB")
    return df


def load_agrifreshnet(path: Path = AFN_MANIFEST_PATH, raw_dir: Path = AFN_RAW_DIR,
                      check_files: bool = True) -> pd.DataFrame:
    df = pd.read_csv(path, keep_default_na=False)
    _check_labels(df)
    df["augmented"] = df["augmented"].astype(str).str.lower() == "true"
    df["abs_path"] = [str(raw_dir / p) for p in df["path"]]
    if check_files:
        _check_files(df, raw_dir, "AgriFreshNET")
    return df


def load_dataset(name: str, check_files: bool = True) -> pd.DataFrame:
    """Load a dataset in the common shape (see module docstring)."""
    if name == "fruqdb":
        df = load_manifest(check_files=check_files)
        df["group"] = df["item"]
        df["is_eval"] = True
    elif name == "agrifreshnet":
        df = load_agrifreshnet(check_files=check_files)
        df["is_eval"] = ~df["augmented"]
    else:
        raise ValueError(f"Unknown dataset {name!r}; choose from {DATASETS}")
    df["dataset"] = name
    return df.reset_index(drop=True)


def label_indices(labels: pd.Series) -> np.ndarray:
    return labels.map({name: i for i, name in enumerate(CLASS_NAMES)}).to_numpy()


def leave_one_item_out(df: pd.DataFrame) -> Iterator[tuple[str, np.ndarray, np.ndarray]]:
    """Yield (held_out_item, train_idx, test_idx): each fold tests on one unseen physical item."""
    groups = df["item"].to_numpy()
    for train_idx, test_idx in LeaveOneGroupOut().split(df, groups=groups):
        yield groups[test_idx[0]], train_idx, test_idx


def grouped_folds(df: pd.DataFrame) -> Iterator[tuple[str, np.ndarray, np.ndarray]]:
    """Yield (fold_name, train_idx, test_idx) for a frame from load_dataset.

    Test indices contain only `is_eval` rows; train indices contain every row (augmented
    copies included) whose group is not under test.
    """
    name = df["dataset"].iloc[0]
    if name == "fruqdb":
        yield from leave_one_item_out(df)
        return
    eval_idx = np.flatnonzero(df["is_eval"].to_numpy())
    strata = (df["product"] + "|" + df["label"]).to_numpy()[eval_idx]
    groups = df["group"].to_numpy()
    splitter = StratifiedGroupKFold(n_splits=AFN_FOLDS, shuffle=True, random_state=SPLIT_SEED)
    for k, (_, te) in enumerate(splitter.split(eval_idx, strata, groups[eval_idx])):
        test_idx = eval_idx[te]
        test_groups = set(groups[test_idx])
        train_idx = np.flatnonzero(~np.isin(groups, list(test_groups)))
        yield f"fold{k}", train_idx, test_idx
