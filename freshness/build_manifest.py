"""Build data/annotations/fruqdb_manifest.csv from the extracted FruQ-DB images.

FruQ-DB ships only Fresh/Mild/Rotten folders, with no item or product labels, and its
filenames are reused across folders, so they cannot identify an item. Items are therefore
recovered from image content:

1. Embed every image with ImageNet MobileNetV3Small (global average pooled).
2. Over-cluster into 40 groups (agglomerative, cosine, average linkage).
3. Merge clusters into the 13 physical items using CLUSTER_TO_ITEM, which was assigned
   by visual review of every cluster (2026-11-20) and cross-checked: no image has a
   majority of its 5 nearest neighbours in another item.

Product names are visual identifications, not dataset-provided labels.
The committed CSV is the source of truth. Re-running this script is only needed to
re-derive it, and it asserts that the cluster mapping still matches.

Usage:  python -m freshness.build_manifest
"""

import logging
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from core.logging_config import setup_logging
from freshness import CLASS_NAMES
from freshness.dataset import MANIFEST_PATH, RAW_DIR

logger = logging.getLogger(__name__)

N_CLUSTERS = 40
CLUSTER_TO_ITEM = {
    "citrus_half": [12, 2],
    "tomato_half": [26, 37, 1],
    "strawberry": [3, 8],
    "avocado": [4, 27, 31],
    "watermelon": [5, 35],
    "orange_oval": [20, 29, 6],
    "red_tomatoes_x3": [7, 33],
    "orange_tomatoes_vine": [28, 32],
    "banana": [11, 16, 17, 36, 22, 38],
    "cucumber": [25, 13, 14, 23, 9],
    "peppers": [18, 15, 0],
    "papaya": [19, 21, 34],
    "peach": [30, 24, 10, 39],
}
ITEM_TO_PRODUCT = {
    "citrus_half": "Grapefruit",
    "tomato_half": "Tomato",
    "strawberry": "Strawberry",
    "avocado": "Avocado",
    "watermelon": "Watermelon",
    "orange_oval": "Kaki",
    "red_tomatoes_x3": "Tomato",
    "orange_tomatoes_vine": "Tomato",
    "banana": "Banana",
    "cucumber": "Cucumber",
    "peppers": "Pepper",
    "papaya": "Papaya",
    "peach": "Peach",
}
# Image counts per item from the verified 2026-11-20 build; guards against a silent remap.
EXPECTED_ITEM_COUNTS = {
    "citrus_half": 639, "tomato_half": 123, "strawberry": 216, "avocado": 428,
    "watermelon": 175, "orange_oval": 605, "red_tomatoes_x3": 156,
    "orange_tomatoes_vine": 237, "banana": 687, "cucumber": 856, "peppers": 490,
    "papaya": 529, "peach": 506,
}


def list_images(raw_dir: Path = RAW_DIR) -> list[Path]:
    files = sorted(p for c in CLASS_NAMES for p in (raw_dir / c).glob("*.png"))
    if not files:
        raise FileNotFoundError(f"No FruQ-DB images under {raw_dir}")
    return files


def embed_images(files: list[Path]) -> np.ndarray:
    import tensorflow as tf

    model = tf.keras.applications.MobileNetV3Small(
        include_top=False, pooling="avg", input_shape=(224, 224, 3), weights="imagenet"
    )
    ds = tf.data.Dataset.from_tensor_slices([str(f) for f in files])
    ds = ds.map(lambda p: tf.image.decode_png(tf.io.read_file(p), channels=3)).batch(64)
    return model.predict(ds, verbose=0)


def assign_items(embeddings: np.ndarray) -> np.ndarray:
    from sklearn.cluster import AgglomerativeClustering
    from sklearn.preprocessing import normalize

    clusters = AgglomerativeClustering(n_clusters=N_CLUSTERS, metric="cosine", linkage="average").fit_predict(
        normalize(embeddings)
    )
    cluster_to_item = {c: item for item, cs in CLUSTER_TO_ITEM.items() for c in cs}
    return np.array([cluster_to_item[c] for c in clusters])


def build_manifest(raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    files = list_images(raw_dir)
    logger.info("Embedding %d images", len(files))
    items = assign_items(embed_images(files))
    counts = dict(Counter(items))
    if counts != EXPECTED_ITEM_COUNTS:
        raise RuntimeError(f"Item counts differ from the verified mapping; re-review clusters. Got {counts}")
    return pd.DataFrame(
        {
            "path": [f.relative_to(raw_dir).as_posix() for f in files],
            "label": [f.parent.name for f in files],
            "item": items,
            "product": [ITEM_TO_PRODUCT[i] for i in items],
        }
    )


def main() -> None:
    setup_logging()
    df = build_manifest()
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(MANIFEST_PATH, index=False)
    logger.info("Wrote %d rows to %s", len(df), MANIFEST_PATH)


if __name__ == "__main__":
    main()
