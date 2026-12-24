from datetime import datetime, timedelta, timezone
import sqlite3

import pytest

from audit.sync_outcomes import sync
from database.storage import initialize


def _database(tmp_path):
    path = str(tmp_path / "outcomes.db")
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
    return path, kickoff


def _item(kickoff, **overrides):
    item = {
        "fixture": {"id": 123, "date": kickoff, "status": {"short": "FT"}},
        "teams": {"home": {"id": 10}, "away": {"id": 20}},
        "goals": {"home": 2, "away": 1},
    }
    for key, value in overrides.items():
        item[key] = value
    return item


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.requested_ids = []

    def fixture_by_id(self, fixture_id):
        self.requested_ids.append(fixture_id)
        return {"response": self.response}


def test_sync_records_score_only_for_exact_fixture_identity(tmp_path):
    path, kickoff = _database(tmp_path)
    client = FakeClient([_item(kickoff)])

    result = sync(path, client)

    assert result == {
        "checked": 1,
        "outcomes_recorded": 1,
        "still_pending": 0,
        "identity_mismatches": 0,
        "budget_exhausted": False,
    }
    assert client.requested_ids == [123]
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT home_goals, away_goals FROM outcomes WHERE fixture_id='apifootball-123'"
        ).fetchone() == (2, 1)


@pytest.mark.parametrize(
    "overrides",
    [
        {"fixture": {"id": 999, "date": "2026-12-16T00:00:00Z", "status": {"short": "FT"}}},
        {"teams": {"home": {"id": 999}, "away": {"id": 20}}},
        {"teams": {"home": {"id": 10}, "away": {"id": 999}}},
        {"fixture": {"id": 123, "date": "2026-12-15T00:00:00Z", "status": {"short": "FT"}}},
    ],
)
def test_sync_rejects_mismatched_fixture_identity(tmp_path, overrides):
    path, kickoff = _database(tmp_path)
    client = FakeClient([_item(kickoff, **overrides)])

    result = sync(path, client)

    assert result["outcomes_recorded"] == 0
    assert result["identity_mismatches"] == 1
    assert result["still_pending"] == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0] == 0


def test_sync_rejects_ambiguous_multiple_fixture_rows(tmp_path):
    path, kickoff = _database(tmp_path)
    client = FakeClient([_item(kickoff), _item(kickoff)])

    result = sync(path, client)

    assert result["outcomes_recorded"] == 0
    assert result["identity_mismatches"] == 1
    assert result["still_pending"] == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0] == 0


def test_sync_leaves_non_final_status_pending(tmp_path):
    path, kickoff = _database(tmp_path)
    item = _item(kickoff)
    item["fixture"]["status"]["short"] = "HT"
    client = FakeClient([item])

    result = sync(path, client)

    assert result["outcomes_recorded"] == 0
    assert result["identity_mismatches"] == 0
    assert result["still_pending"] == 1

def test_sync_rejects_malformed_provider_response_without_crashing(tmp_path):
    path, _ = _database(tmp_path)
    client = FakeClient(None)

    result = sync(path, client)

    assert result["outcomes_recorded"] == 0
    assert result["identity_mismatches"] == 1
    assert result["still_pending"] == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0] == 0

@pytest.mark.parametrize(
    "home_goals,away_goals",
    [(True, 1), (1, False), (1.5, 2), (-1, 1), (1, -1)],
)
def test_sync_leaves_invalid_scores_pending(tmp_path, home_goals, away_goals):
    path, kickoff = _database(tmp_path)
    item = _item(kickoff)
    item["goals"] = {"home": home_goals, "away": away_goals}
    client = FakeClient([item])

    result = sync(path, client)

    assert result["outcomes_recorded"] == 0
    assert result["identity_mismatches"] == 0
    assert result["still_pending"] == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0] == 0


def test_sync_rejects_non_object_response_item(tmp_path):
    path, _ = _database(tmp_path)
    client = FakeClient([None])

    result = sync(path, client)

    assert result["outcomes_recorded"] == 0
    assert result["identity_mismatches"] == 1
    assert result["still_pending"] == 1


@pytest.mark.parametrize(
    "fixture_status,goals",
    [
        (None, {"home": 2, "away": 1}),
        ("FT", None),
        ("FT", []),
        ([], {"home": 2, "away": 1}),
        ({"short": []}, {"home": 2, "away": 1}),
    ],
)
def test_sync_keeps_malformed_status_or_goal_shapes_pending(tmp_path, fixture_status, goals):
    path, kickoff = _database(tmp_path)
    item = _item(kickoff)
    item["fixture"]["status"] = fixture_status
    item["goals"] = goals
    result = sync(path, FakeClient([item]))
    assert result["outcomes_recorded"] == 0
    assert result["still_pending"] == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0] == 0
