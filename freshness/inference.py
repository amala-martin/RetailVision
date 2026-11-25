"""Freshness inference: image bytes -> condition, model confidence and heuristic score.

The model classifies visible condition only. It does not identify the product (the
caller supplies it), does not estimate shelf life and cannot see internal or
microbial spoilage.

Usage:  python -m freshness.inference path/to/image.jpg [more images...]
"""

import json
import logging
import sys
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from core.config import get_settings
from freshness import CLASS_NAMES
from freshness.preprocessing import load_image, to_model_input
from freshness.scoring import METHOD, freshness_score, score_band

logger = logging.getLogger(__name__)

DEFAULT_MODEL_VERSION = "v1"
LIMITATIONS = (
    "Trained on 13 produce items from one lab dataset (FruQ-DB); accuracy on other produce, "
    "backgrounds, lighting or cameras is unverified.",
    "Classifies visible surface condition only; internal spoilage and food safety are not assessed.",
    "The freshness score is an experimental heuristic derived from class probabilities, not a measurement.",
)


class ModelNotAvailableError(RuntimeError):
    """Raised when the trained model files are missing or unreadable."""


@dataclass(frozen=True)
class FreshnessResult:
    condition: str                    # model class name: Fresh / Mild / Rotten
    display_condition: str            # user-facing name, e.g. Mild -> Semi-Fresh
    confidence: float                 # probability of the predicted class (0-1)
    probabilities: dict[str, float]
    freshness_score: float            # 0-100, heuristic
    score_band: str
    score_method: str
    model_version: str
    limitations: tuple[str, ...] = field(default=LIMITATIONS)

    def to_dict(self) -> dict:
        return asdict(self)


class FreshnessPredictor:
    def __init__(self, model_dir: Path):
        model_path, meta_path = model_dir / "model.keras", model_dir / "metadata.json"
        if not model_path.is_file() or not meta_path.is_file():
            raise ModelNotAvailableError(
                f"Freshness model not found in {model_dir}. Train it with "
                "'python -m freshness.train evaluate' then 'python -m freshness.train export mnv3s'."
            )
        import tensorflow as tf

        self.metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        if tuple(self.metadata["class_names"]) != CLASS_NAMES:
            raise ModelNotAvailableError(f"Model classes {self.metadata['class_names']} do not match {CLASS_NAMES}")
        self.version = self.metadata["version"]
        self.display_names = self.metadata.get("display_names", {})
        self._model = tf.keras.models.load_model(model_path)
        logger.info("Loaded freshness model %s from %s", self.version, model_dir)

    def predict(self, image: bytes | str | Path) -> FreshnessResult:
        """Validate and classify one image. Raises ImageValidationError for bad input."""
        batch = to_model_input(load_image(image))[np.newaxis]
        probs = self._model.predict(batch, verbose=0)[0].astype(np.float64)
        probs = probs / probs.sum()
        idx = int(probs.argmax())
        condition = CLASS_NAMES[idx]
        score = round(freshness_score(probs), 1)
        return FreshnessResult(
            condition=condition,
            display_condition=self.display_names.get(condition, condition),
            confidence=round(float(probs[idx]), 4),
            probabilities={c: round(float(p), 4) for c, p in zip(CLASS_NAMES, probs)},
            freshness_score=score,
            score_band=score_band(score),
            score_method=METHOD,
            model_version=self.version,
        )


@lru_cache
def get_predictor(version: str = DEFAULT_MODEL_VERSION) -> FreshnessPredictor:
    """Load once per process; the model takes a few seconds to load."""
    return FreshnessPredictor(get_settings().models_dir / "freshness" / version)


def main() -> None:
    import os

    # Hide TensorFlow C++ info notices (e.g. CPU flags). The oneDNN notice still prints in TF 2.21.
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    from core.logging_config import setup_logging
    from freshness.preprocessing import ImageValidationError

    setup_logging("WARNING")
    logging.getLogger("tensorflow").setLevel(logging.ERROR)  # "no GPU on Windows" notice
    predictor = get_predictor()
    for path in sys.argv[1:]:
        try:
            print(path, json.dumps(predictor.predict(Path(path)).to_dict(), indent=2))
        except ImageValidationError as exc:
            print(path, "REJECTED:", exc)


if __name__ == "__main__":
    main()
