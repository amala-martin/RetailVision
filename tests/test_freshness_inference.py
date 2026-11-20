"""Inference tests use a tiny stand-in Keras model, so they do not need the trained model.
One optional test exercises the real model when models/freshness/v1 exists."""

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
