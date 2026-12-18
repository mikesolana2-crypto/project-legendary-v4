import sqlite3

from providers.openligadb_stage import stage


class FakeClient:
    def __init__(self):
        self.last_change = "2026-12-18T12:00:00Z"
        self.matches_calls = 0

    @staticmethod
    def _league(value):
        return value

    @staticmethod
    def _season(value):
        value = str(value)
        if len(value) != 4 or not value.isdigit():
            raise ValueError("bad season")
        return value

    def last_changed(self, league, season, group=None):
        return {"last_changed": self.last_change}

    def matches(self, league, season, group=None):
        self.matches_calls += 1
        return {
            "data": [{
                "matchID": 1, "leagueShortcut": league, "leagueSeason": season,
                "matchDateTimeUTC": "2026-08-14T15:30:00Z",
                "team1": {"teamName": "Alpha"}, "team2": {"teamName": "Beta"},
                "matchIsFinished": True,
                "matchResults": [{"resultTypeID": 2, "pointsTeam1": 2, "pointsTeam2": 1}],
            }],
            "source": {
                "name": "OpenLigaDB",
                "url": f"https://api.openligadb.de/getmatchdata/{league}/{season}",
                "license": "ODbL-1.0",
                "retrieved_at_utc": f"2026-12-18T12:01:{self.matches_calls:02d}Z",
            },
        }


def test_stage_fetches_full_season_without_invalid_season_wide_change_request(tmp_path):
    path = str(tmp_path / "staging.sqlite3")
    client = FakeClient()

    first = stage(path, "bl1", 2026, client=client)
    second = stage(path, "bl1", 2026, client=client)

    assert first["status"] == "staged"
    assert first["full_fetch_performed"] is True
    assert first["validation"]["finished_with_valid_scores"] == 1
    assert second["status"] == "staged"
    assert second["snapshot_id"] != first["snapshot_id"]
    assert client.matches_calls == 2

    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT COUNT(*) FROM openligadb_snapshots").fetchone()[0]
    assert rows == 2


def test_stage_uses_last_changed_cache_for_matchday(tmp_path):
    path = str(tmp_path / "staging.sqlite3")
    client = FakeClient()

    first = stage(path, "bl1", 2026, group_order_id=1, client=client)
    second = stage(path, "bl1", 2026, group_order_id=1, client=client)

    assert first["status"] == "staged"
    assert second["status"] == "unchanged"
    assert second["snapshot_id"] == first["snapshot_id"]
    assert second["full_fetch_performed"] is False
    assert client.matches_calls == 1


def test_stage_keeps_new_snapshot_when_provider_change_marker_moves(tmp_path):
    path = str(tmp_path / "staging.sqlite3")
    client = FakeClient()
    first = stage(path, "bl1", "2026", client=client)
    client.last_change = "2026-12-19T12:00:00Z"
    second = stage(path, "bl1", "2026", client=client)

    assert second["status"] == "staged"
    assert second["snapshot_id"] != first["snapshot_id"]
    assert client.matches_calls == 2

    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT COUNT(*) FROM openligadb_snapshots").fetchone()[0]
    assert rows == 2


def test_stage_separates_matchday_cache_keys(tmp_path):
    path = str(tmp_path / "staging.sqlite3")
    client = FakeClient()
    stage(path, "bl1", 2026, group_order_id=1, client=client)
    stage(path, "bl1", 2026, group_order_id=2, client=client)
    assert client.matches_calls == 2


def test_stage_rejects_invalid_group_before_network_calls(tmp_path):
    client = FakeClient()
    try:
        stage(str(tmp_path / "staging.sqlite3"), "bl1", 2026, group_order_id=True, client=client)
    except ValueError as exc:
        assert "group_order_id" in str(exc)
    else:
        raise AssertionError("invalid group was accepted")
    assert client.matches_calls == 0
