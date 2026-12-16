"""Sync a bounded date window from API-Football into SQLite.

Usage: python -m providers.sync_fixtures --from 2026-12-17 --days 3
Each date consumes one API request. The free provider plan has a daily quota.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from database.storage import initialize
from providers.api_football import ApiFootballClient


def sync(start: date, days: int, database_path: str = "legendary.sqlite3") -> dict:
    if days < 1 or days > 7:
        raise ValueError("days must be between 1 and 7 to protect the provider quota")
    client = ApiFootballClient()
    initialize(database_path)
    inserted = skipped = requests = 0
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        rows = client.fixtures_for_date(day)
        requests += 1
        with sqlite3.connect(database_path) as db:
            for row in rows:
                provider_id = row.pop("provider_fixture_id")
                row.pop("provider_league_id", None)
                row.pop("season", None)
                row.pop("status", None)
                try:
                    db.execute(
                        """INSERT INTO fixtures
                        (id, competition, home_team, away_team, kickoff_utc, source_name,
                         source_url, retrieved_at_utc, verification_status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        tuple(row[key] for key in (
                            "id", "competition", "home_team", "away_team", "kickoff_utc",
                            "source_name", "source_url", "retrieved_at_utc", "verification_status"
                        ))
                    )
                    inserted += 1
                except sqlite3.IntegrityError:
                    skipped += 1
            db.commit()
    return {"dates_checked": days, "api_requests": requests,
            "fixtures_inserted": inserted, "duplicates_skipped": skipped}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="start", required=True, help="Start date YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--database", default="legendary.sqlite3")
    args = parser.parse_args()
    print(json.dumps(sync(date.fromisoformat(args.start), args.days, args.database), indent=2))
