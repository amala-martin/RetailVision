"""Live mode is the default; demo data must be asked for and is labelled on every page.

A failed or unreachable backend must never be replaced by sample data.
"""

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from test_dashboard_smoke import ALL_PAGES, DASHBOARD_DIR, run_page

DEMO_MARK = "DEMO DATA"


# ---------------------------------------------------------------- configuration

def config_in_subprocess(value: str | None) -> str:
    """Import dashboard/config.py in a fresh interpreter with the given RETAILVISION_USE_MOCK value."""
    env = {k: v for k, v in os.environ.items() if k != "RETAILVISION_USE_MOCK"}
    if value is not None:
        env["RETAILVISION_USE_MOCK"] = value
    out = subprocess.run([sys.executable, "-c", "import config; print(config.USE_MOCK, config.MOCK_SETTING_RECOGNISED)"],
                         cwd=DASHBOARD_DIR, env=env, capture_output=True, text=True, check=True)
    return out.stdout.strip()


@pytest.mark.parametrize("value, expected", [
    (None, "False True"),        # unset -> live
    ("", "False True"),
    ("false", "False True"),
    ("0", "False True"),
    ("true", "True True"),       # demo only when explicitly asked for
    ("YES", "True True"),
    (" 1 ", "True True"),
    ("mock", "False False"),     # unrecognised -> live, and flagged
])
def test_use_mock_setting(value, expected):
    assert config_in_subprocess(value) == expected


# ---------------------------------------------------------------- demo mode

@pytest.mark.parametrize("page", ALL_PAGES)
def test_demo_mode_banner_on_every_page(dashboard, page):
    at = run_page(page)
    assert any(DEMO_MARK in w.value for w in at.warning), page
    assert any("DEMO MODE" in w.value for w in at.sidebar.warning)


def test_demo_banner_shows_before_login(dashboard):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(DASHBOARD_DIR / "app.py"), default_timeout=60)
    at.run()
    assert any(DEMO_MARK in w.value for w in at.warning)


# ---------------------------------------------------------------- live mode

@pytest.fixture
def no_mock_data(dashboard, monkeypatch):
    """Fail the test if any sample-data function is called."""
    for name in dir(dashboard.mock_data):
        if name.startswith("mock_"):
            def forbidden(*a, _name=name, **k):
                raise AssertionError(f"live mode used sample data: {_name}")
            monkeypatch.setattr(dashboard.mock_data, name, forbidden)


@pytest.mark.parametrize("page", ALL_PAGES)
def test_live_pages_render_without_demo_data(dashboard, live_backend, seeded_products, no_mock_data, page):
    at = run_page(page)
    assert not any(DEMO_MARK in w.value for w in at.warning)
    assert any(s.value.startswith("Backend connected") for s in at.sidebar.success)


@pytest.fixture
def backend_down(dashboard, monkeypatch):
    monkeypatch.setattr(dashboard.config, "USE_MOCK", False)
    monkeypatch.setattr(dashboard.config, "API_BASE_URL", "http://127.0.0.1:1")  # nothing listens here


@pytest.mark.parametrize("page", ALL_PAGES)
def test_backend_unreachable_shows_errors_not_sample_data(dashboard, backend_down, no_mock_data, page):
    at = run_page(page)
    assert not any(DEMO_MARK in w.value for w in at.warning)
    assert any("not reachable" in e.value for e in at.sidebar.error)
    assert not any(s.value.startswith("All items are above") or s.value.startswith("All caught up")
                   for s in at.success)


def test_overview_backend_unreachable_shows_one_error_and_no_figures(dashboard, backend_down):
    at = run_page("app.py")
    main_errors = [e.value for e in at.main.error]
    assert len(main_errors) == 1 and "needs the RetailVision API" in main_errors[0]
    assert not any('class="rv-kpi-card"' in m.value for m in at.markdown)   # no ₹0 / 0-count cards


@pytest.fixture
def backend_errors(dashboard, monkeypatch):
    """A backend that answers every request with HTTP 500."""
    import requests

    def failing(url, *args, **kwargs):
        r = requests.Response()
        r.status_code = 500
        r._content = b'{"detail": "Internal Server Error"}'
        r.url = url
        return r

    fake = SimpleNamespace(get=failing, post=failing, put=failing, patch=failing, exceptions=requests.exceptions)
    monkeypatch.setattr(dashboard.api_client, "requests", fake)
    monkeypatch.setattr(dashboard.config, "USE_MOCK", False)


@pytest.mark.parametrize("page", ALL_PAGES)
def test_backend_http_errors_are_explained(dashboard, backend_errors, no_mock_data, page):
    at = run_page(page)
    assert any("HTTP 500" in e.value for e in at.sidebar.error)
    assert not any(DEMO_MARK in w.value for w in at.warning)


def test_inventory_page_backend_error_does_not_claim_all_stocked(dashboard, backend_errors):
    at = run_page("pages/3_Inventory.py")
    assert any("Backend returned HTTP 500" in e.value for e in at.main.error)
    assert not any(s.value.startswith("All items are above") for s in at.success)


def test_backend_status_states(dashboard, live_backend, monkeypatch):
    assert dashboard.api_client.get_backend_status()["state"] == "connected"
    monkeypatch.setattr(dashboard.config, "USE_MOCK", True)
    assert dashboard.api_client.get_backend_status()["state"] == "demo"
