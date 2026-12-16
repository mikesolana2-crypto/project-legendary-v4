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
