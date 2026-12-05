from datetime import date

import numpy as np
import pandas as pd
import pytest

from freshness import CLASS_NAMES
from freshness.build_agrifreshnet_manifest import capture_date, parse_folder
from freshness.dataset import AFN_MANIFEST_PATH, grouped_folds, load_dataset


@pytest.mark.parametrize(
    "folder, expected",
    [
        ("Fresh Banana(1-4)", ("Fresh", "Banana", 1, 4)),
        ("Semi Fresh Bittermelon ( 3-5)", ("Mild", "Bitter melon", 3, 5)),
        ("Semi_Fresh eggplant(4-8)", ("Mild", "Eggplant", 4, 8)),
        ("Semi fresh Pineapple (15-25)", ("Mild", "Pineapple", 15, 25)),
        ("Rotten Orange(20-35)", ("Rotten", "Orange", 20, 35)),
    ],
)
def test_parse_folder(folder, expected):
    assert parse_folder(folder) == expected


def test_parse_folder_rejects_unknown():
    with pytest.raises(ValueError):
        parse_folder("Misc photos")


@pytest.mark.parametrize(
    "name, expected",
    [
        ("IMG_20251104_131910090_HDR_AE.jpg", date(2025, 11, 4)),
        ("IMG-20251122-WA0001.jpg", date(2025, 11, 22)),
        ("Banana (12).jpeg", None),
        ("IMG_20251399_000000.jpg", None),  # invalid month
    ],
)
def test_capture_date(name, expected):
    assert capture_date(name) == expected


@pytest.fixture(scope="module")
def afn() -> pd.DataFrame:
    if not AFN_MANIFEST_PATH.exists():
        pytest.skip("AgriFreshNET manifest not built")
    return load_dataset("agrifreshnet", check_files=False)


def test_manifest_integrity(afn):
    assert set(afn["label"]) == set(CLASS_NAMES)
    assert afn["product"].nunique() == 8
    assert afn["path"].is_unique
    originals = afn[~afn["augmented"]]
    assert len(originals) == 5174 and afn["augmented"].sum() == 8896
    # Every augmented copy maps to an original in the same folder and session.
    key = dict(zip(zip(originals["folder"], originals["original"]), originals["group"]))
    aug = afn[afn["augmented"]]
    assert all(key[(f, o)] == g for f, o, g in zip(aug["folder"], aug["original"], aug["group"]))
    # A session never mixes products or labels.
    assert (afn.groupby("group")[["product", "label"]].nunique() == 1).all().all()


def test_folds_are_leakage_safe(afn):
    groups = afn["group"].to_numpy()
    seen_test = []
    for _, tr, te in grouped_folds(afn):
        assert afn["is_eval"].to_numpy()[te].all(), "augmented copies must never be tested"
        assert not set(groups[tr]) & set(groups[te]), "a session straddles train and test"
        seen_test.append(te)
    all_test = np.concatenate(seen_test)
    assert len(all_test) == len(set(all_test)) == int(afn["is_eval"].sum()), "each original tested exactly once"
