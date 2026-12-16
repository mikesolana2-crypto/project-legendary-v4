"""Audit only forecasts whose timestamp predates the recorded kickoff."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime


def build_report(database_path: str = "legendary.sqlite3") -> dict:
    with sqlite3.connect(database_path) as db:
        rows = db.execute("""
            SELECT p.created_at_utc, f.kickoff_utc, o.home_goals, o.away_goals,
                   p.probabilities_json
            FROM predictions p
            JOIN fixtures f ON f.id = p.fixture_id
            JOIN outcomes o ON o.fixture_id = f.id
            WHERE f.verification_status = 'verified'
        """).fetchall()

    eligible = []
    excluded = 0
    for created, kickoff, hg, ag, payload in rows:
        forecast_time = datetime.fromisoformat(created.replace("Z", "+00:00"))
        kickoff_time = datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
        if forecast_time >= kickoff_time:
            excluded += 1
            continue
        eligible.append((hg, ag, json.loads(payload)))

    if not eligible:
        return {
            "eligible_forecasts": 0,
            "excluded_post_kickoff_forecasts": excluded,
            "message": "No eligible pre-kickoff forecasts with recorded outcomes yet.",
            "metrics": None,
        }

    # The full report is added as supported forecast types become available.
    return {
        "eligible_forecasts": len(eligible),
        "excluded_post_kickoff_forecasts": excluded,
        "message": "Forecasts are eligible for scoring. Missing metric fields are not inferred.",
        "metrics": None,
    }
