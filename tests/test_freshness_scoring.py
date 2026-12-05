import numpy as np
import pytest

from freshness.scoring import freshness_score, score_band


@pytest.mark.parametrize(
    "probs, expected",
    [([1, 0, 0], 100.0), ([0, 1, 0], 50.0), ([0, 0, 1], 0.0), ([0.5, 0, 0.5], 50.0), ([0.6, 0.3, 0.1], 75.0)],
)
def test_score_is_expected_anchor_value(probs, expected):
    assert freshness_score(np.array(probs)) == pytest.approx(expected)


def test_score_differs_from_confidence():
    # Confident-ish "Fresh" (0.6) is still not a score of 60 or 100.
    assert freshness_score([0.6, 0.0, 0.4]) == pytest.approx(60.0)
    assert freshness_score([0.6, 0.4, 0.0]) == pytest.approx(80.0)


def test_batch_scoring():
    scores = freshness_score(np.array([[1, 0, 0], [0, 0, 1]]))
    assert scores.tolist() == [100.0, 0.0]


@pytest.mark.parametrize("bad", [[0.5, 0.5], [0.5, 0.5, 0.5], [-0.1, 0.6, 0.5]])
def test_rejects_invalid_probabilities(bad):
    with pytest.raises(ValueError):
        freshness_score(bad)


@pytest.mark.parametrize(
    "score, band",
    [(100, "Very high"), (90, "Very high"), (89.9, "High"), (75, "High"), (50, "Moderate"),
     (49.9, "Low"), (25, "Low"), (24.9, "Very poor"), (0, "Very poor")],
)
def test_score_bands(score, band):
    assert score_band(score) == band


@pytest.mark.parametrize("bad", [-1, 100.1])
def test_band_rejects_out_of_range(bad):
    with pytest.raises(ValueError):
        score_band(bad)
