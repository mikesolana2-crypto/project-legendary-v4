import sqlite3
from datetime import datetime, timezone, timedelta

import pytest

from providers.api_football import ApiFootballClient, ProviderError
from providers.request_budget import DailyRequestBudget, RequestBudgetError


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b'{"errors":[],"response":[]}'


def _advancing_sleeper(clock_value):
    def sleep(seconds):
        clock_value[0] += timedelta(seconds=seconds)
    return sleep


def test_daily_budget_reserves_atomically_and_resets_by_utc_date(tmp_path):
    path = str(tmp_path / "budget.db")
    clock_value = [datetime(2026, 12, 18, 23, 59, 50, tzinfo=timezone.utc)]
    budget = DailyRequestBudget(
        path, 2, clock=lambda: clock_value[0], sleeper=_advancing_sleeper(clock_value)
    )
    assert budget.reserve() == 1
    assert budget.reserve() == 2
    with pytest.raises(RequestBudgetError, match="limit reached"):
        budget.reserve()

    clock_value[0] = datetime(2026, 12, 19, 0, 0, tzinfo=timezone.utc)
    assert budget.reserve() == 1
    with sqlite3.connect(path) as db:
        rows = db.execute(
            "SELECT request_date_utc, request_count FROM api_request_usage ORDER BY request_date_utc"
        ).fetchall()
    assert rows == [("2026-12-18", 2), ("2026-12-19", 1)]


def test_api_client_shares_daily_and_minute_limits_across_instances(tmp_path, monkeypatch):
    path = str(tmp_path / "client.db")
    clock_value = [datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)]
    sent_at = []
    monkeypatch.setattr(
        "providers.api_football.urlopen",
        lambda request, timeout: sent_at.append(clock_value[0]) or FakeResponse(),
    )
    sleeper = _advancing_sleeper(clock_value)
    first = ApiFootballClient(
        api_key="test-key", database_path=path, daily_request_limit=2,
        clock=lambda: clock_value[0], sleeper=sleeper,
    )
    second = ApiFootballClient(
        api_key="test-key", database_path=path, daily_request_limit=2,
        clock=lambda: clock_value[0], sleeper=sleeper,
    )

    first.get("fixtures", {"date": "2026-12-18"})
    second.get("fixtures", {"date": "2026-12-18"})
    assert (sent_at[1] - sent_at[0]).total_seconds() >= 6.2
    with pytest.raises(ProviderError, match="limit reached"):
        first.get("fixtures", {"date": "2026-12-18"})

    assert len(sent_at) == 2
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT request_count FROM api_request_usage WHERE request_date_utc='2026-12-18'"
        ).fetchone()[0] == 2


@pytest.mark.parametrize("limit", [0, -1, 101])
def test_daily_limit_must_not_exceed_free_tier_ceiling(tmp_path, limit):
    with pytest.raises(ValueError):
        DailyRequestBudget(str(tmp_path / "budget.db"), limit)


def test_usage_reports_current_day_and_next_reset(tmp_path):
    path = str(tmp_path / "usage.db")
    clock_value = datetime(2026, 12, 18, 19, 30, tzinfo=timezone.utc)
    budget = DailyRequestBudget(path, 10, clock=lambda: clock_value)
    assert budget.usage() == {
        "date_utc": "2026-12-18",
        "requests_used": 0,
        "daily_limit": 10,
        "requests_remaining": 10,
        "resets_at_utc": "2026-12-19T00:00:00Z",
    }
    budget.reserve()
    usage = budget.usage()
    assert usage["requests_used"] == 1
    assert usage["requests_remaining"] == 9
