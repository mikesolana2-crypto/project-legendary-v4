from providers.api_football import ApiFootballClient


def test_provider_fixture_is_unverified_until_independent_check(monkeypatch):
    client = ApiFootballClient(api_key="test-key")
    monkeypatch.setattr(client, "get", lambda endpoint, params: {
        "errors": [],
        "response": [{
            "fixture": {"id": 123, "date": "2027-01-01T15:00:00+00:00",
                        "status": {"short": "NS"}},
            "teams": {"home": {"id": 10, "name": "Alpha"},
                      "away": {"id": 20, "name": "Beta"}},
            "league": {"id": 5, "name": "Test League", "season": 2026},
        }],
    })
    rows = client.fixtures_for_date("2027-01-01")
    assert len(rows) == 1
    assert rows[0]["id"] == "apifootball-123"
    assert rows[0]["verification_status"] == "unverified"
    assert rows[0]["home_team"] == "Alpha"
    assert rows[0]["away_team"] == "Beta"


def test_team_statistics_endpoint_uses_pre_match_cutoff(monkeypatch):
    client = ApiFootballClient(api_key="test-key")
    seen = {}
    monkeypatch.setattr(client, "get", lambda endpoint, params: seen.update(
        endpoint=endpoint, params=params
    ) or {"response": {"fixtures": {"played": {"home": 4}}}})
    result = client.team_statistics(39, 2026, 33, "2026-12-15")
    assert result["response"]["fixtures"]["played"]["home"] == 4
    assert seen == {
        "endpoint": "teams/statistics",
        "params": {"league": 39, "season": 2026, "team": 33, "date": "2026-12-15"},
    }


def test_fixture_sync_persists_provider_metadata(tmp_path, monkeypatch):
    from datetime import date
    import sqlite3
    from providers import sync_fixtures

    class FakeClient:
        def fixtures_for_date(self, day):
            return [{
                "id": "apifootball-321",
                "competition": "Test League",
                "home_team": "Alpha",
                "away_team": "Beta",
                "kickoff_utc": "2027-01-01T15:00:00+00:00",
                "source_name": "API-Football",
                "source_url": "https://v3.football.api-sports.io/fixtures?date=2027-01-01",
                "retrieved_at_utc": "2026-12-31T10:00:00Z",
                "verification_status": "unverified",
                "provider_fixture_id": "321",
                "provider_league_id": 39,
                "season": 2026,
                "provider_home_team_id": 10,
                "provider_away_team_id": 20,
            }]

    monkeypatch.setattr(sync_fixtures, "ApiFootballClient", FakeClient)
    database = str(tmp_path / "sync.db")
    result = sync_fixtures.sync(date(2027, 1, 1), 1, database)
    assert result["unverified_fixtures_inserted"] == 1
    with sqlite3.connect(database) as db:
        metadata = db.execute(
            "SELECT league_id, season, home_team_id, away_team_id "
            "FROM provider_fixture_metadata WHERE fixture_id='apifootball-321'"
        ).fetchone()
    assert metadata == (39, 2026, 10, 20)
