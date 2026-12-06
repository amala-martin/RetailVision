from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend.schemas.freshness import FreshnessAnalysisOut, Probabilities


def payload(**overrides) -> dict:
    data = dict(
        id=1, created_at=datetime(2026, 12, 5, 10, 0), product_id=None, product_name=None,
        condition="Mild", display_condition="Semi-Fresh", confidence=0.6,
        probabilities={"Fresh": 0.2, "Mild": 0.6, "Rotten": 0.2}, freshness_score=50.0, score_band="Moderate",
        score_method="heuristic_expected_class_anchor_v1", model_version="v2", suggested_product="Orange",
        product_confidence=0.9, image_sha256="a" * 64, image_size_bytes=1234, limitations=["x"],
    )
    data.update(overrides)
    return data


def test_valid_payload_and_naive_time_marked_utc():
    out = FreshnessAnalysisOut(**payload())
    assert out.created_at.tzinfo == timezone.utc
    assert out.model_dump(mode="json")["created_at"].endswith("Z")


@pytest.mark.parametrize("bad", [
    {"condition": "Near-expiry"},                 # dashboard's old label is not a model class
    {"display_condition": "Near-expiry"},
    {"confidence": 1.5},
    {"freshness_score": 101},
    {"freshness_score": -1},
    {"probabilities": {"Fresh": 0.5, "Mild": 0.5, "Rotten": 0.5}},  # does not sum to 1
    {"image_sha256": "abc"},
    {"image_size_bytes": 0},
])
def test_invalid_payloads_rejected(bad):
    with pytest.raises(ValidationError):
        FreshnessAnalysisOut(**payload(**bad))


def test_probabilities_tolerate_rounding():
    assert Probabilities(Fresh=0.3333, Mild=0.3333, Rotten=0.3333)
