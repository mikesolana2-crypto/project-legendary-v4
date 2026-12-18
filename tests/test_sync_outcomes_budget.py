import pytest

from audit.sync_outcomes import sync


def test_sync_outcomes_zero_budget_makes_no_provider_calls(tmp_path):
    class NeverCallClient:
        def fixture_by_id(self, fixture_id):
            pytest.fail("A zero request budget must not call the provider")

    result = sync(str(tmp_path / "empty.db"), NeverCallClient(), max_checks=0)
    assert result == {
        "checked": 0,
        "outcomes_recorded": 0,
        "still_pending": 0,
        "identity_mismatches": 0,
        "budget_exhausted": False,
    }


@pytest.mark.parametrize("limit", [-1, 41, True, 1.5])
def test_sync_outcomes_rejects_invalid_check_budget(tmp_path, limit):
    with pytest.raises(ValueError, match="max_checks"):
        sync(str(tmp_path / "invalid.db"), client=object(), max_checks=limit)


def test_sync_outcomes_stops_cleanly_when_shared_quota_is_exhausted(tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    from database.storage import initialize
    from providers.api_football import ProviderError

    path = str(tmp_path / "quota-exhausted.db")
    initialize(path)
    kickoff = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures VALUES
               ('apifootball-123','League','Home','Away',?,'API-Football',
                'https://provider.example/fixture','2026-12-01T00:00:00Z','verified')""",
            (kickoff,),
        )
        db.execute(
            """INSERT INTO provider_fixture_metadata
               (fixture_id, league_id, season, home_team_id, away_team_id)
               VALUES ('apifootball-123', 39, 2026, 10, 20)"""
        )

    class ExhaustedClient:
        def fixture_by_id(self, fixture_id):
            raise ProviderError("API-Football daily request limit reached (1/day)")

    result = sync(path, ExhaustedClient(), max_checks=1)
    assert result["checked"] == 0
    assert result["budget_exhausted"] is True
    assert result["outcomes_recorded"] == 0
