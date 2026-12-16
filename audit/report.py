"""Score eligible forecasts and expose calibration/segment diagnostics."""
from __future__ import annotations

import json
import math
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone


def _aware(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("database timestamps must include timezone")
    return parsed.astimezone(timezone.utc)


def _calibration_bins(pairs: list[tuple[float, bool]], count: int = 10) -> list[dict]:
    bins: dict[int, list[tuple[float, bool]]] = defaultdict(list)
    for probability, actual in pairs:
        if math.isfinite(probability) and 0 <= probability <= 1:
            index = min(int(probability * count), count - 1)
            bins[index].append((probability, actual))
    return [
        {
            "lower": index / count,
            "upper": (index + 1) / count,
            "count": len(values),
            "mean_predicted": sum(p for p, _ in values) / len(values),
            "observed_frequency": sum(float(y) for _, y in values) / len(values),
        }
        for index, values in sorted(bins.items())
    ]


def build_report(database_path: str = "legendary.sqlite3") -> dict:
    with sqlite3.connect(database_path) as db:
        rows = db.execute("""
            SELECT p.created_at_utc, f.kickoff_utc, o.home_goals, o.away_goals,
                   p.probabilities_json, f.competition, p.model_version
            FROM predictions p
            JOIN fixtures f ON f.id = p.fixture_id
            JOIN outcomes o ON o.fixture_id = f.id
            WHERE f.verification_status = 'verified'
        """).fetchall()

    eligible = []
    excluded = 0
    for created, kickoff, hg, ag, payload, competition, model_version in rows:
        if _aware(created) >= _aware(kickoff):
            excluded += 1
            continue
        eligible.append((int(hg), int(ag), json.loads(payload), competition, model_version))

    if not eligible:
        return {
            "eligible_forecasts": 0,
            "excluded_post_kickoff_forecasts": excluded,
            "message": "No eligible pre-kickoff forecasts with recorded outcomes yet.",
            "metrics": None,
            "calibration": None,
            "segments": {"competition": {}, "model_version": {}},
        }

    metric_values = {
        "1x2_brier": [], "1x2_log_loss": [],
        "over_2_5_brier": [], "over_2_5_log_loss": [],
        "btts_brier": [], "btts_log_loss": [],
    }
    calibration_pairs: dict[str, list[tuple[float, bool]]] = defaultdict(list)
    segment_values: dict[str, dict[str, list[float]]] = {
        "competition": defaultdict(lambda: defaultdict(list)),
        "model_version": defaultdict(lambda: defaultdict(list)),
    }
    scored_1x2 = 0

    for hg, ag, p, competition, model_version in eligible:
        outcome = 0 if hg > ag else 1 if hg == ag else 2
        vector = [float(p[k]) for k in ("home_win", "draw", "away_win")]
        if all(math.isfinite(v) and 0 <= v <= 1 for v in vector) and math.isclose(sum(vector), 1.0, abs_tol=1e-8):
            brier = sum(
                (value - (1.0 if index == outcome else 0.0)) ** 2
                for index, value in enumerate(vector)
            ) / 3
            loss = -math.log(max(1e-15, vector[outcome]))
            metric_values["1x2_brier"].append(brier)
            metric_values["1x2_log_loss"].append(loss)
            scored_1x2 += 1
            segment_values["competition"][competition]["1x2_brier"].append(brier)
            segment_values["model_version"][model_version]["1x2_brier"].append(brier)
            for index, key in enumerate(("home_win", "draw", "away_win")):
                calibration_pairs[f"1x2_{key}"].append((vector[index], outcome == index))

        actual_over = hg + ag >= 3
        over_probability = float(p["over_2_5"])
        if math.isfinite(over_probability) and 0 <= over_probability <= 1:
            metric_values["over_2_5_brier"].append((over_probability - float(actual_over)) ** 2)
            metric_values["over_2_5_log_loss"].append(
                -math.log(max(1e-15, over_probability if actual_over else 1 - over_probability))
            )
            calibration_pairs["over_2_5"].append((over_probability, actual_over))

        actual_btts = hg > 0 and ag > 0
        btts_probability = float(p["btts_yes"])
        if math.isfinite(btts_probability) and 0 <= btts_probability <= 1:
            metric_values["btts_brier"].append((btts_probability - float(actual_btts)) ** 2)
            metric_values["btts_log_loss"].append(
                -math.log(max(1e-15, btts_probability if actual_btts else 1 - btts_probability))
            )
            calibration_pairs["btts_yes"].append((btts_probability, actual_btts))

    metrics = {
        key: (sum(values) / len(values) if values else None)
        for key, values in metric_values.items()
    }
    segments = {}
    for dimension, groups in segment_values.items():
        segments[dimension] = {
            label: {
                "scored_forecasts_1x2": len(values["1x2_brier"]),
                "1x2_brier": sum(values["1x2_brier"]) / len(values["1x2_brier"]),
            }
            for label, values in sorted(groups.items())
            if values["1x2_brier"]
        }

    return {
        "eligible_forecasts": len(eligible),
        "scored_forecasts_1x2": scored_1x2,
        "excluded_post_kickoff_forecasts": excluded,
        "metrics": metrics,
        "calibration": {key: _calibration_bins(values) for key, values in calibration_pairs.items()},
        "segments": segments,
        "interpretation": "Lower Brier score and log loss are better. Calibration bins compare mean predicted probability with observed frequency; small samples are noisy. These metrics alone do not establish betting value.",
    }
