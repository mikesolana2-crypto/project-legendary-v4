import json
import sqlite3

from database.storage import initialize
from providers.build_forecast import build


def _stats(home_played, away_played, scored_home, conceded_home, scored_away, conceded_away):
    return {
        "fixtures": {"played": {"home": home_played, "away": away_played}},
        "goals": {
            "for": {"average": {"home": str(scored_home), "away": str(scored_away)}},
            "against": {"average": {"home": str(conceded_home), "away": str(conceded_away)}},
        },
    }


def test_forecast_snapshot_records_both_team_statistics_requests_and_local_form(tmp_path):
    database = str(tmp_path / "legendary.db")
    initialize(database)
    with sqlite3.connect(database) as db:
        db.execute(
            """INSERT INTO fixtures VALUES
               ('fx-1','Test League','Home FC','Away FC','2099-01-01T20:00:00Z',
                'Official','https://official.example/fx-1','2098-12-31T10:00:00Z','verified')"""
        )
        db.execute(
            "INSERT INTO provider_fixture_metadata VALUES ('fx-1', 39, 2026, 101, 202)"
        )
        # Previously recorded results from the same provider league/season.
        db.execute(
            """INSERT INTO fixtures VALUES
               ('old-home','Test League','Home FC','Other FC','2098-12-10T12:00:00Z',
                'Official','https://official.example/old-home','2098-12-10T13:00:00Z','verified')"""
        )
        db.execute(
            "INSERT INTO provider_fixture_metadata VALUES ('old-home', 39, 2026, 101, 303)"
        )
        db.execute(
            "INSERT INTO outcomes VALUES (?,?,?,?,?,?)",
            ("old-home", "2098-12-10T14:00:00Z", 2, 0, "Official", "https://official.example/old-home-result"),
        )
        db.execute(
            """INSERT INTO fixtures VALUES
               ('old-away','Test League','Other FC','Away FC','2098-12-11T12:00:00Z',
                'Official','https://official.example/old-away','2098-12-11T13:00:00Z','verified')"""
        )
        db.execute(
            "INSERT INTO provider_fixture_metadata VALUES ('old-away', 39, 2026, 404, 202)"
        )
        db.execute(
            "INSERT INTO outcomes VALUES (?,?,?,?,?,?)",
            ("old-away", "2098-12-11T14:00:00Z", 0, 1, "Official", "https://official.example/old-away-result"),
        )

    class FakeClient:
        def __init__(self):
            self.calls = []

        def team_statistics(self, league_id, season, team_id, date):
            self.calls.append((league_id, season, team_id, date))
            if team_id == 101:
                stats = _stats(10, 8, 2.0, 0.8, 1.0, 1.2)
            else:
                stats = _stats(7, 9, 1.1, 1.4, 1.5, 1.8)
            return {"response": stats}

    client = FakeClient()
    result = build(database, "fx-1", client)

    assert len(client.calls) == 2
    assert {call[2] for call in client.calls} == {101, 202}
    assert result["recent_form"]["home"]["wins"] == 1
    assert result["recent_form"]["away"]["wins"] == 1

    with sqlite3.connect(database) as db:
        source_url, payload_text = db.execute(
            "SELECT source_url, payload_json FROM data_snapshots WHERE fixture_id='fx-1'"
        ).fetchone()

    payload = json.loads(payload_text)
    requests = payload["source_requests"]
    assert [request["team_id"] for request in requests] == [101, 202]
    assert all("league=39&season=2026" in request["url"] for request in requests)
    assert all("&date=" in request["url"] for request in requests)
    assert source_url == requests[0]["url"]
    assert payload["home_team_statistics"]["fixtures"]["played"]["home"] == 10
    assert payload["away_team_statistics"]["fixtures"]["played"]["away"] == 9
    assert payload["recent_form_usage"] == "descriptive_only_not_used_in_probabilities"
    assert payload["recent_form"]["home"]["fixture_ids"] == ["old-home"]
    assert payload["recent_form"]["away"]["fixture_ids"] == ["old-away"]


from datetime import datetime, timezone

from providers.build_forecast import _statistics_cutoff_date


def test_statistics_cutoff_excludes_same_day_matches_for_tomorrow_fixture():
    requested = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
    kickoff = datetime(2026, 12, 18, 19, 0, tzinfo=timezone.utc)
    assert _statistics_cutoff_date(requested, kickoff) == "2026-12-16"


def test_statistics_cutoff_for_today_fixture_is_previous_day():
    requested = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
    kickoff = datetime(2026, 12, 17, 19, 0, tzinfo=timezone.utc)
    assert _statistics_cutoff_date(requested, kickoff) == "2026-12-16"


def test_statistics_cutoff_for_future_fixture_never_exceeds_yesterday():
    requested = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
    kickoff = datetime(2027, 1, 10, 19, 0, tzinfo=timezone.utc)
    assert _statistics_cutoff_date(requested, kickoff) == "2026-12-16"


def test_statistics_cutoff_rejects_naive_timestamps():
    requested = datetime(2026, 12, 17, 10, 0)
    kickoff = datetime(2026, 12, 18, 19, 0, tzinfo=timezone.utc)
    import pytest
    with pytest.raises(ValueError, match="timezone_aware"):
        _statistics_cutoff_date(requested, kickoff)
