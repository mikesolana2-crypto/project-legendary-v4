"""Import source-documented fixture CSV rows into SQLite."""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from pathlib import Path

from data.verification import verify_fixture_record


def import_fixtures(csv_path: str, database_path: str = "legendary.sqlite3") -> dict:
    inserted = 0
    rejected: list[dict] = []
    with open(csv_path, newline="", encoding="utf-8-sig") as handle, sqlite3.connect(database_path) as db:
        reader = csv.DictReader(handle)
        expected = {
            "id", "competition", "home_team", "away_team", "kickoff_utc",
            "source_name", "source_url", "retrieved_at_utc", "verification_status",
        }
        if not reader.fieldnames or not expected.issubset(set(reader.fieldnames)):
            raise ValueError(f"CSV must contain columns: {', '.join(sorted(expected))}")

        for line_number, row in enumerate(reader, start=2):
            valid, errors = verify_fixture_record(row)
            if not valid:
                rejected.append({"line": line_number, "errors": errors})
                continue
            try:
                db.execute(
                    """INSERT INTO fixtures
                    (id, competition, home_team, away_team, kickoff_utc, source_name,
                     source_url, retrieved_at_utc, verification_status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    tuple(row[key].strip() for key in (
                        "id", "competition", "home_team", "away_team", "kickoff_utc",
                        "source_name", "source_url", "retrieved_at_utc", "verification_status"
                    ))
                )
                inserted += 1
            except sqlite3.IntegrityError as exc:
                rejected.append({"line": line_number, "errors": [f"database_rejected: {exc}"]})
        db.commit()

    return {"inserted": inserted, "rejected": rejected}
