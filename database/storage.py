"""SQLite storage helpers for the local research application."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from engine.poisson import top_scorelines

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
                   v.notes AS verification_notes,
                   CASE WHEN o.fixture_id IS NULL THEN 0 ELSE 1 END AS outcome_recorded,
                   o.home_goals AS outcome_home_goals,
                   o.away_goals AS outcome_away_goals,
                   o.recorded_at_utc AS outcome_recorded_at_utc,
                   o.source_name AS outcome_source_name,
                   o.source_url AS outcome_source_url,
                   CASE WHEN EXISTS (
                       SELECT 1 FROM predictions p2 WHERE p2.fixture_id = f.id
                   ) THEN 1 ELSE 0 END AS has_forecast
            FROM fixtures f
            LEFT JOIN outcomes o ON o.fixture_id = f.id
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
                   p.status, p.probabilities_json, p.home_lambda, p.away_lambda,
                   f.home_team, f.away_team, f.kickoff_utc,
                   ds.source_name AS snapshot_source_name,
                   ds.source_url AS snapshot_source_url,
                   ds.captured_at_utc AS snapshot_captured_at_utc,
                   ds.payload_json AS snapshot_payload_json
            FROM predictions p JOIN fixtures f ON f.id = p.fixture_id
            LEFT JOIN data_snapshots ds ON ds.id = p.snapshot_id
            ORDER BY p.created_at_utc DESC LIMIT 100
        """)]
        for prediction in predictions:
            raw_snapshot = prediction.pop("snapshot_payload_json", None)
            try:
                snapshot = json.loads(raw_snapshot) if raw_snapshot else {}
            except (TypeError, ValueError):
                snapshot = {}
            form = snapshot.get("recent_form") if isinstance(snapshot, dict) else None
            prediction["recent_form"] = form if isinstance(form, dict) else None
            usage = snapshot.get("recent_form_usage") if isinstance(snapshot, dict) else None
            prediction["recent_form_usage"] = usage if isinstance(usage, str) else None
            try:
                prediction["top_scorelines"] = top_scorelines(
                    float(prediction["home_lambda"]),
                    float(prediction["away_lambda"]),
                    limit=5,
                )
            except (KeyError, TypeError, ValueError, ArithmeticError):
                prediction["top_scorelines"] = []
    return {
        "fixtures": fixtures,
        "verification_queue": verification_queue,
        "predictions": predictions,
    }
