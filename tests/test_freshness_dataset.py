import pandas as pd
import pytest

from freshness import CLASS_NAMES
from freshness.build_manifest import EXPECTED_ITEM_COUNTS, ITEM_TO_PRODUCT
from freshness.dataset import MANIFEST_PATH, leave_one_item_out, load_manifest


@pytest.fixture
def committed_manifest() -> pd.DataFrame:
    return load_manifest(check_files=False)


def test_committed_manifest_integrity(committed_manifest):
    df = committed_manifest
    assert len(df) == 5647
    assert df["path"].is_unique
    assert set(df["label"]) == set(CLASS_NAMES)
    assert df["label"].value_counts().to_dict() == {"Fresh": 2182, "Rotten": 2101, "Mild": 1364}
    assert df["item"].value_counts().to_dict() == EXPECTED_ITEM_COUNTS
    # Each item maps to exactly one product, consistent with the builder.
    assert (df["item"].map(ITEM_TO_PRODUCT) == df["product"]).all()
    # Folder in the path must agree with the label.
    assert (df["path"].str.split("/").str[0] == df["label"]).all()


def test_leave_one_item_out_never_shares_items(committed_manifest):
    df = committed_manifest
    folds = list(leave_one_item_out(df))
    assert len(folds) == df["item"].nunique() == 13
    for item, train_idx, test_idx in folds:
        assert set(df["item"].iloc[test_idx]) == {item}
        assert item not in set(df["item"].iloc[train_idx])
        assert len(train_idx) + len(test_idx) == len(df)


def test_manifest_rejects_unknown_labels(tmp_path):
    bad = tmp_path / "m.csv"
    pd.DataFrame({"path": ["x.png"], "label": ["Ripe"], "item": ["a"], "product": ["A"]}).to_csv(bad, index=False)
    with pytest.raises(ValueError, match="Unknown labels"):
        load_manifest(bad, check_files=False)


def test_manifest_reports_missing_images(tmp_path):
    m = tmp_path / "m.csv"
    pd.DataFrame({"path": ["Fresh/a.png"], "label": ["Fresh"], "item": ["a"], "product": ["A"]}).to_csv(m, index=False)
    with pytest.raises(FileNotFoundError, match="DATASETS.md"):
        load_manifest(m, raw_dir=tmp_path)


def test_manifest_file_is_committed_location():
    assert MANIFEST_PATH.as_posix().endswith("data/annotations/fruqdb_manifest.csv")
