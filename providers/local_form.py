"""Descriptive pre-match form from locally recorded results; no model adjustment."""
import sqlite3
from datetime import datetime

from engine.team_form import recent_form


def local_form_report(database_path, fixture_id, cutoff, limit=5):
    """Report only results recorded before cutoff for the same provider league/season."""
    if cutoff.tzinfo is None:
        raise ValueError("timezone_required")
    with sqlite3.connect(database_path) as db:
        target = db.execute("""SELECT f.kickoff_utc, m.league_id, m.season,
            m.home_team_id, m.away_team_id FROM fixtures f
            JOIN provider_fixture_metadata m ON m.fixture_id=f.id WHERE f.id=?""",
            (fixture_id,)).fetchone()
        if not target:
            raise ValueError("fixture_metadata_missing")
        kickoff = datetime.fromisoformat(target[0].replace("Z", "+00:00"))
        if kickoff.tzinfo is None or cutoff > kickoff:
            raise ValueError("cutoff_after_kickoff_or_invalid")
        rows = db.execute("""SELECT f.id, f.kickoff_utc, m.home_team_id,
            m.away_team_id, o.home_goals, o.away_goals, o.recorded_at_utc
            FROM fixtures f JOIN provider_fixture_metadata m ON m.fixture_id=f.id
            JOIN outcomes o ON o.fixture_id=f.id
            WHERE m.league_id=? AND m.season=? AND f.id<>?
            AND (m.home_team_id IN (?,?) OR m.away_team_id IN (?,?))""",
            (target[1], target[2], fixture_id, target[3], target[4],
             target[3], target[4])).fetchall()
    matches = []
    for fid, date, home, away, hg, ag, recorded in rows:
        try:
            played = datetime.fromisoformat(date.replace("Z", "+00:00"))
            known = datetime.fromisoformat(recorded.replace("Z", "+00:00"))
            if played.tzinfo is None or known.tzinfo is None or played >= cutoff or known >= cutoff:
                continue
        except (ValueError, AttributeError):
            continue
        matches.append({"fixture": {"id": fid, "date": date, "status": {"short": "FT"}},
                        "teams": {"home": {"id": home}, "away": {"id": away}},
                        "goals": {"home": hg, "away": ag}})
    return {"fixture_id": fixture_id, "cutoff": cutoff.isoformat(),
            "home": recent_form(matches, target[3], cutoff, limit),
            "away": recent_form(matches, target[4], cutoff, limit),
            "scope": "local_recorded_results_same_league_season"}
