import io

from PIL import Image

from backend.models import FreshnessAnalysis
from core.config import Settings, get_settings


def png_bytes(size=(120, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (30, 160, 40)).save(buf, format="PNG")
    return buf.getvalue()


def upload(client, data=None, product_id=None, filename="photo.png", mime="image/png"):
    form = {"product_id": str(product_id)} if product_id is not None else {}
    return client.post("/api/v1/freshness/analyze", files={"image": (filename, data or png_bytes(), mime)}, data=form)


def test_analyze_returns_contract_fields_and_saves(api_client, db_session, seeded_products):
    resp = upload(api_client, product_id=seeded_products["Banana"])
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert set(body) == {
        "id", "created_at", "product_id", "product_name", "batch_id", "condition", "display_condition", "confidence",
        "probabilities", "freshness_score", "score_band", "score_method", "model_version", "suggested_product",
        "product_confidence", "image_sha256", "image_size_bytes", "limitations",
    }
    assert body["condition"] == "Mild" and body["display_condition"] == "Semi-Fresh"
    assert set(body["probabilities"]) == {"Fresh", "Mild", "Rotten"}
    assert body["product_name"] == "Banana" and body["suggested_product"] == "Orange"
    assert body["created_at"].endswith("Z")
    assert db_session.query(FreshnessAnalysis).count() == 1


def test_analyze_without_product(api_client):
    resp = upload(api_client)
    assert resp.status_code == 201
    assert resp.json()["product_id"] is None


def test_history_and_get_one(api_client):
    ids = [upload(api_client).json()["id"] for _ in range(3)]
    history = api_client.get("/api/v1/freshness/analyses", params={"limit": 2}).json()
    assert [h["id"] for h in history] == ids[::-1][:2]
    one = api_client.get(f"/api/v1/freshness/analyses/{ids[0]}")
    assert one.status_code == 200 and one.json()["id"] == ids[0]
    assert api_client.get("/api/v1/freshness/analyses/99999").status_code == 404
    assert api_client.get("/api/v1/freshness/analyses", params={"limit": 0}).status_code == 422


def test_invalid_image_is_422_and_not_saved(api_client, db_session):
    resp = upload(api_client, data=b"not an image at all", filename="x.jpg", mime="image/jpeg")
    assert resp.status_code == 422
    assert "readable image" in resp.json()["detail"]
    assert db_session.query(FreshnessAnalysis).count() == 0


def test_oversized_upload_is_413(api_client, db_session):
    api_client.app.dependency_overrides[get_settings] = lambda: Settings(max_upload_mb=1)
    try:
        resp = upload(api_client, data=b"\x00" * (1024 * 1024 + 10))
    finally:
        api_client.app.dependency_overrides.pop(get_settings)
    assert resp.status_code == 413
    assert db_session.query(FreshnessAnalysis).count() == 0


def test_unknown_product_is_404(api_client):
    resp = upload(api_client, product_id=424242)
    assert resp.status_code == 404
    assert "424242" in resp.json()["detail"]


def test_missing_image_field_is_422(api_client):
    assert api_client.post("/api/v1/freshness/analyze", data={"product_id": "1"}).status_code == 422


def test_endpoints_listed_in_openapi(api_client):
    paths = api_client.get("/openapi.json").json()["paths"]
    assert {"/api/v1/freshness/analyze", "/api/v1/freshness/analyses",
            "/api/v1/freshness/analyses/{analysis_id}", "/api/v1/products", "/api/v1/health"} <= set(paths)


def test_root_redirects_to_docs(api_client):
    resp = api_client.get("/", follow_redirects=False)
    assert resp.status_code == 307 and resp.headers["location"] == "/docs"


def test_database_failure_is_503_without_details(api_client, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    def fail_commit(self):
        raise OperationalError("INSERT INTO freshness_analyses", {}, Exception("host 10.0.0.5 refused"))

    monkeypatch.setattr(Session, "commit", fail_commit)
    resp = api_client.post("/api/v1/freshness/analyze", files={"image": ("a.png", png_bytes(), "image/png")})
    assert resp.status_code == 503
    assert "database is unavailable" in resp.json()["detail"]
    assert "10.0.0.5" not in resp.text and "INSERT" not in resp.text


def test_mysql_check_violation_is_409_not_503(api_client, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    def fail_commit(self):
        raise OperationalError("INSERT", {}, Exception(3819, "Check constraint 'x' is violated."))

    monkeypatch.setattr(Session, "commit", fail_commit)
    resp = api_client.post("/api/v1/freshness/analyze", files={"image": ("a.png", png_bytes(), "image/png")})
    assert resp.status_code == 409 and "conflicts" in resp.json()["detail"]
