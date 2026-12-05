"""Heuristic freshness score (0-100). EXPERIMENTAL, not a validated measurement.

Method (DECISIONS.md D-07): the expected value of fixed class anchors under the
model's predicted probabilities:

    score = 100 * P(Fresh) + 50 * P(Mild) + 0 * P(Rotten)

It is a ranking aid derived from classifier output. It is not model confidence, not
a ripeness measure and not a shelf-life estimate. The anchors and band edges are
initial design choices, not calibrated against measured produce quality.
"""

import numpy as np

from freshness import CLASS_NAMES

METHOD = "heuristic_expected_class_anchor_v1"
CLASS_ANCHORS = {"Fresh": 100.0, "Mild": 50.0, "Rotten": 0.0}
_ANCHOR_VECTOR = np.array([CLASS_ANCHORS[c] for c in CLASS_NAMES])

# (lower bound inclusive, label), checked from the top. UI concept only.
SCORE_BANDS = (
    (90, "Very high"),
    (75, "High"),
    (50, "Moderate"),
    (25, "Low"),
    (0, "Very poor"),
)


def freshness_score(probabilities: np.ndarray) -> np.ndarray | float:
    """Score for one probability vector (shape [3]) or a batch (shape [n, 3])."""
    probs = np.asarray(probabilities, dtype=np.float64)
    if probs.shape[-1] != len(CLASS_NAMES):
        raise ValueError(f"Expected {len(CLASS_NAMES)} class probabilities, got shape {probs.shape}")
    if (probs < 0).any() or not np.allclose(probs.sum(axis=-1), 1.0, atol=1e-3):
        raise ValueError("Probabilities must be non-negative and sum to 1")
    scores = np.clip(probs @ _ANCHOR_VECTOR, 0.0, 100.0)
    return float(scores) if scores.ndim == 0 else scores


def score_band(score: float) -> str:
    if not 0 <= score <= 100:
        raise ValueError("Score must be within 0-100")
    return next(label for lower, label in SCORE_BANDS if score >= lower)
