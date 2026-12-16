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
            SELECT id, competition, home_team, away_team, kickoff_utc,
                   verification_status, source_name
            FROM fixtures
            WHERE verification_status = 'verified'
            ORDER BY kickoff_utc
            LIMIT 100
        """)]
        verification_queue = [dict(row) for row in db.execute("""
            SELECT id, competition, home_team, away_team, kickoff_utc,
                   source_name, source_url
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
