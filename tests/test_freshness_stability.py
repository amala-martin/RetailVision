"""Calibration maths and the unsupported-product flag (no trained model or dataset needed)."""

import numpy as np
import pytest

from freshness.stability import fit_temperature, nll, softmax


def test_softmax_rows_sum_to_one():
    p = softmax(np.array([[1.0, 2.0, 3.0], [1000.0, 0.0, -1000.0]]))
    assert np.allclose(p.sum(1), 1.0) and np.isfinite(p).all()


def test_fit_temperature_recovers_overconfidence():
    # Labels drawn from softmax(z); the model reports 3*z (overconfident) -> fitted T should be ~3.
    rng = np.random.default_rng(0)
    z = rng.normal(size=(20000, 3))
    y = np.array([rng.choice(3, p=row) for row in softmax(z)])
    t = fit_temperature(3 * z, y)
    assert t == pytest.approx(3.0, rel=0.1)
    assert nll(3 * z, y, t) < nll(3 * z, y, 1.0)


def test_temperature_keeps_predicted_class():
    z = np.random.default_rng(1).normal(size=(100, 3)) * 5
    assert (softmax(z / 4).argmax(1) == softmax(z).argmax(1)).all()


def test_predictor_flags_unrecognised_product(stub_predictor, strict_stub_predictor):
    from tests.test_freshness_inference import png_bytes

    assert stub_predictor.predict(png_bytes()).product_recognised is None          # no check configured
    result = strict_stub_predictor.predict(png_bytes())
    assert result.product_recognised is False and result.suggested_product == "Orange"
    strict_stub_predictor.min_product_probability = 0.5
    assert strict_stub_predictor.predict(png_bytes()).product_recognised is True


def test_limitations_describe_the_check():
    from freshness.inference import limitations_for

    meta = {"trained_on": {"x": {"products": ["Banana"]}}, "freshness_temperature": 2.0,
            "unsupported_check": {"min_product_probability": 0.9,
                                  "evaluation": {"caught_unseen_unsupported": 0.55}}}
    text = " ".join(limitations_for(meta))
    assert "rejected" in text and "55%" in text and "calibrated" in text


def test_limitations_name_only_recognised_products():
    """Freshness training covered more produce than the product head recognises (v3: 15 vs 8)."""
    from freshness.inference import limitations_for

    meta = {"product_names": ["Tomato", "Banana"],
            "trained_on": {"fruqdb": {"products": ["Kaki", "Peach", "Tomato"]},
                           "agrifreshnet": {"products": ["Banana", "Tomato"]}}}
    coverage = limitations_for(meta)[0]
    assert coverage.startswith("Supported products: Banana, Tomato. Other produce is unsupported")
    assert "Kaki" not in coverage and "Peach" not in coverage
    assert "4 produce types" in coverage


def test_real_v3_limitations_list_its_eight_products():
    import json

    from core.config import get_settings
    from freshness.inference import limitations_for

    meta = json.loads((get_settings().models_dir / "freshness" / "v3" / "metadata.json").read_text(encoding="utf-8"))
    coverage = limitations_for(meta)[0]
    assert coverage.startswith("Supported products: " + ", ".join(sorted(meta["product_names"])) + ".")
    assert len(meta["product_names"]) == 8
    assert "Avocado" not in coverage.split("(")[0]
