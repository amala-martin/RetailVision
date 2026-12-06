"""The API must start even when the freshness model cannot be loaded."""

import io

from PIL import Image

from freshness.inference import ModelNotAvailableError


def failing_loader():
    raise ModelNotAvailableError("Freshness model not found in C:/secret/path")


def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), "red").save(buf, format="PNG")
    return buf.getvalue()


def test_app_starts_without_model_and_analyze_returns_503(make_api_client):
    client = make_api_client(failing_loader)
    assert client.get("/api/v1/health").status_code == 200

    resp = client.post("/api/v1/freshness/analyze", files={"image": ("a.png", png_bytes(), "image/png")})
    assert resp.status_code == 503
    assert "model is not available" in resp.json()["detail"]
    assert "secret" not in resp.text  # server paths are logged, not returned


def test_history_still_readable_without_model(make_api_client):
    client = make_api_client(failing_loader)
    resp = client.get("/api/v1/freshness/analyses")
    assert resp.status_code == 200 and resp.json() == []


def test_loader_called_once_at_startup(make_api_client, stub_predictor):
    calls = []

    def loader():
        calls.append(1)
        return stub_predictor

    client = make_api_client(loader)
    for _ in range(3):
        client.post("/api/v1/freshness/analyze", files={"image": ("a.png", png_bytes(), "image/png")})
    assert calls == [1]


def test_corrupted_model_file_api_still_starts(make_api_client, tmp_path):
    """A damaged model.keras (e.g. interrupted copy) must give 503, not crash the server."""
    import json

    from freshness import CLASS_NAMES
    from freshness.inference import FreshnessPredictor

    model_dir = tmp_path / "v3"
    model_dir.mkdir()
    (model_dir / "model.keras").write_bytes(b"this is not a keras archive")
    (model_dir / "metadata.json").write_text(json.dumps({"version": "v3", "class_names": list(CLASS_NAMES)}))
    client = make_api_client(lambda: FreshnessPredictor(model_dir))
    resp = client.post("/api/v1/freshness/analyze", files={"image": ("a.png", png_bytes(), "image/png")})
    assert resp.status_code == 503
    assert client.get("/api/v1/health").json()["freshness_model"] == "unavailable"
