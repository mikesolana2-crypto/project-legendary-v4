import json

import pytest

import providers.api_football as api
from providers.api_football import ApiFootballClient, ProviderError


def _client_with_payload(payload):
    client = ApiFootballClient.__new__(ApiFootballClient)
    client.get = lambda endpoint, params: payload
    return client


def _row(fixture_id=123, kickoff="2026-12-25T15:00:00+00:00",
         home_id=10, away_id=20, season=2026):
    return {
        "fixture": {"id": fixture_id, "date": kickoff},
        "teams": {
            "home": {"id": home_id, "name": "Home FC"},
            "away": {"id": away_id, "name": "Away FC"},
        },
        "league": {"id": 39, "season": season, "name": "Test League"},
    }


def test_fixture_parser_keeps_only_valid_timezone_aware_records():
    payload = {
        "response": [
            _row(),
            None,
            {"fixture": [], "teams": {}, "league": {}},
            _row(fixture_id="not-an-id"),
            _row(kickoff="2026-12-25T15:00:00"),
            _row(home_id=True),
            _row(home_id=10, away_id=10),
            _row(season=0),
        ]
    }
    result = _client_with_payload(payload).fixtures_for_date("2026-12-25")
    assert len(result) == 1
    assert result[0]["id"] == "apifootball-123"
    assert result[0]["verification_status"] == "unverified"
    assert result[0]["provider_league_id"] == 39
    assert result[0]["provider_home_team_id"] == 10


def test_fixture_parser_rejects_invalid_requested_date_before_calling_provider():
    client = _client_with_payload({"response": []})
    with pytest.raises(ProviderError, match="YYYY-MM-DD"):
        client.fixtures_for_date("25-12-2026")


def test_fixture_parser_skips_malformed_non_list_items():
    client = _client_with_payload({"response": {"unexpected": "object"}})
    assert client.fixtures_for_date("2026-12-25") == []


def test_get_rejects_unapproved_endpoint_before_reserving_quota():
    class Budget:
        def reserve(self):
            raise AssertionError("quota must not be reserved for an invalid endpoint")

    client = ApiFootballClient.__new__(ApiFootballClient)
    client._budget = Budget()
    client.api_key = "test-only"
    with pytest.raises(ProviderError, match="Unsupported"):
        client.get("https://example.com", {})


def test_get_rejects_non_object_provider_json(monkeypatch):
    class Budget:
        def reserve(self):
            return 1

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps([1, 2, 3]).encode()

    client = ApiFootballClient.__new__(ApiFootballClient)
    client._budget = Budget()
    client.api_key = "test-only"
    monkeypatch.setattr(api, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    with pytest.raises(ProviderError, match="invalid response shape"):
        client.get("fixtures", {"date": "2026-12-25"})


def test_fixture_parser_rejects_rows_outside_requested_utc_date():
    payload = {"response": [_row(kickoff="2026-12-26T00:30:00+00:00")]}
    result = _client_with_payload(payload).fixtures_for_date("2026-12-25")
    assert result == []


def test_fixture_parser_rejects_unreasonable_seasons_and_oversized_names():
    invalid_season = _row(season=1800)
    oversized_name = _row()
    oversized_name["teams"]["home"]["name"] = "H" * 201
    payload = {"response": [invalid_season, oversized_name]}
    result = _client_with_payload(payload).fixtures_for_date("2026-12-25")
    assert result == []
