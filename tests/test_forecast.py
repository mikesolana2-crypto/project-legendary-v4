import sqlite3
from datetime import datetime, timezone

import pytest

from database.storage import initialize
from engine.forecast import create_forecast


def setup_db(path):
    initialize(str(path))
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures
        (id, competition, home_team, away_team, kickoff_utc, source_name,
         source_url, retrieved_at_utc, verification_status)
        VALUES ('fx1','Test League','Alpha','Beta','2099-01-01T20:00:00Z',
        'Official','https://example.com/fx1','2098-12-31T10:00:00Z','verified')""")
    return str(path)


def test_creates_pre_kickoff_forecast(tmp_path):
    db = setup_db(tmp_path / "test.db")
    captured_at = datetime.now(timezone.utc).isoformat()
    result = create_forecast(db, "fx1", {"home_form": [1, 2]}, "Official",
                             "https://example.com/data", captured_at, 1.4, 0.9)
    assert result["prediction_id"]
    assert abs(sum(result["probabilities"][k] for k in ("home_win", "draw", "away_win")) - 1) < 1e-9


def test_rejects_unverified_fixture(tmp_path):
    db = setup_db(tmp_path / "test.db")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE fixtures SET verification_status='unverified' WHERE id='fx1'")
    with pytest.raises(ValueError, match="fixture_not_verified"):
        create_forecast(db, "fx1", {}, "Official", "https://example.com",
                        "2098-12-31T12:00:00Z", 1.0, 1.0)


def test_rejects_post_kickoff_forecast(tmp_path):
    db = setup_db(tmp_path / "test.db")
    with pytest.raises(ValueError, match="snapshot_and_forecast_must_precede_kickoff"):
        create_forecast(db, "fx1", {}, "Official", "https://example.com",
                        "2099-01-02T12:00:00Z", 1.0, 1.0)


def test_rejects_non_finite_snapshot_values(tmp_path):
    db = setup_db(tmp_path / "test.db")
    with pytest.raises(ValueError):
        create_forecast(db, "fx1", {"bad": float("nan")}, "Official",
                        "https://example.com/data",
                        datetime.now(timezone.utc).isoformat(), 1.0, 1.0)
