import hashlib
import io

import pytest
from PIL import Image

from backend.models import FreshnessAnalysis
from backend.services.freshness_service import AnalysisError, ModelState, analyze_image, list_analyses

MB = 1024 * 1024


def png_bytes(size=(120, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 120, 30)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def state(stub_predictor) -> ModelState:
    return ModelState(predictor=stub_predictor)


def test_saves_exactly_one_row_with_prediction_metadata(db_session, state, seeded_products):
    data = png_bytes()
    out = analyze_image(db_session, state, data, seeded_products["Tomato"], max_bytes=MB)

    rows = db_session.query(FreshnessAnalysis).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.id == out.id
    assert row.predicted_condition == "Mild" and out.display_condition == "Semi-Fresh"
    assert float(row.freshness_score) == pytest.approx(50.0, abs=0.1)
    assert row.image_sha256 == hashlib.sha256(data).hexdigest()
    assert row.image_size_bytes == len(data)
    assert row.product_id == seeded_products["Tomato"] and out.product_name == "Tomato"
    assert out.suggested_product == "Orange"   # model guess is kept separate from the user's selection
    assert out.limitations


def test_no_image_bytes_are_stored(db_session, state):
    analyze_image(db_session, state, png_bytes(), None, max_bytes=MB)
    columns = {c.name for c in FreshnessAnalysis.__table__.columns}
    assert not {"image", "image_bytes", "image_data", "photo"} & columns


@pytest.mark.parametrize("data, max_bytes, status", [
    (b"x" * 2000, 1000, 413),            # too large (checked before anything else)
    (b"", MB, 422),                      # empty
    (b"definitely not an image", MB, 422),
])
def test_rejected_uploads_save_nothing(db_session, state, data, max_bytes, status):
    with pytest.raises(AnalysisError) as exc:
        analyze_image(db_session, state, data, None, max_bytes=max_bytes)
    assert exc.value.status_code == status
    assert db_session.query(FreshnessAnalysis).count() == 0


def test_unknown_product_rejected(db_session, state):
    with pytest.raises(AnalysisError) as exc:
        analyze_image(db_session, state, png_bytes(), 999, max_bytes=MB)
    assert exc.value.status_code == 404
    assert db_session.query(FreshnessAnalysis).count() == 0


def test_model_unavailable_is_503(db_session):
    with pytest.raises(AnalysisError) as exc:
        analyze_image(db_session, ModelState(load_error="missing"), png_bytes(), None, max_bytes=MB)
    assert exc.value.status_code == 503
    assert db_session.query(FreshnessAnalysis).count() == 0


def test_history_newest_first(db_session, state):
    first = analyze_image(db_session, state, png_bytes((100, 100)), None, max_bytes=MB)
    second = analyze_image(db_session, state, png_bytes((110, 100)), None, max_bytes=MB)
    history = list_analyses(db_session, state, limit=10)
    assert [h.id for h in history] == [second.id, first.id]
    assert len(list_analyses(db_session, state, limit=1)) == 1


def test_unrecognised_product_rejected_and_not_saved(db_session, strict_stub_predictor, seeded_products):
    with pytest.raises(AnalysisError) as exc:
        analyze_image(db_session, ModelState(predictor=strict_stub_predictor), png_bytes(),
                      seeded_products["Tomato"], max_bytes=MB)
    assert exc.value.status_code == 422
    assert exc.value.detail.startswith("Unsupported or unrecognised product.")
    assert db_session.query(FreshnessAnalysis).count() == 0


def test_database_failure_during_save_rolls_back(db_session, state, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def fail_commit():
        raise OperationalError("INSERT", {}, Exception("MySQL server has gone away"))

    monkeypatch.setattr(db_session, "commit", fail_commit)
    with pytest.raises(OperationalError):
        analyze_image(db_session, state, png_bytes(), None, max_bytes=MB)
    monkeypatch.undo()
    assert db_session.query(FreshnessAnalysis).count() == 0   # nothing half-saved; session still usable
