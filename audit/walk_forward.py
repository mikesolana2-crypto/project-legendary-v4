"""Expanding-window walk-forward backtest for staged OpenLigaDB results.

Historical features use only same-competition results whose kickoff and
last-update timestamps are strictly before each target kickoff.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from audit.baseline import probabilities_from_history
from audit.metrics import brier_score, log_loss, binary_brier
from engine.poisson import match_probabilities


# OpenLigaDB's lastUpdateDateTime is commonly returned without an offset,
# while matchDateTimeUTC is explicitly UTC. Resolve naive provider update times
# only when the match supplies a recognized Windows timezone identifier.
_PROVIDER_TIMEZONES = {
    "W. Europe Standard Time": "Europe/Berlin",
    "UTC": "UTC",
}


def _aware(value, provider_timezone: str | None = None) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("timestamp_missing")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        zone_key = provider_timezone if isinstance(provider_timezone, str) else ""
        zone_name = _PROVIDER_TIMEZONES.get(zone_key)
        if zone_name is None:
            raise ValueError("timestamp_timezone_required")
        try:
            parsed = parsed.replace(tzinfo=ZoneInfo(zone_name))
        except ZoneInfoNotFoundError as exc:
            raise ValueError("provider_timezone_unavailable") from exc
    return parsed.astimezone(timezone.utc)


def _final_score(match: dict) -> tuple[int, int] | None:
    results = match.get("matchResults")
    final = [
        result for result in results if isinstance(result, dict)
        and result.get("resultTypeID") == 2
    ] if isinstance(results, list) else []
    if len(final) != 1:
        return None
    home, away = final[0].get("pointsTeam1"), final[0].get("pointsTeam2")
    if type(home) is not int or type(away) is not int or home < 0 or away < 0:
        return None
    return home, away


def _normalize(payload: dict) -> tuple[list[dict], list[dict], list[str]]:
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ValueError("payload must contain a data list")

    ids = [
        str(row.get("matchID")) for row in data
        if isinstance(row, dict) and row.get("matchID") is not None
    ]
    duplicate_ids = sorted(key for key, count in Counter(ids).items() if count > 1)
    duplicate_set = set(duplicate_ids)
    matches = []
    invalid = []

    # When a match omits timeZoneID, reuse a unique provider-supplied zone
    # observed on another home fixture for that same team and season.
    home_timezone_candidates: dict[tuple[str, str], set[str]] = defaultdict(set)
    for candidate in data:
        if not isinstance(candidate, dict):
            continue
        candidate_team = candidate.get("team1")
        candidate_name = (
            candidate_team.get("teamName").strip()
            if isinstance(candidate_team, dict)
            and isinstance(candidate_team.get("teamName"), str)
            else ""
        )
        candidate_league = candidate.get("leagueShortcut")
        candidate_season = candidate.get("leagueSeason")
        candidate_timezone = candidate.get("timeZoneID")
        if (candidate_name and isinstance(candidate_league, str)
                and candidate_season is not None
                and isinstance(candidate_timezone, str)
                and candidate_timezone in _PROVIDER_TIMEZONES):
            home_timezone_candidates[
                (f"{candidate_league}:{candidate_season}", candidate_name)
            ].add(candidate_timezone)

    for index, row in enumerate(data):
        if not isinstance(row, dict):
            invalid.append({"index": index, "reason": "match_not_object"})
            continue
        match_id = row.get("matchID")
        if (match_id is None or isinstance(match_id, bool)
                or not isinstance(match_id, (int, str))):
            invalid.append({"index": index, "reason": "match_id_missing_or_invalid"})
            continue
        if str(match_id) in duplicate_set:
            continue
        finished_flag = row.get("matchIsFinished")
        if type(finished_flag) is not bool:
            invalid.append({"index": index, "reason": "invalid_finished_flag"})
            continue
        if not finished_flag:
            continue
        teams = row.get("team1"), row.get("team2")
        if any(not isinstance(team, dict) or not isinstance(team.get("teamName"), str)
               or not team["teamName"].strip() for team in teams):
            invalid.append({"index": index, "reason": "invalid_team"})
            continue
        competition = row.get("leagueShortcut")
        season = row.get("leagueSeason")
        if not isinstance(competition, str) or not competition or season is None:
            invalid.append({"index": index, "reason": "competition_missing"})
            continue
        try:
            kickoff = _aware(row.get("matchDateTimeUTC"))
        except (TypeError, ValueError):
            invalid.append({"index": index, "reason": "invalid_kickoff"})
            continue
        score = _final_score(row)
        if score is None:
            invalid.append({"index": index, "reason": "invalid_or_missing_final_score"})
            continue
        competition_key = f"{competition}:{season}"
        provider_timezone = row.get("timeZoneID")
        timezone_inferred = False
        if not provider_timezone:
            candidates = home_timezone_candidates.get(
                (competition_key, teams[0]["teamName"].strip()), set()
            )
            if len(candidates) == 1:
                provider_timezone = next(iter(candidates))
                timezone_inferred = True
        try:
            recorded = _aware(row.get("lastUpdateDateTime"), provider_timezone)
        except (TypeError, ValueError):
            recorded = None
        matches.append({
            "match_id": str(match_id),
            "competition": competition_key,
            "kickoff": kickoff,
            "recorded": recorded,
            "timezone_inferred": timezone_inferred,
            "home_team": teams[0]["teamName"].strip(),
            "away_team": teams[1]["teamName"].strip(),
            "home_goals": score[0],
            "away_goals": score[1],
        })
    return matches, invalid, duplicate_ids


def _rate(scored: list[dict], field: str) -> float:
    return sum(match[field] for match in scored) / len(scored)


def _model_rates(
    prior: list[dict],
    home_team: str,
    away_team: str,
    prior_goals: float,
    prior_matches: int,
    min_team_history: int,
) -> tuple[float, float, int, int] | None:
    home_history = [m for m in prior if m["home_team"] == home_team]
    away_history = [m for m in prior if m["away_team"] == away_team]
    home_n, away_n = len(home_history), len(away_history)
    if home_n < min_team_history or away_n < min_team_history:
        return None

    home_raw = (_rate(home_history, "home_goals")
                + _rate(away_history, "home_goals")) / 2
    away_raw = (_rate(away_history, "away_goals")
                + _rate(home_history, "away_goals")) / 2
    home_weight = home_n / (home_n + prior_matches) if home_n + prior_matches else 1.0
    away_weight = away_n / (away_n + prior_matches) if away_n + prior_matches else 1.0
    home_lambda = home_raw * home_weight + prior_goals * (1 - home_weight)
    away_lambda = away_raw * away_weight + prior_goals * (1 - away_weight)
    return home_lambda, away_lambda, home_n, away_n


def _calibration_bins(entries: list[tuple[float, bool]], bin_count: int = 10) -> list[dict]:
    """Summarize probability reliability in fixed-width bins; omit empty bins."""
    buckets: list[list[tuple[float, bool]]] = [[] for _ in range(bin_count)]
    for probability, outcome in entries:
        if not math.isfinite(probability) or probability < 0 or probability > 1:
            continue
        index = min(int(probability * bin_count), bin_count - 1)
        buckets[index].append((probability, outcome))
    result = []
    for index, bucket in enumerate(buckets):
        if not bucket:
            continue
        mean_probability = sum(item[0] for item in bucket) / len(bucket)
        observed_frequency = sum(item[1] for item in bucket) / len(bucket)
        result.append({
            "lower_bound": index / bin_count,
            "upper_bound": (index + 1) / bin_count,
            "count": len(bucket),
            "mean_probability": mean_probability,
            "observed_frequency": observed_frequency,
            "absolute_gap": abs(mean_probability - observed_frequency),
        })
    return result


def walk_forward_backtest(
    payload: dict,
    min_team_history: int = 1,
    prior_goals: float = 1.35,
    prior_matches: int = 8,
) -> dict:
    """Evaluate each finished match using only earlier, already-updated results."""
    if type(min_team_history) is not int or min_team_history < 1:
        raise ValueError("min_team_history must be a positive integer")
    if type(prior_matches) is not int or prior_matches < 0:
        raise ValueError("prior_matches must be a non-negative integer")
    if isinstance(prior_goals, bool) or not isinstance(prior_goals, (int, float)):
        raise ValueError("prior_goals must be a finite non-negative number")
    prior_goals = float(prior_goals)
    if not math.isfinite(prior_goals) or prior_goals < 0:
        raise ValueError("prior_goals must be a finite non-negative number")

    matches, invalid, duplicate_ids = _normalize(payload)
    raw_records = len(payload["data"])
    matches.sort(key=lambda row: (row["kickoff"], row["match_id"]))
    teams = {team for row in matches for team in (row["home_team"], row["away_team"])}
    competitions = sorted({row["competition"] for row in matches})
    dated_matches = [row["kickoff"] for row in matches]
    no_update_timestamp = sum(row["recorded"] is None for row in matches)
    inferred_timezone_matches = sum(row["timezone_inferred"] for row in matches)
    dataset_diagnostics = {
        "raw_records": raw_records,
        "valid_finished_matches": len(matches),
        "invalid_records": len(invalid),
        "duplicate_match_ids": len(duplicate_ids),
        "competition_count": len(competitions),
        "competitions": competitions,
        "distinct_team_count": len(teams),
        "kickoff_range_utc": {
            "first": min(dated_matches).isoformat().replace("+00:00", "Z") if dated_matches else None,
            "last": max(dated_matches).isoformat().replace("+00:00", "Z") if dated_matches else None,
        },
        "matches_without_update_timestamp": no_update_timestamp,
        "inferred_update_timezone_matches": inferred_timezone_matches,
        "update_timestamp_coverage": (len(matches) - no_update_timestamp) / len(matches) if matches else None,
    }
    data_quality_warnings = []
    if invalid:
        data_quality_warnings.append(
            f"{len(invalid)} malformed record(s) were excluded during normalization."
        )
    if duplicate_ids:
        data_quality_warnings.append(
            f"{len(duplicate_ids)} duplicate match ID(s) were excluded."
        )
    if no_update_timestamp:
        data_quality_warnings.append(
            f"{no_update_timestamp} result(s) lack lastUpdateDateTime or a safely "
            "interpretable timezone and cannot be used as historical outcomes or prior features."
        )
    if inferred_timezone_matches:
        data_quality_warnings.append(
            f"{inferred_timezone_matches} update timestamp(s) used a unique timeZoneID "
            "observed on another home fixture for the same team and season."
        )
    if len(competitions) > 1:
        data_quality_warnings.append(
            "The staged payload contains multiple competitions; inspect coverage before "
            "interpreting the aggregate report."
        )
    if not matches:
        data_quality_warnings.append("No valid finished matches were available to evaluate.")

    model_values = {
        "1x2_brier": [], "1x2_log_loss": [],
        "over_2_5_brier": [], "over_2_5_log_loss": [],
        "btts_brier": [], "btts_log_loss": [],
    }
    baseline_values = {key: [] for key in model_values}
    calibration_model = {
        key: [] for key in ("1x2_home_win", "1x2_draw", "1x2_away_win",
                            "over_2_5", "btts_yes")
    }
    calibration_baseline = {key: [] for key in calibration_model}
    history_counts = []
    excluded_insufficient = 0
    excluded_invalid_outcome_timestamp = 0
    for target in matches:
        # A finished target must have a result-update timestamp at or after
        # kickoff; otherwise its score provenance is not safe to evaluate.
        if target["recorded"] is None or target["recorded"] < target["kickoff"]:
            excluded_invalid_outcome_timestamp += 1
            continue
        prior = [
            row for row in matches
            if row["competition"] == target["competition"]
            and row["kickoff"] < target["kickoff"]
            and row["recorded"] is not None
            and row["kickoff"] <= row["recorded"] < target["kickoff"]
        ]
        rates = _model_rates(
            prior, target["home_team"], target["away_team"],
            prior_goals, prior_matches, min_team_history,
        )
        if rates is None:
            excluded_insufficient += 1
            continue
        home_lambda, away_lambda, home_n, away_n = rates
        model = match_probabilities(home_lambda, away_lambda)
        baseline = probabilities_from_history(prior, target["competition"], target["kickoff"])
        history_counts.append(len(prior))
        outcome = (0 if target["home_goals"] > target["away_goals"]
                   else 1 if target["home_goals"] == target["away_goals"] else 2)
        vector = [model[k] for k in ("home_win", "draw", "away_win")]
        baseline_vector = [baseline[k] for k in ("home_win", "draw", "away_win")]
        for key, model_probability, baseline_probability, actual_class in zip(
            ("1x2_home_win", "1x2_draw", "1x2_away_win"),
            vector, baseline_vector, (0, 1, 2),
        ):
            actual = outcome == actual_class
            calibration_model[key].append((model_probability, actual))
            calibration_baseline[key].append((baseline_probability, actual))
        model_values["1x2_brier"].append(brier_score(vector, outcome))
        model_values["1x2_log_loss"].append(log_loss(vector, outcome))
        baseline_values["1x2_brier"].append(brier_score(baseline_vector, outcome))
        baseline_values["1x2_log_loss"].append(log_loss(baseline_vector, outcome))

        actual_over = target["home_goals"] + target["away_goals"] >= 3
        model_over, baseline_over = model["over_2_5"], baseline["over_2_5"]
        calibration_model["over_2_5"].append((model_over, actual_over))
        calibration_baseline["over_2_5"].append((baseline_over, actual_over))
        model_values["over_2_5_brier"].append(binary_brier(model_over, actual_over))
        model_values["over_2_5_log_loss"].append(
            -math.log(max(1e-15, model_over if actual_over else 1 - model_over))
        )
        baseline_values["over_2_5_brier"].append(binary_brier(baseline_over, actual_over))
        baseline_values["over_2_5_log_loss"].append(
            -math.log(max(1e-15, baseline_over if actual_over else 1 - baseline_over))
        )

        actual_btts = target["home_goals"] > 0 and target["away_goals"] > 0
        model_btts, baseline_btts = model["btts_yes"], baseline["btts_yes"]
        calibration_model["btts_yes"].append((model_btts, actual_btts))
        calibration_baseline["btts_yes"].append((baseline_btts, actual_btts))
        model_values["btts_brier"].append(binary_brier(model_btts, actual_btts))
        model_values["btts_log_loss"].append(
            -math.log(max(1e-15, model_btts if actual_btts else 1 - model_btts))
        )
        baseline_values["btts_brier"].append(binary_brier(baseline_btts, actual_btts))
        baseline_values["btts_log_loss"].append(
            -math.log(max(1e-15, baseline_btts if actual_btts else 1 - baseline_btts))
        )

    model_metrics = {
        key: (sum(values) / len(values) if values else None)
        for key, values in model_values.items()
    }
    baseline_metrics = {
        key: (sum(values) / len(values) if values else None)
        for key, values in baseline_values.items()
    }
    delta = {
        key: (model_metrics[key] - baseline_metrics[key]
              if model_metrics[key] is not None and baseline_metrics[key] is not None else None)
        for key in model_values
    }
    count = len(history_counts)
    return {
        "evaluation_type": "expanding_window_walk_forward",
        "input_finished_matches": len(matches),
        "eligible_forecasts": count,
        "excluded_insufficient_team_history": excluded_insufficient,
        "excluded_invalid_outcome_timestamp": excluded_invalid_outcome_timestamp,
        "invalid_records": invalid,
        "duplicate_match_ids": duplicate_ids,
        "history_rows_without_update_timestamp": no_update_timestamp,
        "dataset_diagnostics": dataset_diagnostics,
        "data_quality_warnings": data_quality_warnings,
        "metric_sample_counts": {key: len(values) for key, values in model_values.items()},
        "metrics": model_metrics if count else None,
        "baseline_metrics": baseline_metrics if count else None,
        "model_minus_baseline": delta if count else None,
        "calibration_bins": {
            "model": {key: _calibration_bins(values)
                      for key, values in calibration_model.items()},
            "baseline": {key: _calibration_bins(values)
                         for key, values in calibration_baseline.items()},
            "bin_count": 10,
            "interpretation": (
                "For a calibrated probability, observed_frequency should be close "
                "to mean_probability within each bin. Sparse bins are noisy."
            ),
        } if count else None,
        "prior_history_matches": {
            "min": min(history_counts, default=0),
            "max": max(history_counts, default=0),
            "mean": (sum(history_counts) / count if count else 0.0),
        },
        "model_method": "Venue-specific team goals-for/goals-against averages, shrunk toward a 1.35 goals-per-team prior using eight prior matches.",
        "baseline_method": "Same-competition Laplace-smoothed frequencies from matches whose kickoff and lastUpdateDateTime are both strictly before the target kickoff.",
        "warning": (
            "Research-only historical replay. OpenLigaDB is community-maintained and has no immutable historical snapshots; lastUpdateDateTime is used as a conservative as-of filter. This does not establish live predictive skill."
        ),
        "sample_warning": (
            "Fewer than 30 scored matches: metrics are preliminary and highly noisy."
            if count < 30 else
            "Metrics are descriptive; use additional seasons and an untouched future period before drawing conclusions."
        ),
    }
