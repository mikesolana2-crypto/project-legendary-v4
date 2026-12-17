import pytest

from providers.openfoot import OpenFootClient, OpenFootError, validate_matches


def test_matches_uses_competition_and_season_filters(monkeypatch):
    client = OpenFootClient(api_key="test-key")
    seen = {}
    monkeypatch.setattr(
        client, "get",
        lambda endpoint, params: seen.update(endpoint=endpoint, params=params)
        or {"data": [], "meta": {"count": 0}},
    )
    result = client.matches("comp_premier_league_aze", "2026/27")
    assert result["data"] == []
    assert seen == {
        "endpoint": "matches",
        "params": {"competition": "comp_premier_league_aze", "season": "2026/27"},
    }


def test_validate_matches_counts_finished_scores_and_flags_bad_rows():
    payload = {
        "data": [
            {
                "id": "m1", "competitionId": "league", "kickoffAt": "2026-08-14T15:30:00Z",
                "status": "finished", "homeTeam": {"name": "A"}, "awayTeam": {"name": "B"},
                "score": {"home": 1, "away": 0},
            },
            {
                "id": "m2", "competitionId": "league", "kickoffAt": "2026-08-15T15:30:00Z",
                "status": "finished", "homeTeam": {"name": "C"}, "awayTeam": {"name": "D"},
                "score": None,
            },
            {"id": "m3"},
        ],
        "meta": {"sources": [{"name": "example"}]},
    }
    result = validate_matches(payload)
    assert result["total"] == 3
    assert result["finished"] == 2
    assert result["finished_with_valid_scores"] == 1
    assert result["invalid_records"][0]["reason"] == "missing_fields"
    assert result["source_metadata_present"] is True


def test_validate_matches_rejects_missing_data():
    with pytest.raises(ValueError):
        validate_matches({})


def test_openfoot_requires_key(monkeypatch):
    monkeypatch.delenv("OPENFOOT_API_KEY", raising=False)
    with pytest.raises(OpenFootError, match="OPENFOOT_API_KEY"):
        OpenFootClient()
