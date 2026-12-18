import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from database.storage import initialize
from providers.request_budget import DailyRequestBudget


class FakeClient:
    def __init__(self, database_path=None):
        self.database_path = database_path


def _fast_budget(path, limit):
    clock = [datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)]

    def sleep(seconds):
        clock[0] += timedelta(seconds=seconds)

    return DailyRequestBudget(path, limit, clock=lambda: clock[0], sleeper=sleep)


def _seed_verified_fixtures(path, count=5):
    initialize(path)
    kickoff = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(path) as db:
        for i in range(count):
            fixture_id = f"apifootball-{1000 + i}"
            db.execute(
                """INSERT INTO fixtures
                   (id, competition, home_team, away_team, kickoff_utc, source_name,
                    source_url, retrieved_at_utc, verification_status)
                   VALUES (?, 'League', ?, ?, ?, 'API-Football',
                           'https://provider.example/fixture', '2026-12-01T00:00:00Z', 'verified')""",
                (fixture_id, f"Home {i}", f"Away {i}", kickoff),
            )
            db.execute(
                """INSERT INTO provider_fixture_metadata
                   (fixture_id, league_id, season, home_team_id, away_team_id)
                   VALUES (?, 39, 2026, ?, ?)""",
                (fixture_id, 10 + i, 20 + i),
            )


def test_daily_job_allocates_remaining_budget_across_all_phases(tmp_path, monkeypatch):
    import jobs.daily_research as daily

    path = str(tmp_path / "daily.db")
    _seed_verified_fixtures(path)
    monkeypatch.setenv("API_FOOTBALL_DAILY_REQUEST_LIMIT", "10")
    budget = _fast_budget(path, 10)
    fixture_calls = []
    forecast_calls = []
    outcome_calls = []

    monkeypatch.setattr(daily, "ApiFootballClient", FakeClient)

    def fake_fixture_sync(start, days, database_path, client):
        fixture_calls.append(days)
        for _ in range(days):
            budget.reserve()
        return {"dates_checked": days, "api_requests": days}

    def fake_forecast(database_path, fixture_id, client):
        forecast_calls.append(fixture_id)
        budget.reserve()
        budget.reserve()
        return {"fixture_id": fixture_id}

    def fake_outcome_sync(database_path, client, max_checks=40):
        outcome_calls.append(max_checks)
        for _ in range(max_checks):
            budget.reserve()
        return {"checked": max_checks, "outcomes_recorded": 0}

    monkeypatch.setattr(daily, "sync_fixtures", fake_fixture_sync)
    monkeypatch.setattr(daily, "build_forecast", fake_forecast)
    monkeypatch.setattr(daily, "sync_outcomes", fake_outcome_sync)

    result = daily.run(path, fixture_days=3, max_forecasts=5)

    assert fixture_calls == [3]
    assert len(forecast_calls) == 3  # 3 fixture requests leave 7; 3 forecasts cost 6.
    assert result["forecast_budget_slots"] == 3
    assert outcome_calls == [1]
    assert result["outcome_check_budget"] == 1
    assert result["provider_usage"]["requests_used"] == 10
    assert result["provider_usage"]["requests_remaining"] == 0


def test_daily_job_clamps_fixture_sync_to_available_budget(tmp_path, monkeypatch):
    import jobs.daily_research as daily

    path = str(tmp_path / "small-budget.db")
    _seed_verified_fixtures(path)
    monkeypatch.setenv("API_FOOTBALL_DAILY_REQUEST_LIMIT", "2")
    budget = _fast_budget(path, 2)
    fixture_calls = []
    outcome_calls = []

    monkeypatch.setattr(daily, "ApiFootballClient", FakeClient)

    def fake_fixture_sync(start, days, database_path, client):
        fixture_calls.append(days)
        for _ in range(days):
            budget.reserve()
        return {"dates_checked": days, "api_requests": days}

    def unexpected_forecast(*args, **kwargs):
        pytest.fail("No forecast can be budgeted after fixture sync consumes the quota")

    def fake_outcome_sync(database_path, client, max_checks=40):
        outcome_calls.append(max_checks)
        return {"checked": 0, "outcomes_recorded": 0}

    monkeypatch.setattr(daily, "sync_fixtures", fake_fixture_sync)
    monkeypatch.setattr(daily, "build_forecast", unexpected_forecast)
    monkeypatch.setattr(daily, "sync_outcomes", fake_outcome_sync)

    result = daily.run(path, fixture_days=3, max_forecasts=5)

    assert fixture_calls == [2]
    assert result["fixture_days_budgeted"] == 2
    assert result["forecast_budget_slots"] == 0
    assert result["verified_fixture_candidates"] == 0
    assert outcome_calls == []
    assert result["provider_usage"]["requests_used"] == 2


def test_daily_job_rejects_invalid_quota_setting(tmp_path, monkeypatch):
    import jobs.daily_research as daily

    path = str(tmp_path / "invalid.db")
    monkeypatch.setenv("API_FOOTBALL_DAILY_REQUEST_LIMIT", "not-a-number")
    monkeypatch.setattr(daily, "ApiFootballClient", FakeClient)
    with pytest.raises(ValueError):
        daily.run(path)
