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
from providers.api_football import ApiFootballClient

FINAL_STATUSES = {"FT", "AET", "PEN"}


def sync(database_path: str, client: ApiFootballClient | None = None) -> dict:
    initialize(database_path)
    client = client or ApiFootballClient()
    now = datetime.now(timezone.utc)
    recent_cutoff = (now - timedelta(days=7)).isoformat().replace('+00:00', 'Z')
    with sqlite3.connect(database_path) as db:
        rows = db.execute(
            """SELECT f.id, f.kickoff_utc
               FROM fixtures f
               JOIN provider_fixture_metadata m ON m.fixture_id=f.id
               LEFT JOIN outcomes o ON o.fixture_id=f.id
               WHERE f.verification_status='verified' AND o.fixture_id IS NULL
                 AND f.kickoff_utc >= ?
               ORDER BY f.kickoff_utc LIMIT 40""",
            (recent_cutoff,)
        ).fetchall()

    checked = recorded = pending = 0
    for fixture_id, kickoff_text in rows:
        kickoff = datetime.fromisoformat(kickoff_text.replace("Z", "+00:00"))
        if kickoff > now:
            continue
        try:
            provider_id = int(fixture_id.removeprefix("apifootball-"))
        except ValueError:
            continue
        payload = client.fixture_by_id(provider_id)
        checked += 1
        items = payload.get("response") or []
        if not items:
            pending += 1
            continue
        item = items[0]
        status = ((item.get("fixture") or {}).get("status") or {}).get("short")
        goals = item.get("goals") or {}
        home_goals, away_goals = goals.get("home"), goals.get("away")
        valid_scores = (
            type(home_goals) is int and home_goals >= 0
            and type(away_goals) is int and away_goals >= 0
        )
        if status not in FINAL_STATUSES or not valid_scores:
            pending += 1
            continue
        source_url = f"https://v3.football.api-sports.io/fixtures?id={provider_id}"
        record(database_path, fixture_id, home_goals, away_goals,
               "API-Football completed fixture result", source_url)
        recorded += 1
    return {"checked": checked, "outcomes_recorded": recorded, "still_pending": pending}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", default="legendary.sqlite3")
    args = parser.parse_args()
    print(json.dumps(sync(args.database), indent=2))
