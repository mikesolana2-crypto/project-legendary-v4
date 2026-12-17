"""Record manual fixture verification without overwriting provider provenance."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import sqlite3
from urllib.parse import urlparse
import uuid

from database.storage import initialize


def verify(
    database_path: str,
    fixture_id: str,
    evidence_name: str,
    evidence_url: str,
    notes: str = "",
) -> dict:
    name = evidence_name.strip()
    parsed = urlparse(evidence_url)
    if not name:
        raise ValueError("name the official source used for verification")
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("verification evidence must be an HTTPS URL")
    if len(notes) > 1000:
        raise ValueError("verification notes must be 1000 characters or fewer")

    verification_id = str(uuid.uuid4())
    verified_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    with sqlite3.connect(database_path) as db:
        row = db.execute(
            "SELECT verification_status FROM fixtures WHERE id = ?", (fixture_id,)
        ).fetchone()
        if row is None:
            raise ValueError("unknown_fixture")
        if row[0] == "verified":
            raise ValueError("fixture_already_verified")
        db.execute(
            """INSERT INTO fixture_verifications
               (verification_id, fixture_id, source_name, source_url,
                verified_at_utc, method, notes)
               VALUES (?, ?, ?, ?, ?, 'manual', ?)""",
            (verification_id, fixture_id, name, evidence_url, verified_at, notes.strip()),
        )
        db.execute(
            "UPDATE fixtures SET verification_status='verified' WHERE id=?",
            (fixture_id,),
        )
    return {
        "verification_id": verification_id,
        "verified_at_utc": verified_at,
        "method": "manual",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture_id")
    parser.add_argument("official_source_name")
    parser.add_argument("official_source_url")
    parser.add_argument("--notes", default="")
    parser.add_argument("--database", default="legendary.sqlite3")
    args = parser.parse_args()
    initialize(args.database)
    result = verify(
        args.database, args.fixture_id, args.official_source_name,
        args.official_source_url, args.notes,
    )
    print(f"Fixture manually verified. Evidence ID: {result['verification_id']} · {result['verified_at_utc']}")
