"""Synchronize completed scores for verified API-Football fixtures.

Usage: python -m audit.sync_outcomes --database legendary.sqlite3
Only completed FT/AET/PEN fixtures are recorded. The provider score is stored
with its source URL; a later manual official-source audit remains advisable.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from audit.record_outcome import record
from database.storage import initialize
from providers.api_football import ApiFootballClient, ProviderError

FINAL_STATUSES = {"FT", "AET", "PEN"}


def _provider_fixture_matches(item: dict, provider_id: int, kickoff_text: str,
                              home_team_id: int, away_team_id: int) -> bool:
    """Reject scores unless the response identifies the exact stored fixture."""
    if not isinstance(item, dict):
        return False
    fixture = item.get("fixture")
    teams = item.get("teams")
    if not isinstance(fixture, dict) or not isinstance(teams, dict):
        return False

    returned_id = fixture.get("id")
    if type(returned_id) is not int or returned_id != provider_id:
        return False

    home = teams.get("home")
    away = teams.get("away")
    if not isinstance(home, dict) or not isinstance(away, dict):
        return False
    if type(home.get("id")) is not int or home["id"] != home_team_id:
        return False
    if type(away.get("id")) is not int or away["id"] != away_team_id:
        return False

    try:
        stored_kickoff = datetime.fromisoformat(kickoff_text.replace("Z", "+00:00"))
        returned_kickoff_text = fixture.get("date")
        if not isinstance(returned_kickoff_text, str):
            return False
        returned_kickoff = datetime.fromisoformat(returned_kickoff_text.replace("Z", "+00:00"))
        if stored_kickoff.tzinfo is None or returned_kickoff.tzinfo is None:
            return False
    except (TypeError, ValueError, AttributeError):
        return False

    return stored_kickoff.astimezone(timezone.utc) == returned_kickoff.astimezone(timezone.utc)


def sync(
    database_path: str,
    client: ApiFootballClient | None = None,
    max_checks: int = 40,
) -> dict:
    if type(max_checks) is not int or not 0 <= max_checks <= 40:
        raise ValueError("max_checks must be an integer between 0 and 40")
    initialize(database_path)
    client = client or ApiFootballClient(database_path=database_path)
    now = datetime.now(timezone.utc)
    recent_cutoff = (now - timedelta(days=7)).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(database_path) as db:
        rows = db.execute(
            """SELECT f.id, f.kickoff_utc, m.home_team_id, m.away_team_id
               FROM fixtures f
               JOIN provider_fixture_metadata m ON m.fixture_id=f.id
               LEFT JOIN outcomes o ON o.fixture_id=f.id
               WHERE f.verification_status='verified' AND o.fixture_id IS NULL
                 AND f.kickoff_utc >= ?
               ORDER BY f.kickoff_utc LIMIT ?""",
            (recent_cutoff, max_checks),
        ).fetchall()

    checked = recorded = pending = identity_mismatches = 0
    budget_exhausted = False
    for fixture_id, kickoff_text, home_team_id, away_team_id in rows:
        kickoff = datetime.fromisoformat(kickoff_text.replace("Z", "+00:00"))
        if kickoff > now:
            continue
        try:
            provider_id = int(fixture_id.removeprefix("apifootball-"))
        except ValueError:
            continue
        try:
            payload = client.fixture_by_id(provider_id)
        except ProviderError as exc:
            if "daily request limit reached" in str(exc):
                budget_exhausted = True
                break
            raise
        checked += 1
        items = payload.get("response") if isinstance(payload, dict) else None
        if not isinstance(items, list) or len(items) != 1 or not _provider_fixture_matches(
            items[0], provider_id, kickoff_text, home_team_id, away_team_id
        ):
            identity_mismatches += 1
            pending += 1
            continue

        item = items[0]
        fixture_data = item.get("fixture")
        status_data = fixture_data.get("status") if isinstance(fixture_data, dict) else None
        status = status_data.get("short") if isinstance(status_data, dict) else None
        goals = item.get("goals")
        if not isinstance(goals, dict):
            goals = {}
        home_goals, away_goals = goals.get("home"), goals.get("away")
        valid_scores = (
            type(home_goals) is int and home_goals >= 0
            and type(away_goals) is int and away_goals >= 0
        )
        if not isinstance(status, str) or status not in FINAL_STATUSES or not valid_scores:
            pending += 1
            continue
        source_url = f"https://v3.football.api-sports.io/fixtures?id={provider_id}"
        record(database_path, fixture_id, home_goals, away_goals,
               "API-Football completed fixture result", source_url)
        recorded += 1
    return {
        "checked": checked,
        "outcomes_recorded": recorded,
        "still_pending": pending,
        "identity_mismatches": identity_mismatches,
        "budget_exhausted": budget_exhausted,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", default="legendary.sqlite3")
    args = parser.parse_args()
    print(json.dumps(sync(args.database), indent=2))
