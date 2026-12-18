"""Record a final score from a documented result source.

Usage: python -m audit.record_outcome fixture-id 2 1 "Official league" https://...
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from urllib.parse import urlparse

from database.storage import initialize


def record(database_path: str, fixture_id: str, home_goals: int, away_goals: int,
           source_name: str, source_url: str) -> None:
    if type(home_goals) is not int or type(away_goals) is not int:
        raise ValueError("goals must be integers")
    if home_goals < 0 or away_goals < 0:
        raise ValueError("goals cannot be negative")
    parsed = urlparse(source_url)
    if parsed.scheme != "https" or not parsed.netloc or not source_name.strip():
        raise ValueError("result source name and HTTPS URL are required")
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(database_path) as db:
        fixture = db.execute(
            "SELECT verification_status, kickoff_utc FROM fixtures WHERE id=?",
            (fixture_id,),
        ).fetchone()
        if fixture is None or fixture[0] != "verified":
            raise ValueError("only verified fixtures can receive outcomes")
        kickoff = datetime.fromisoformat(fixture[1].replace("Z", "+00:00"))
        if datetime.now(timezone.utc) < kickoff:
            raise ValueError("cannot record a final result before kickoff")
        db.execute(
            """INSERT INTO outcomes
            (fixture_id, recorded_at_utc, home_goals, away_goals, source_name, source_url)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (fixture_id, now, home_goals, away_goals, source_name.strip(), source_url),
        )
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture_id")
    parser.add_argument("home_goals", type=int)
    parser.add_argument("away_goals", type=int)
    parser.add_argument("source_name")
    parser.add_argument("source_url")
    parser.add_argument("--database", default="legendary.sqlite3")
    args = parser.parse_args()
    initialize(args.database)
    record(args.database, args.fixture_id, args.home_goals, args.away_goals,
           args.source_name, args.source_url)
    print("Outcome recorded.")
