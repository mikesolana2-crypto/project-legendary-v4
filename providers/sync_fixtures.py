"""Sync a bounded date window from API-Football into SQLite.

Usage: python -m providers.sync_fixtures --from 2026-12-17 --days 3
Each date consumes one API request. Provider records enter as UNVERIFIED;
independently confirm them against an official competition/club source before
promoting them. The free provider plan has a daily quota.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import uuid
from datetime import date, timedelta

from database.storage import initialize
from providers.api_football import ApiFootballClient


def sync(start: date, days: int, database_path: str = "legendary.sqlite3", client: ApiFootballClient | None = None) -> dict:
    if days < 1 or days > 7:
        raise ValueError("days must be between 1 and 7 to protect the provider quota")
    initialize(database_path)
    client = client or ApiFootballClient(database_path=database_path)
    inserted = skipped = requests = 0
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        rows = client.fixtures_for_date(day)
        requests += 1
        with sqlite3.connect(database_path) as db:
            for row in rows:
                db.execute("SAVEPOINT fixture_record")
                provider_id = row.pop("provider_fixture_id")
                league_id = row.pop("provider_league_id")
                season = row.pop("season")
                home_team_id = row.pop("provider_home_team_id")
                away_team_id = row.pop("provider_away_team_id")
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
                    db.execute(
                        """INSERT INTO provider_fixture_metadata
                        (fixture_id, league_id, season, home_team_id, away_team_id)
                        VALUES (?, ?, ?, ?, ?)""",
                        (row["id"], league_id, season, home_team_id, away_team_id),
                    )
                    snapshot_payload = {
                        **row, "provider_fixture_id": provider_id,
                        "provider_league_id": league_id, "season": season,
                        "provider_home_team_id": home_team_id,
                        "provider_away_team_id": away_team_id,
                    }
                    serialized = json.dumps(snapshot_payload, sort_keys=True, separators=(",", ":"))
                    db.execute(
                        """INSERT INTO data_snapshots
                        (id, fixture_id, captured_at_utc, source_name, source_url, payload_json, content_sha256)
                        VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (str(uuid.uuid4()), row["id"], row["retrieved_at_utc"],
                         row["source_name"], row["source_url"], serialized,
                         hashlib.sha256(serialized.encode("utf-8")).hexdigest())
                    )
                    inserted += 1
                    db.execute("RELEASE SAVEPOINT fixture_record")
                except sqlite3.IntegrityError:
                    db.execute("ROLLBACK TO SAVEPOINT fixture_record")
                    db.execute("RELEASE SAVEPOINT fixture_record")
                    skipped += 1
            db.commit()
    return {"dates_checked": days, "api_requests": requests,
            "unverified_fixtures_inserted": inserted, "duplicates_skipped": skipped}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="start", required=True, help="Start date YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--database", default="legendary.sqlite3")
    args = parser.parse_args()
    print(json.dumps(sync(date.fromisoformat(args.start), args.days, args.database), indent=2))
