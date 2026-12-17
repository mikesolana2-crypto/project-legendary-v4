"""SQLite storage helpers for the local research application."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(database_path: str = "legendary.sqlite3") -> sqlite3.Connection:
    db = sqlite3.connect(database_path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize(database_path: str = "legendary.sqlite3") -> None:
    with connect(database_path) as db:
        db.executescript(SCHEMA.read_text(encoding="utf-8"))


def dashboard_data(database_path: str = "legendary.sqlite3") -> dict:
    with connect(database_path) as db:
        fixtures = [dict(row) for row in db.execute("""
            SELECT f.id, f.competition, f.home_team, f.away_team, f.kickoff_utc,
                   f.verification_status, f.source_name,
                   v.source_name AS verification_source_name,
                   v.source_url AS verification_source_url,
                   v.verified_at_utc AS verification_verified_at_utc,
                   v.method AS verification_method,
                   v.notes AS verification_notes
            FROM fixtures f
            LEFT JOIN fixture_verifications v
              ON v.verification_id = (
                  SELECT verification_id FROM fixture_verifications
                  WHERE fixture_id = f.id
                  ORDER BY verified_at_utc DESC, verification_id DESC LIMIT 1
              )
            WHERE f.verification_status = 'verified'
            ORDER BY f.kickoff_utc
            LIMIT 100
        """)]
        verification_queue = [dict(row) for row in db.execute("""
            SELECT id, competition, home_team, away_team, kickoff_utc,
                   source_name, source_url, retrieved_at_utc
            FROM fixtures
            WHERE verification_status = 'unverified'
            ORDER BY kickoff_utc
            LIMIT 100
        """)]
        predictions = [dict(row) for row in db.execute("""
            SELECT p.id, p.fixture_id, p.created_at_utc, p.model_version,
                   p.probabilities_json, f.home_team, f.away_team, f.kickoff_utc
            FROM predictions p JOIN fixtures f ON f.id = p.fixture_id
            ORDER BY p.created_at_utc DESC LIMIT 100
        """)]
    return {
        "fixtures": fixtures,
        "verification_queue": verification_queue,
        "predictions": predictions,
    }
