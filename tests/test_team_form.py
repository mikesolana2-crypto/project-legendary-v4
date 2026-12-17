from datetime import datetime, timezone
from engine.team_form import recent_form


def test_form_excludes_future_and_duplicates():
    def match(i, date):
        return {"fixture": {"id": i, "date": date, "status": {"short": "FT"}},
                "teams": {"home": {"id": 1}, "away": {"id": 2}},
                "goals": {"home": 2, "away": 1}}
    old = match(1, "2026-12-15T12:00:00Z")
    result = recent_form([old, old, match(2, "2026-12-18T12:00:00Z")], 1,
                         datetime(2026, 12, 17, tzinfo=timezone.utc))
    assert result["matches"] == 1
    assert result["wins"] == 1
    assert result["goals_for"] == 2
