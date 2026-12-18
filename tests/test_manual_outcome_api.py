import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main
from database.storage import initialize


@pytest.fixture
def api(tmp_path, monkeypatch):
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
    main.app.dependency_overrides[main.require_dashboard_auth] = lambda: True
    with TestClient(main.app) as client:
        yield client, path
    main.app.dependency_overrides.clear()


def test_manual_outcome_endpoint_records_score_and_source(api):
    client, path = api
    response = client.post(
        "/api/fixtures/past-fx/outcome",
        json={
            "home_goals": 2,
            "away_goals": 1,
            "source_name": "Official League",
            "source_url": "https://league.example/results/past-fx",
        },
    )
    assert response.status_code == 200
    assert response.json()["outcome"]["home_goals"] == 2
    fixture = client.get("/api/dashboard").json()["fixtures"][0]
    assert fixture["outcome_recorded"] == 1
    assert fixture["outcome_home_goals"] == 2
    assert fixture["outcome_away_goals"] == 1
    assert fixture["outcome_source_name"] == "Official League"
    with sqlite3.connect(path) as db:
        row = db.execute(
            "SELECT home_goals, away_goals, source_name, source_url FROM outcomes"
        ).fetchone()
    assert row == (2, 1, "Official League", "https://league.example/results/past-fx")


def test_manual_outcome_endpoint_rejects_boolean_and_negative_scores(api):
    client, _ = api
    base = {
        "away_goals": 1,
        "source_name": "Official League",
        "source_url": "https://league.example/results/past-fx",
    }
    boolean = client.post("/api/fixtures/past-fx/outcome", json={**base, "home_goals": True})
    negative = client.post("/api/fixtures/past-fx/outcome", json={**base, "home_goals": -1})
    assert boolean.status_code == 422
    assert negative.status_code == 422


def test_manual_outcome_endpoint_requires_https_source(api):
    client, _ = api
    response = client.post(
        "/api/fixtures/past-fx/outcome",
        json={
            "home_goals": 0,
            "away_goals": 0,
            "source_name": "Official League",
            "source_url": "http://league.example/results/past-fx",
        },
    )
    assert response.status_code == 400
    assert "HTTPS" in response.json()["detail"]


def test_manual_outcome_endpoint_rejects_future_fixture(api):
    client, _ = api
    response = client.post(
        "/api/fixtures/future-fx/outcome",
        json={
            "home_goals": 1,
            "away_goals": 0,
            "source_name": "Official League",
            "source_url": "https://league.example/results/future-fx",
        },
    )
    assert response.status_code == 400
    assert "before kickoff" in response.json()["detail"]


def test_manual_outcome_endpoint_rejects_duplicate_score(api):
    client, _ = api
    payload = {
        "home_goals": 2,
        "away_goals": 1,
        "source_name": "Official League",
        "source_url": "https://league.example/results/past-fx",
    }
    assert client.post("/api/fixtures/past-fx/outcome", json=payload).status_code == 200
    duplicate = client.post("/api/fixtures/past-fx/outcome", json=payload)
    assert duplicate.status_code == 409
