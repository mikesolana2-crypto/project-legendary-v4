import json
from urllib.error import HTTPError

import pytest

from providers.openligadb import OpenLigaDBClient, OpenLigaDBError, validate_matches


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_matches_uses_documented_path_and_records_source(monkeypatch):
    client = OpenLigaDBClient()
    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["agent"] = request.get_header("User-agent")
        seen["timeout"] = timeout
        return FakeResponse([])

    monkeypatch.setattr("providers.openligadb.urlopen", fake_urlopen)
    result = client.matches("bl1", 2026, 8)

    assert seen["url"] == "https://api.openligadb.de/getmatchdata/bl1/2026/8"
    assert "ProjectLegendaryV4" in seen["agent"]
    assert seen["timeout"] == 15
    assert result["data"] == []
    assert result["source"]["license"] == "ODbL-1.0"


def test_last_changed_uses_lightweight_change_endpoint(monkeypatch):
    client = OpenLigaDBClient()
    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        return FakeResponse("2026-12-18T12:00:00Z")

    monkeypatch.setattr("providers.openligadb.urlopen", fake_urlopen)
    result = client.last_changed("bl1", "2026", 8)

    assert seen["url"] == "https://api.openligadb.de/getlastchangedate/bl1/2026/8"
    assert result["last_changed"] == "2026-12-18T12:00:00Z"


@pytest.mark.parametrize("league,season,group", [
    ("../secret", 2026, None), ("bl1", "26/27", None), ("bl1", 2026, 0),
    ("bl1", 2026, True),
])
def test_rejects_invalid_endpoint_parameters(league, season, group):
    with pytest.raises(ValueError):
        OpenLigaDBClient().matches(league, season, group)


def test_validator_uses_only_result_type_two_as_final_score():
    base = {
        "leagueShortcut": "bl1",
        "leagueSeason": 2026,
        "matchDateTimeUTC": "2026-08-14T15:30:00Z",
        "team1": {"teamName": "Alpha"},
        "team2": {"teamName": "Beta"},
        "matchIsFinished": True,
    }
    payload = {
        "data": [
            {**base, "matchID": 1, "matchResults": [
                {"resultTypeID": 1, "pointsTeam1": 1, "pointsTeam2": 0},
                {"resultTypeID": 2, "pointsTeam1": 2, "pointsTeam2": 1},
            ]},
            {**base, "matchID": 2, "matchResults": [
                {"resultTypeID": 1, "pointsTeam1": 0, "pointsTeam2": 0},
            ]},
            {**base, "matchID": 3, "matchResults": [
                {"resultTypeID": 2, "pointsTeam1": True, "pointsTeam2": 0},
            ]},
        ],
        "source": {"name": "OpenLigaDB", "url": "https://api.openligadb.de/getmatchdata/bl1/2026"},
    }

    report = validate_matches(payload)

    assert report["total"] == 3
    assert report["finished"] == 3
    assert report["finished_with_valid_scores"] == 1
    assert [item["reason"] for item in report["invalid_records"]] == [
        "final_result_missing_or_ambiguous", "invalid_final_score"
    ]
    assert report["source_metadata_present"] is True


def test_validator_flags_duplicate_ids_invalid_rows_and_unfinished_matches():
    base = {
        "leagueShortcut": "bl1", "leagueSeason": 2026,
        "matchDateTimeUTC": "2026-08-14T15:30:00Z",
        "team1": {"teamName": "Alpha"}, "team2": {"teamName": "Beta"},
        "matchIsFinished": False,
    }
    report = validate_matches({"data": [
        {**base, "matchID": 1, "matchResults": []},
        {**base, "matchID": 1, "matchResults": []},
        None,
        {**base, "matchID": 4, "matchDateTimeUTC": "not-a-date"},
    ]})

    assert report["duplicate_match_ids"] == ["1"]
    assert report["finished"] == 0
    assert report["valid_kickoff_dates"] == 2
    assert [item["reason"] for item in report["invalid_records"]] == ["match_not_object", "invalid_kickoff"]


def test_http_errors_are_reported_without_response_body(monkeypatch):
    def fail(*args, **kwargs):
        raise HTTPError("https://api.openligadb.de/", 429, "Too Many Requests", {}, None)

    monkeypatch.setattr("providers.openligadb.urlopen", fail)
    with pytest.raises(OpenLigaDBError, match="HTTP 429"):
        OpenLigaDBClient().matches("bl1", 2026)
