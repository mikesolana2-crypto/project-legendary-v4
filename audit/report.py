"""Score only forecasts timestamped before kickoff and with known outcomes."""
from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timezone


def _aware(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("database timestamps must include timezone")
    return parsed.astimezone(timezone.utc)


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
        if _aware(created) >= _aware(kickoff):
            excluded += 1
            continue
        eligible.append((int(hg), int(ag), json.loads(payload)))

    if not eligible:
        return {
            "eligible_forecasts": 0,
            "excluded_post_kickoff_forecasts": excluded,
            "message": "No eligible pre-kickoff forecasts with recorded outcomes yet.",
            "metrics": None,
        }

    scores = {"1x2_brier": [], "1x2_log_loss": [],
              "over_2_5_brier": [], "over_2_5_log_loss": [],
              "btts_brier": [], "btts_log_loss": []}
    for hg, ag, p in eligible:
        outcome = 0 if hg > ag else 1 if hg == ag else 2
        vector = [float(p[k]) for k in ("home_win", "draw", "away_win")]
        if any(not math.isfinite(v) or not 0 <= v <= 1 for v in vector):
            continue
        if not math.isclose(sum(vector), 1.0, abs_tol=1e-8):
            continue
        scores["1x2_brier"].append(sum(
            (value - (1.0 if index == outcome else 0.0)) ** 2
            for index, value in enumerate(vector)
        ) / 3)
        scores["1x2_log_loss"].append(-math.log(max(1e-15, vector[outcome])))

        actual_over = hg + ag >= 3
        over_probability = float(p["over_2_5"])
        if math.isfinite(over_probability) and 0 <= over_probability <= 1:
            scores["over_2_5_brier"].append((over_probability - float(actual_over)) ** 2)
            scores["over_2_5_log_loss"].append(
                -math.log(max(1e-15, over_probability if actual_over else 1 - over_probability))
            )

        actual_btts = hg > 0 and ag > 0
        btts_probability = float(p["btts_yes"])
        if math.isfinite(btts_probability) and 0 <= btts_probability <= 1:
            scores["btts_brier"].append((btts_probability - float(actual_btts)) ** 2)
            scores["btts_log_loss"].append(
                -math.log(max(1e-15, btts_probability if actual_btts else 1 - btts_probability))
            )

    metrics = {
        key: (sum(values) / len(values) if values else None)
        for key, values in scores.items()
    }
    return {
        "eligible_forecasts": len(eligible),
        "scored_forecasts_1x2": len(scores["1x2_brier"]),
        "excluded_post_kickoff_forecasts": excluded,
        "metrics": metrics,
        "interpretation": "Lower Brier score and log loss are better; these metrics alone do not establish betting value.",
    }
