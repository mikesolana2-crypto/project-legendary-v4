"""Score eligible forecasts and expose calibration/segment diagnostics."""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from audit.baseline import probabilities_from_history


def _aware(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("database timestamps must include timezone")
    return parsed.astimezone(timezone.utc)


def _probability(value) -> float:
    """Accept only actual JSON numbers; bools and numeric strings are invalid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("probability must be a numeric JSON value")
    result = float(value)
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError("probability must be finite and between zero and one")
    return result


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


def _weighted_calibration_gap(bins: list[dict]) -> float | None:
    weighted_gap = 0.0
    sample_count = 0
    for item in bins:
        count = item.get("count", 0)
        predicted = item.get("mean_predicted")
        observed = item.get("observed_frequency")
        if (type(count) is not int or count < 0
                or not isinstance(predicted, (int, float))
                or isinstance(predicted, bool)
                or not isinstance(observed, (int, float))
                or isinstance(observed, bool)
                or not math.isfinite(predicted) or not math.isfinite(observed)):
            continue
        weighted_gap += abs(float(predicted) - float(observed)) * count
        sample_count += count
    return weighted_gap / sample_count if sample_count else None


def build_report(database_path: str = "legendary.sqlite3") -> dict:
    database_uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(database_uri, uri=True) as db:
        rows = db.execute("""
            SELECT p.fixture_id, p.snapshot_id, p.created_at_utc,
                   f.kickoff_utc, f.competition, p.model_version,
                   ds.fixture_id, ds.captured_at_utc, ds.payload_json,
                   ds.content_sha256, p.status, o.recorded_at_utc,
                   o.home_goals, o.away_goals, p.probabilities_json,
                   ROW_NUMBER() OVER (
                       PARTITION BY p.fixture_id
                       ORDER BY p.created_at_utc DESC, p.id DESC
                   ) AS forecast_rank
            FROM predictions p
            JOIN fixtures f ON f.id = p.fixture_id
            JOIN data_snapshots ds ON ds.id = p.snapshot_id
            JOIN outcomes o ON o.fixture_id = f.id
            WHERE f.verification_status = 'verified'
        """).fetchall()
        history_rows = db.execute("""
            SELECT f.competition, f.kickoff_utc, o.recorded_at_utc,
                   o.home_goals, o.away_goals
            FROM outcomes o
            JOIN fixtures f ON f.id = o.fixture_id
            WHERE f.verification_status = 'verified'
        """).fetchall()

    history = []
    for competition_name, history_kickoff, history_recorded, history_hg, history_ag in history_rows:
        try:
            history.append({
                "competition": competition_name,
                "kickoff": _aware(history_kickoff),
                "recorded": _aware(history_recorded),
                "home_goals": history_hg,
                "away_goals": history_ag,
            })
        except (TypeError, ValueError, AttributeError):
            continue

    eligible = []
    excluded_post_kickoff = 0
    excluded_invalid_snapshot = 0
    excluded_pre_kickoff_outcome = 0
    excluded_invalid_score = 0
    excluded_invalid_timestamp = 0
    excluded_superseded_forecasts = 0
    excluded_earlier_forecasts = 0
    for (fixture_id, snapshot_id, created, kickoff, competition, model_version,
         snapshot_fixture_id, captured, snapshot_payload, snapshot_hash,
         prediction_status, outcome_recorded, hg, ag, probabilities_payload,
         forecast_rank) in rows:
        if prediction_status != "active":
            excluded_superseded_forecasts += 1
            continue
        if forecast_rank > 1:
            excluded_earlier_forecasts += 1
            continue
        try:
            created_at = _aware(created)
            kickoff_at = _aware(kickoff)
            captured_at = _aware(captured)
            outcome_at = _aware(outcome_recorded)
        except (TypeError, ValueError, AttributeError):
            excluded_invalid_timestamp += 1
            continue
        if created_at >= kickoff_at:
            excluded_post_kickoff += 1
            continue
        if outcome_at < kickoff_at:
            excluded_pre_kickoff_outcome += 1
            continue
        if type(hg) is not int or hg < 0 or type(ag) is not int or ag < 0:
            excluded_invalid_score += 1
            continue
        digest = hashlib.sha256(snapshot_payload.encode("utf-8")).hexdigest()
        if (snapshot_fixture_id != fixture_id or captured_at >= kickoff_at
                or captured_at > created_at or digest != snapshot_hash):
            excluded_invalid_snapshot += 1
            continue
        try:
            probabilities = json.loads(probabilities_payload)
        except (TypeError, ValueError):
            excluded_invalid_snapshot += 1
            continue
        eligible.append((hg, ag, probabilities, competition, model_version, kickoff_at))

    excluded_total = (excluded_post_kickoff + excluded_invalid_snapshot
                      + excluded_pre_kickoff_outcome + excluded_invalid_score
                      + excluded_invalid_timestamp + excluded_superseded_forecasts
                      + excluded_earlier_forecasts)
    if not eligible:
        return {
            "eligible_forecasts": 0,
            "excluded_post_kickoff_forecasts": excluded_post_kickoff,
            "excluded_invalid_snapshots": excluded_invalid_snapshot,
            "excluded_pre_kickoff_outcomes": excluded_pre_kickoff_outcome,
            "excluded_invalid_scores": excluded_invalid_score,
            "excluded_invalid_timestamps": excluded_invalid_timestamp,
            "excluded_superseded_forecasts": excluded_superseded_forecasts,
            "excluded_earlier_forecasts": excluded_earlier_forecasts,
            "excluded_total": excluded_total,
            "metric_sample_counts": {key: 0 for key in ("1x2_brier", "1x2_log_loss", "over_2_5_brier", "over_2_5_log_loss", "btts_brier", "btts_log_loss")},
            "message": "No eligible pre-kickoff forecasts with valid snapshots and recorded outcomes yet.",
            "metrics": None,
            "baseline_metrics": None,
            "model_minus_baseline": None,
            "baseline_history_matches": {"min": 0, "max": 0, "mean": 0.0},
            "calibration": None,
            "baseline_calibration": {},
            "calibration_comparison": {},
            "segments": {"competition": {}, "model_version": {}},
        }

    metric_values = {
        "1x2_brier": [], "1x2_log_loss": [],
        "over_2_5_brier": [], "over_2_5_log_loss": [],
        "btts_brier": [], "btts_log_loss": [],
    }
    baseline_values = {key: [] for key in metric_values}
    baseline_history_counts = []
    calibration_pairs: dict[str, list[tuple[float, bool]]] = defaultdict(list)
    baseline_calibration_pairs: dict[str, list[tuple[float, bool]]] = defaultdict(list)
    segment_values: dict[str, dict[str, list[float]]] = {
        "competition": defaultdict(lambda: defaultdict(list)),
        "model_version": defaultdict(lambda: defaultdict(list)),
    }
    scored_1x2 = 0
    invalid_probability_values = 0

    for hg, ag, p, competition, model_version, kickoff_at in eligible:
        outcome = 0 if hg > ag else 1 if hg == ag else 2
        baseline = probabilities_from_history(history, competition, kickoff_at)
        baseline_history_counts.append(baseline["history_matches"])
        baseline_vector = [baseline[k] for k in ("home_win", "draw", "away_win")]
        try:
            vector = [_probability(p[k]) for k in ("home_win", "draw", "away_win")]
        except (KeyError, TypeError, ValueError):
            vector = []
        if (len(vector) == 3 and math.isclose(sum(vector), 1.0, abs_tol=1e-8)):
            brier = sum(
                (value - (1.0 if index == outcome else 0.0)) ** 2
                for index, value in enumerate(vector)
            ) / 3
            loss = -math.log(max(1e-15, vector[outcome]))
            metric_values["1x2_brier"].append(brier)
            metric_values["1x2_log_loss"].append(loss)
            baseline_values["1x2_brier"].append(sum(
                (value - (1.0 if index == outcome else 0.0)) ** 2
                for index, value in enumerate(baseline_vector)
            ) / 3)
            baseline_values["1x2_log_loss"].append(-math.log(baseline_vector[outcome]))
            scored_1x2 += 1
            segment_values["competition"][competition]["1x2_brier"].append(brier)
            segment_values["model_version"][model_version]["1x2_brier"].append(brier)
            for index, key in enumerate(("home_win", "draw", "away_win")):
                calibration_pairs[f"1x2_{key}"].append((vector[index], outcome == index))
                baseline_calibration_pairs[f"1x2_{key}"].append(
                    (baseline_vector[index], outcome == index)
                )
        else:
            invalid_probability_values += 1

        actual_over = hg + ag >= 3
        try:
            over_probability = _probability(p["over_2_5"])
        except (KeyError, TypeError, ValueError):
            over_probability = math.nan
        if math.isfinite(over_probability):
            metric_values["over_2_5_brier"].append((over_probability - float(actual_over)) ** 2)
            metric_values["over_2_5_log_loss"].append(
                -math.log(max(1e-15, over_probability if actual_over else 1 - over_probability))
            )
            baseline_over = baseline["over_2_5"]
            baseline_values["over_2_5_brier"].append((baseline_over - float(actual_over)) ** 2)
            baseline_values["over_2_5_log_loss"].append(
                -math.log(baseline_over if actual_over else 1 - baseline_over)
            )
            calibration_pairs["over_2_5"].append((over_probability, actual_over))
            baseline_calibration_pairs["over_2_5"].append((baseline_over, actual_over))
        else:
            invalid_probability_values += 1

        actual_btts = hg > 0 and ag > 0
        try:
            btts_probability = _probability(p["btts_yes"])
        except (KeyError, TypeError, ValueError):
            btts_probability = math.nan
        if math.isfinite(btts_probability):
            metric_values["btts_brier"].append((btts_probability - float(actual_btts)) ** 2)
            metric_values["btts_log_loss"].append(
                -math.log(max(1e-15, btts_probability if actual_btts else 1 - btts_probability))
            )
            baseline_btts = baseline["btts_yes"]
            baseline_values["btts_brier"].append((baseline_btts - float(actual_btts)) ** 2)
            baseline_values["btts_log_loss"].append(
                -math.log(baseline_btts if actual_btts else 1 - baseline_btts)
            )
            calibration_pairs["btts_yes"].append((btts_probability, actual_btts))
            baseline_calibration_pairs["btts_yes"].append((baseline_btts, actual_btts))
        else:
            invalid_probability_values += 1

    metrics = {
        key: (sum(values) / len(values) if values else None)
        for key, values in metric_values.items()
    }
    baseline_metrics = {
        key: (sum(values) / len(values) if values else None)
        for key, values in baseline_values.items()
    }
    model_minus_baseline = {
        key: (metrics[key] - baseline_metrics[key]
              if metrics[key] is not None and baseline_metrics[key] is not None else None)
        for key in metric_values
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

    model_calibration = {
        key: _calibration_bins(values) for key, values in calibration_pairs.items()
    }
    baseline_calibration = {
        key: _calibration_bins(values) for key, values in baseline_calibration_pairs.items()
    }
    calibration_comparison = {}
    for market in sorted(set(model_calibration) | set(baseline_calibration)):
        model_gap = _weighted_calibration_gap(model_calibration.get(market, []))
        baseline_gap = _weighted_calibration_gap(baseline_calibration.get(market, []))
        calibration_comparison[market] = {
            "model_gap": model_gap,
            "baseline_gap": baseline_gap,
            "model_minus_baseline_gap": (
                model_gap - baseline_gap
                if model_gap is not None and baseline_gap is not None else None
            ),
            "model_better_calibrated": (
                model_gap < baseline_gap
                if model_gap is not None and baseline_gap is not None else None
            ),
        }

    return {
        "eligible_forecasts": len(eligible),
        "scored_forecasts_1x2": scored_1x2,
        "invalid_probability_values": invalid_probability_values,
        "excluded_post_kickoff_forecasts": excluded_post_kickoff,
        "excluded_invalid_snapshots": excluded_invalid_snapshot,
        "excluded_pre_kickoff_outcomes": excluded_pre_kickoff_outcome,
        "excluded_invalid_scores": excluded_invalid_score,
        "excluded_invalid_timestamps": excluded_invalid_timestamp,
        "excluded_superseded_forecasts": excluded_superseded_forecasts,
        "excluded_earlier_forecasts": excluded_earlier_forecasts,
        "excluded_total": excluded_total,
        "metric_sample_counts": {key: len(values) for key, values in metric_values.items()},
        "metrics": metrics,
        "baseline_metrics": baseline_metrics,
        "model_minus_baseline": model_minus_baseline,
        "baseline_history_matches": {
            "min": min(baseline_history_counts, default=0),
            "max": max(baseline_history_counts, default=0),
            "mean": (sum(baseline_history_counts) / len(baseline_history_counts)
                     if baseline_history_counts else 0.0),
        },
        "baseline_method": "Competition-only Laplace-smoothed historical frequencies, using only verified matches whose kickoff and result-recorded timestamps are both earlier than the forecast kickoff. No prior history uses neutral priors.",
        "calibration": model_calibration,
        "baseline_calibration": baseline_calibration,
        "calibration_comparison": calibration_comparison,
        "segments": segments,
        "interpretation": "Lower Brier score and log loss are better. Calibration bins compare mean predicted probability with observed frequency. Samples below 30 forecasts are especially noisy and should be treated as preliminary; even larger samples do not establish betting value.",
        "sample_warning": ("Fewer than 30 scored forecasts: treat all metrics as preliminary, not evidence of predictive skill." if scored_1x2 < 30 else "Metrics are descriptive; assess them on a larger, chronologically separated sample before drawing conclusions."),
    }
