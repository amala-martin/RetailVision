"""Shared fixtures. Tests use a temporary SQLite database, so no MySQL server is required."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.db.base import Base
from backend.db.session import get_db
from backend.main import create_app
import backend.models  # noqa: F401  (registers models on Base.metadata)


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(engine) -> Iterator[Session]:
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


@pytest.fixture
def client(engine) -> TestClient:
    app = create_app()
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


# ---------------------------------------------------------------- freshness API fixtures

MODEL_PRODUCTS = ["Banana", "Bitter melon", "Cucumber", "Eggplant", "Orange", "Papaya", "Pineapple", "Tomato"]


@pytest.fixture(scope="session")
def stub_predictor(tmp_path_factory):
    """A real FreshnessPredictor around a tiny constant-output Keras model (no trained weights needed).

    Output: P(Fresh, Mild, Rotten) = softmax([0, ln 3, 0]) = (0.2, 0.6, 0.2) -> Mild, score 50;
    product head strongly prefers 'Orange'.
    """
    import json

    import numpy as np
    import tensorflow as tf

    from freshness import CLASS_NAMES, IMAGE_SIZE
    from freshness.inference import FreshnessPredictor

    model_dir = tmp_path_factory.mktemp("stub_model")
    inp = tf.keras.Input((*IMAGE_SIZE, 3))
    pooled = tf.keras.layers.GlobalAveragePooling2D()(inp)
    fresh = tf.keras.layers.Dense(3, activation="softmax", name="freshness")
    prod = tf.keras.layers.Dense(len(MODEL_PRODUCTS), activation="softmax", name="product")
    model = tf.keras.Model(inp, [fresh(pooled), prod(pooled)])
    fresh.set_weights([np.zeros((3, 3), np.float32), np.array([0.0, np.log(3), 0.0], np.float32)])
    product_bias = np.zeros(len(MODEL_PRODUCTS), np.float32)
    product_bias[MODEL_PRODUCTS.index("Orange")] = 4.0
    prod.set_weights([np.zeros((3, len(MODEL_PRODUCTS)), np.float32), product_bias])
    model.save(model_dir / "model.keras")
    meta = {"version": "stub", "class_names": list(CLASS_NAMES), "product_names": MODEL_PRODUCTS,
            "display_names": {"Fresh": "Fresh", "Mild": "Semi-Fresh", "Rotten": "Rotten"},
            "trained_on": {"stubset": {"products": MODEL_PRODUCTS}}}
    (model_dir / "metadata.json").write_text(json.dumps(meta))
    return FreshnessPredictor(model_dir)


@pytest.fixture
def make_api_client(engine):
    """Build a TestClient whose startup (lifespan) runs with the given model loader."""
    clients = []

    def _make(loader) -> TestClient:
        app = create_app(predictor_loader=loader)
        factory = sessionmaker(bind=engine, expire_on_commit=False)

        def override_get_db() -> Iterator[Session]:
            session = factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        client = TestClient(app)
        client.__enter__()  # runs the lifespan (model loading)
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def api_client(make_api_client, stub_predictor) -> TestClient:
    """API client with the stub model loaded."""
    return make_api_client(lambda: stub_predictor)


@pytest.fixture
def seeded_products(db_session):
    """Insert the 8 supported products plus one non-produce product left from before D-48 (hidden by the API)."""
    from backend.db.seed_products import plan_and_seed
    from backend.models import Product
    from decimal import Decimal

    plan_and_seed(db_session, apply=True)
    db_session.add(Product(name="Biscuits", category="packaged", unit="pack",
                           purchase_price=Decimal("10.00"), selling_price=Decimal("15.00")))
    db_session.commit()
    return {p.name: p.id for p in db_session.query(Product).all()}


# ---------------------------------------------------------------- dashboard fixtures

DASHBOARD_DIR = __import__("pathlib").Path(__file__).resolve().parent.parent / "dashboard"


@pytest.fixture
def dashboard(monkeypatch):
    """Dashboard modules (they are imported as top-level modules, as Streamlit does), with a clean state."""
    import sys
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(DASHBOARD_DIR))
    import streamlit as st

    import api_client
    import config
    import freshness_view
    import mock_data

    mock_data.reset_mock_state()
    st.cache_data.clear()
    monkeypatch.setattr(config, "USE_MOCK", True)
    yield SimpleNamespace(api_client=api_client, config=config, view=freshness_view, mock_data=mock_data,
                          sys=sys)
    st.cache_data.clear()


@pytest.fixture
def live_backend(dashboard, api_client, monkeypatch):
    """Live mode: the dashboard's `requests` calls are served by the FastAPI app (stub model, SQLite DB).

    Returns a list recording (method, url, timeout) for each call.
    """
    from types import SimpleNamespace

    import requests

    calls = []
    base = dashboard.config.API_BASE_URL

    def to_requests(resp) -> requests.Response:
        r = requests.Response()
        r.status_code = resp.status_code
        r._content = resp.content
        r.headers.update(resp.headers)
        r.url = str(resp.url)
        r.encoding = "utf-8"
        return r

    def fake_get(url, params=None, timeout=None):
        calls.append(("GET", url, timeout))
        return to_requests(api_client.get(url.removeprefix(base), params=params))

    def fake_post(url, files=None, data=None, json=None, timeout=None):
        calls.append(("POST", url, timeout))
        return to_requests(api_client.post(url.removeprefix(base), files=files, data=data, json=json))

    def fake_patch(url, json=None, timeout=None):
        calls.append(("PATCH", url, timeout))
        return to_requests(api_client.patch(url.removeprefix(base), json=json))

    def fake_put(url, json=None, timeout=None):
        calls.append(("PUT", url, timeout))
        return to_requests(api_client.put(url.removeprefix(base), json=json))

    fake = SimpleNamespace(get=fake_get, post=fake_post, patch=fake_patch, put=fake_put,
                           exceptions=requests.exceptions)
    monkeypatch.setattr(dashboard.api_client, "requests", fake)
    monkeypatch.setattr(dashboard.config, "USE_MOCK", False)
    return calls


@pytest.fixture
def strict_stub_predictor(stub_predictor):
    """The stub with an unsupported-product check its product guess fails (Orange at ~0.89 < 0.95)."""
    import copy

    predictor = copy.copy(stub_predictor)  # shares the Keras model; only the threshold differs
    predictor.min_product_probability = 0.95
    return predictor