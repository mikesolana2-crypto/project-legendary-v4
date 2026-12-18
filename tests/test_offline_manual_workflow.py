import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import app.main as main
from database.storage import dashboard_data, initialize


def _database(tmp_path, monkeypatch):
    path = str(tmp_path / "offline.db")
    initialize(path)
    monkeypatch.setattr(main, "DB_PATH", path)
    return path


def _manual_fixture_request(**overrides):
    kickoff = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace("+00:00", "Z")
    payload = {
        "competition": "Premier League",
        "home_team": "Arsenal",
        "away_team": "Chelsea",
        "kickoff_utc": kickoff,
        "source_name": "Official League",
        "source_url": "https://league.example/fixtures/arsenal-chelsea",
        "notes": "Confirmed teams, competition and kickoff against the official fixture listing.",
    }
    payload.update(overrides)
    return main.ManualFixtureRequest.model_validate(payload)


def _manual_forecast_request(**overrides):
    payload = {
        "home_lambda": 1.45,
        "away_lambda": 0.95,
        "source_name": "Official club statistics",
        "source_url": "https://club.example/statistics",
        "notes": "Expected-goal rates entered manually from the cited pre-match statistics.",
    }
    payload.update(overrides)
    return main.ManualForecastRequest.model_validate(payload)


def test_manual_fixture_is_created_and_verified_with_official_evidence(tmp_path, monkeypatch):
    path = _database(tmp_path, monkeypatch)
    result = main.create_manual_fixture_endpoint(_manual_fixture_request())

    assert result["fixture_id"].startswith("manual-")
    assert result["verification_status"] == "verified"
    fixture = dashboard_data(path)["fixtures"][0]
    assert fixture["id"] == result["fixture_id"]
    assert fixture["verification_source_name"] == "Official League"
    assert fixture["verification_method"] == "manual"


def test_manual_fixture_rejects_duplicate_even_if_timestamp_format_differs(tmp_path, monkeypatch):
    _database(tmp_path, monkeypatch)
    request = _manual_fixture_request()
    main.create_manual_fixture_endpoint(request)
    equivalent = request.model_copy(
        update={"kickoff_utc": request.kickoff_utc.replace("Z", "+00:00")}
    )
    with pytest.raises(HTTPException) as error:
        main.create_manual_fixture_endpoint(equivalent)
    assert error.value.status_code == 409


@pytest.mark.parametrize(
    "overrides",
    [
        {"home_team": "Arsenal", "away_team": "Arsenal"},
        {"source_url": "http://league.example/fixture"},
        {"notes": "short"},
    ],
)
def test_manual_fixture_rejects_invalid_input(tmp_path, monkeypatch, overrides):
    _database(tmp_path, monkeypatch)
    if overrides.get("notes") == "short":
        with pytest.raises(ValidationError):
            _manual_fixture_request(**overrides)
        return
    request = _manual_fixture_request(**overrides)
    with pytest.raises(HTTPException) as error:
        main.create_manual_fixture_endpoint(request)
    assert error.value.status_code == 400


def test_manual_fixture_rejects_past_and_timezone_naive_kickoff(tmp_path, monkeypatch):
    _database(tmp_path, monkeypatch)
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with pytest.raises(HTTPException) as error:
        main.create_manual_fixture_endpoint(_manual_fixture_request(kickoff_utc=past))
    assert error.value.status_code == 400

    naive = (datetime.now() + timedelta(days=2)).isoformat()
    with pytest.raises(HTTPException) as error:
        main.create_manual_fixture_endpoint(_manual_fixture_request(kickoff_utc=naive))
    assert error.value.status_code == 400


def test_manual_forecast_uses_supplied_rates_and_creates_auditable_snapshot(tmp_path, monkeypatch):
    path = _database(tmp_path, monkeypatch)
    fixture = main.create_manual_fixture_endpoint(_manual_fixture_request())
    result = main.create_manual_forecast_endpoint(
        fixture["fixture_id"], _manual_forecast_request()
    )

    assert result["input_method"] == "manual_user_supplied_expected_goals"
    assert result["probabilities"]["home_win"] + result["probabilities"]["draw"] + result["probabilities"]["away_win"] == pytest.approx(1.0)
    data = dashboard_data(path)
    prediction = data["predictions"][0]
    assert prediction["model_version"] == "manual-input-independent-poisson-0.1.0"
    assert len(prediction["top_scorelines"]) == 5
    with sqlite3.connect(path) as db:
        payload = db.execute(
            "SELECT payload_json FROM data_snapshots WHERE fixture_id=? ORDER BY captured_at_utc DESC LIMIT 1",
            (fixture["fixture_id"],),
        ).fetchone()[0]
    snapshot = json.loads(payload)
    assert snapshot["input_method"] == "manual_user_supplied_expected_goals"
    assert snapshot["home_lambda"] == 1.45
    assert snapshot["away_lambda"] == 0.95
    assert "not fetched or calculated by a provider" in snapshot["disclaimer"]


def test_manual_forecast_rejects_unverified_fixture(tmp_path, monkeypatch):
    path = _database(tmp_path, monkeypatch)
    kickoff = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures VALUES
               ('unverified-fx','League','Home','Away',?,'Manual',
                'https://league.example/fixture','2026-12-18T00:00:00Z','unverified')""",
            (kickoff,),
        )
    with pytest.raises(HTTPException) as error:
        main.create_manual_forecast_endpoint("unverified-fx", _manual_forecast_request())
    assert error.value.status_code == 400
    assert error.value.detail == "fixture_not_verified"


@pytest.mark.parametrize("value", [True, False, -0.1, 10.1, float("nan"), float("inf")])
def test_manual_forecast_rejects_invalid_goal_rates(value):
    with pytest.raises(ValidationError):
        _manual_forecast_request(home_lambda=value)
