from datetime import datetime, timezone

import pytest

from engine.team_form import recent_form


CUTOFF = datetime(2026, 12, 17, tzinfo=timezone.utc)


def match(fid, date, home_goals, away_goals, status="FT"):
    return {"fixture": {"id": fid, "date": date, "status": {"short": status}},
            "teams": {"home": {"id": 1}, "away": {"id": 2}},
            "goals": {"home": home_goals, "away": away_goals}}


def test_away_perspective_and_limit():
    rows = [match(1, "2026-12-10T12:00:00Z", 3, 0),
            match(2, "2026-12-11T12:00:00Z", 1, 1),
            match(3, "2026-12-12T12:00:00Z", 0, 2)]
    result = recent_form(rows, 2, CUTOFF, limit=2)
    assert result == {"matches": 2, "wins": 1, "draws": 1, "losses": 0,
                      "goals_for": 3, "goals_against": 1, "fixture_ids": ["3", "2"]}


def test_invalid_and_incomplete_records_are_skipped():
    rows = [match(1, "2026-12-10T12:00:00Z", None, 1),
            match(2, "2026-12-10T12:00:00", 1, 0),
            match(3, "2026-12-10T12:00:00Z", 1, 0, "NS"),
            match(4, "2026-12-10T12:00:00Z", -1, 0), {}]
    assert recent_form(rows, 1, CUTOFF)["matches"] == 0


@pytest.mark.parametrize("limit", [0, 21])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        recent_form([], 1, CUTOFF, limit)


def test_naive_cutoff_rejected():
    with pytest.raises(ValueError):
        recent_form([], 1, datetime(2026, 12, 17))
