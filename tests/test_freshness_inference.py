"""Inference tests use a tiny stand-in Keras model, so they do not need the trained model.
Optional tests exercise the real models when models/freshness/v1, v2 or v3 exist."""

import io
import json

import numpy as np
import pytest
from PIL import Image

from core.config import get_settings
from freshness import CLASS_NAMES, IMAGE_SIZE
from freshness.inference import FreshnessPredictor, ModelNotAvailableError
from freshness.preprocessing import ImageValidationError

tf = pytest.importorskip("tensorflow")


def png_bytes(color=(10, 200, 10), size=(120, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def write_stub_model(model_dir, bias, class_names=CLASS_NAMES):
    """Constant-output model: softmax(bias) regardless of the image."""
    model_dir.mkdir(parents=True)
    inp = tf.keras.Input((*IMAGE_SIZE, 3))
    pooled = tf.keras.layers.GlobalAveragePooling2D()(inp)
    dense = tf.keras.layers.Dense(3, activation="softmax")
    model = tf.keras.Model(inp, dense(pooled))
    dense.set_weights([np.zeros((3, 3), np.float32), np.array(bias, np.float32)])
    model.save(model_dir / "model.keras")
    meta = {"version": "test", "class_names": list(class_names),
            "display_names": {"Fresh": "Fresh", "Mild": "Semi-Fresh", "Rotten": "Rotten"}}
    (model_dir / "metadata.json").write_text(json.dumps(meta))
    return model_dir


def test_missing_model_raises_clear_error(tmp_path):
    with pytest.raises(ModelNotAvailableError, match="not found"):
        FreshnessPredictor(tmp_path / "absent")


def test_class_mismatch_rejected(tmp_path):
    model_dir = write_stub_model(tmp_path / "m", [0, 0, 0], class_names=["Good", "Bad", "Ugly"])
    with pytest.raises(ModelNotAvailableError, match="do not match"):
        FreshnessPredictor(model_dir)


def test_prediction_structure_and_score(tmp_path):
    # softmax([0, ln 3, 0]) = [0.2, 0.6, 0.2] -> Mild, score 100*0.2 + 50*0.6 = 50
    predictor = FreshnessPredictor(write_stub_model(tmp_path / "m", [0.0, float(np.log(3)), 0.0]))
    result = predictor.predict(png_bytes())

    assert result.condition == "Mild"
    assert result.display_condition == "Semi-Fresh"
    assert result.confidence == pytest.approx(0.6, abs=1e-3)
    assert sum(result.probabilities.values()) == pytest.approx(1.0, abs=1e-3)
    assert result.freshness_score == pytest.approx(50.0, abs=0.1)
    assert result.score_band == "Moderate"
    assert result.model_version == "test"
    assert result.limitations
    assert set(result.to_dict()) >= {"condition", "confidence", "freshness_score", "probabilities"}


def test_invalid_image_rejected_before_inference(tmp_path):
    predictor = FreshnessPredictor(write_stub_model(tmp_path / "m", [0, 0, 0]))
    with pytest.raises(ImageValidationError):
        predictor.predict(b"definitely not an image")


@pytest.mark.skipif(not (get_settings().models_dir / "freshness" / "v1" / "model.keras").exists(),
                    reason="trained model v1 not present")
def test_real_model_loads_and_predicts():
    predictor = FreshnessPredictor(get_settings().models_dir / "freshness" / "v1")
    result = predictor.predict(png_bytes())
    assert result.condition in CLASS_NAMES
    assert 0 <= result.freshness_score <= 100


def write_two_head_stub(model_dir, fresh_bias, product_bias, product_names):
    """Constant-output model with freshness and product heads (v2 layout)."""
    model_dir.mkdir(parents=True)
    inp = tf.keras.Input((*IMAGE_SIZE, 3))
    pooled = tf.keras.layers.GlobalAveragePooling2D()(inp)
    fresh = tf.keras.layers.Dense(3, activation="softmax", name="freshness")
    prod = tf.keras.layers.Dense(len(product_names), activation="softmax", name="product")
    model = tf.keras.Model(inp, [fresh(pooled), prod(pooled)])
    fresh.set_weights([np.zeros((3, 3), np.float32), np.array(fresh_bias, np.float32)])
    prod.set_weights([np.zeros((3, len(product_names)), np.float32), np.array(product_bias, np.float32)])
    model.save(model_dir / "model.keras")
    meta = {"version": "test2", "class_names": list(CLASS_NAMES), "product_names": product_names,
            "display_names": {"Fresh": "Fresh", "Mild": "Semi-Fresh", "Rotten": "Rotten"},
            "trained_on": {"agrifreshnet": {"products": product_names}}}
    (model_dir / "metadata.json").write_text(json.dumps(meta))
    return model_dir


def test_two_head_model_suggests_product(tmp_path):
    names = ["Banana", "Orange", "Tomato"]
    predictor = FreshnessPredictor(write_two_head_stub(tmp_path / "m", [5.0, 0, 0], [0, 4.0, 0], names))
    result = predictor.predict(png_bytes())
    assert result.condition == "Fresh"
    assert result.suggested_product == "Orange"
    assert 0.9 < result.product_confidence <= 1.0
    # Coverage limitation comes from the model's metadata, not a hard-coded dataset.
    assert "Banana, Orange, Tomato" in result.limitations[0]


def test_single_head_model_has_no_product(tmp_path):
    predictor = FreshnessPredictor(write_stub_model(tmp_path / "m", [0, 0, 0]))
    result = predictor.predict(png_bytes())
    assert result.suggested_product is None and result.product_confidence is None


@pytest.mark.skipif(not (get_settings().models_dir / "freshness" / "v2" / "model.keras").exists(),
                    reason="trained model v2 not present")
def test_real_model_v2_predicts_condition_and_product():
    predictor = FreshnessPredictor(get_settings().models_dir / "freshness" / "v2")
    result = predictor.predict(png_bytes())
    assert result.condition in CLASS_NAMES
    assert 0 <= result.freshness_score <= 100
    assert result.suggested_product in predictor.product_names
    assert 0 < result.product_confidence <= 1


@pytest.mark.skipif(not (get_settings().models_dir / "freshness" / "v3" / "model.keras").exists(),
                    reason="trained model v3 not present")
def test_real_model_v3_is_calibrated_and_rejects_non_produce():
    predictor = FreshnessPredictor(get_settings().models_dir / "freshness" / "v3")
    assert predictor.metadata["freshness_temperature"] > 1
    assert predictor.min_product_probability is not None
    noise = np.random.default_rng(0).integers(0, 255, (300, 300, 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(noise).save(buf, format="PNG")
    result = predictor.predict(buf.getvalue())
    assert result.product_recognised is False   # random noise is not a supported product
    assert any("rejected" in note for note in predictor.limitations)
