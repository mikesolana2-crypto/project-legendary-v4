"""Promote a fixture only after checking an official source.

Usage: python -m providers.verify_fixture apifootball-123 "Official league site" https://...
"""
from __future__ import annotations

import argparse
import sqlite3
from urllib.parse import urlparse

from database.storage import initialize


def verify(database_path: str, fixture_id: str, evidence_name: str, evidence_url: str) -> None:
    parsed = urlparse(evidence_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("verification evidence must be an HTTPS URL")
    if not evidence_name.strip():
        raise ValueError("name the official source used for verification")
    with sqlite3.connect(database_path) as db:
        row = db.execute(
            "SELECT verification_status FROM fixtures WHERE id = ?", (fixture_id,)
        ).fetchone()
        if row is None:
            raise ValueError("unknown_fixture")
        if row[0] == "verified":
            raise ValueError("fixture_already_verified")
        db.execute(
            """UPDATE fixtures SET verification_status='verified',
               source_name=?, source_url=? WHERE id=?""",
            (evidence_name.strip(), evidence_url, fixture_id),
        )
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture_id")
    parser.add_argument("official_source_name")
    parser.add_argument("official_source_url")
    parser.add_argument("--database", default="legendary.sqlite3")
    args = parser.parse_args()
    initialize(args.database)
    verify(args.database, args.fixture_id, args.official_source_name, args.official_source_url)
    print("Fixture promoted to verified after manual source check.")
