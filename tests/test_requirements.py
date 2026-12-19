"""Dependency files stay consistent with each other, with the code's imports and with the installed environment.

- requirements.txt is the single source of versions (full environment).
- dashboard/requirements.txt is a subset with identical pins.
- requirements-dev.txt adds test-only tools on top of requirements.txt.
"""

import ast
import re
import sys
from importlib.metadata import PackageNotFoundError, packages_distributions, version
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PIN = re.compile(r"^([A-Za-z0-9_.\-]+)(\[[^\]]+\])?==([^\s#;]+)")

# Local top-level modules (dashboard modules are imported as top-level names, as Streamlit does;
# pytest also puts tests/ on sys.path, so one test module may import shared helpers from another).
LOCAL = {"backend", "core", "freshness", "pricing", "dashboard", "tests", "conftest"} | {
    p.stem for folder in ("dashboard", "tests") for p in (ROOT / folder).glob("*.py")}

# Declared packages that are needed although no module imports them directly.
NOT_IMPORTED = {
    "uvicorn": "ASGI server that runs the API (uvicorn backend.main:app)",
    "python-multipart": "FastAPI needs it to parse the image upload form",
    "pymysql": "MySQL driver named in the SQLAlchemy URL (mysql+pymysql://)",
    "cryptography": "MySQL 8 caching_sha2_password authentication",
    "tzdata": "time-zone database for zoneinfo on Windows",
    "httpx": "used by FastAPI/Starlette TestClient",
}


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read_pins(path: Path) -> dict[str, str]:
    pins = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-r "):
            pins.update(read_pins(path.parent / line[3:].strip()))
            continue
        match = PIN.match(line)
        assert match, f"{path.name}: every requirement must be pinned with ==, got {line!r}"
        pins[norm(match.group(1))] = match.group(3)
    return pins


def third_party_imports(*folders: str) -> set[str]:
    found = set()
    for folder in folders:
        for path in (ROOT / folder).rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module]
                else:
                    continue
                for name in names:
                    top = name.split(".")[0]
                    if top not in sys.stdlib_module_names and top not in LOCAL and top != "__future__":
                        found.add(top)
    return found


def distributions_for(modules: set[str]) -> set[str]:
    mapping = packages_distributions()
    missing = sorted(m for m in modules if m not in mapping)
    assert not missing, f"imported but not installed: {missing}"
    return {norm(mapping[m][0]) for m in modules}


RUNTIME = read_pins(ROOT / "requirements.txt")
DEV = read_pins(ROOT / "requirements-dev.txt")
DASHBOARD = read_pins(ROOT / "dashboard" / "requirements.txt")


def test_dashboard_pins_equal_runtime_pins():
    assert DASHBOARD, "dashboard/requirements.txt is empty"
    mismatched = {n: (v, RUNTIME.get(n)) for n, v in DASHBOARD.items() if RUNTIME.get(n) != v}
    assert not mismatched, f"dashboard pin != requirements.txt pin: {mismatched}"


def test_dev_file_extends_runtime_without_overriding():
    assert all(DEV[n] == v for n, v in RUNTIME.items())


def test_every_import_is_declared():
    app = distributions_for(third_party_imports("backend", "core", "freshness", "dashboard"))
    assert not app - set(RUNTIME), f"imported by the app but not in requirements.txt: {sorted(app - set(RUNTIME))}"
    dash = distributions_for(third_party_imports("dashboard"))
    assert not dash - set(DASHBOARD), f"dashboard imports missing from dashboard/requirements.txt: {sorted(dash - set(DASHBOARD))}"
    tests = distributions_for(third_party_imports("tests"))
    assert not tests - set(DEV), f"test imports missing from requirements-dev.txt: {sorted(tests - set(DEV))}"


def test_every_declared_package_is_used():
    used = distributions_for(third_party_imports("backend", "core", "freshness", "dashboard", "tests"))
    unused = set(DEV) - used - set(NOT_IMPORTED)
    assert not unused, f"declared but never imported (remove, or explain in NOT_IMPORTED): {sorted(unused)}"


@pytest.mark.parametrize("name", sorted(DEV))
def test_installed_versions_match_pins(name):
    try:
        installed = version(name)
    except PackageNotFoundError:
        pytest.fail(f"{name} is declared but not installed; run pip install -r requirements-dev.txt")
    assert installed == DEV[name], f"{name}: installed {installed}, pinned {DEV[name]}"


def test_python_version_supported():
    assert sys.version_info[:2] == (3, 11), "RetailVision supports Python 3.11 only (pyproject.toml)"


def test_time_zone_database_available():
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    # Raises ZoneInfoNotFoundError on Windows when tzdata is missing.
    assert ZoneInfo("Asia/Kolkata").utcoffset(datetime(2026, 12, 13)) == timedelta(hours=5, minutes=30)
