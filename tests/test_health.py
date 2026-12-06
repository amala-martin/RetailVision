from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.db.session import get_db
from backend.main import create_app


def test_health_ok_with_database(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    # `client` does not run the app lifespan, so no model is loaded: the API reports itself degraded.
    assert response.json() == {"status": "degraded", "database": "ok", "freshness_model": "unavailable"}


def test_health_reports_loaded_model(api_client):
    assert api_client.get("/api/v1/health").json() == {"status": "ok", "database": "ok", "freshness_model": "stub"}


def test_health_degraded_when_database_unreachable():
    # Port 1 refuses connections, simulating a stopped MySQL server.
    engine = create_engine("mysql+pymysql://u:p@127.0.0.1:1/db", connect_args={"connect_timeout": 1})
    factory = sessionmaker(bind=engine)

    def broken_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = broken_db
    response = TestClient(app).get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded" and body["database"] == "unavailable"
    assert "127.0.0.1" not in response.text
