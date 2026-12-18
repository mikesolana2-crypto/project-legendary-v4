import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import app.main as main
from database.storage import dashboard_data, initialize


def _setup_database(tmp_path, monkeypatch):
    path = str(tmp_path / "manual-outcome.db")
    initialize(path)
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures VALUES
               ('past-fx','League','Home FC','Away FC',?,'API-Football',
                'https://provider.example/past','2026-12-01T00:00:00Z','verified')""",
            (past,),
        )
        db.execute(
            """INSERT INTO fixtures VALUES
               ('future-fx','League','Home 2','Away 2',?,'API-Football',
                'https://provider.example/future','2026-12-01T00:00:00Z','verified')""",
            (future,),
        )
    monkeypatch.setattr(main, "DB_PATH", path)
    return path


def _request(**overrides):
    payload = {
        "home_goals": 2,
        "away_goals": 1,
        "source_name": "Official League",
        "source_url": "https://league.example/results/past-fx",
    }
    payload.update(overrides)
    return main.OutcomeRequest.model_validate(payload)


def test_manual_outcome_endpoint_records_score_and_exposes_dashboard_evidence(tmp_path, monkeypatch):
    path = _setup_database(tmp_path, monkeypatch)
    result = main.record_outcome_endpoint("past-fx", _request())

    assert result["outcome"]["home_goals"] == 2
    fixture = next(row for row in dashboard_data(path)["fixtures"] if row["id"] == "past-fx")
    assert fixture["outcome_recorded"] == 1
    assert fixture["outcome_home_goals"] == 2
    assert fixture["outcome_away_goals"] == 1
    assert fixture["outcome_source_name"] == "Official League"
    with sqlite3.connect(path) as db:
        row = db.execute(
            "SELECT home_goals, away_goals, source_name, source_url FROM outcomes"
        ).fetchone()
    assert row == (2, 1, "Official League", "https://league.example/results/past-fx")


@pytest.mark.parametrize("value", [True, False, 1.5, -1])
def test_manual_outcome_model_rejects_boolean_decimal_and_negative_scores(value):
    with pytest.raises(ValidationError):
        _request(home_goals=value)


def test_manual_outcome_endpoint_requires_https_source(tmp_path, monkeypatch):
    _setup_database(tmp_path, monkeypatch)
    with pytest.raises(HTTPException) as error:
        main.record_outcome_endpoint("past-fx", _request(source_url="http://league.example/result"))
    assert error.value.status_code == 400
    assert "HTTPS" in error.value.detail


def test_manual_outcome_endpoint_rejects_future_fixture(tmp_path, monkeypatch):
    _setup_database(tmp_path, monkeypatch)
    with pytest.raises(HTTPException) as error:
        main.record_outcome_endpoint("future-fx", _request())
    assert error.value.status_code == 400
    assert "before kickoff" in error.value.detail


def test_manual_outcome_endpoint_rejects_duplicate_score(tmp_path, monkeypatch):
    _setup_database(tmp_path, monkeypatch)
    request = _request()
    main.record_outcome_endpoint("past-fx", request)
    with pytest.raises(HTTPException) as error:
        main.record_outcome_endpoint("past-fx", request)
    assert error.value.status_code == 409
