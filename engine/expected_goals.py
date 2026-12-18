"""Transparent goal-based expected-goals baseline from team statistics.

This is NOT an xG model. It estimates scoring rates from season home/away
goals-for and goals-against averages, with shrinkage toward a documented
prior to reduce small-sample extremes.
"""
from __future__ import annotations

import math


def _number(value, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"missing_or_invalid_{field}")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"missing_or_invalid_{field}") from exc
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"missing_or_invalid_{field}")
    return result


def _played(stats: dict, venue: str) -> int:
    value = ((stats.get("fixtures") or {}).get("played") or {}).get(venue)
    if type(value) is not int or value < 0:
        raise ValueError(f"missing_or_invalid_played_{venue}")
    return value


def _average(stats: dict, side: str, venue: str) -> float:
    value = (((stats.get("goals") or {}).get(side) or {}).get("average") or {}).get(venue)
    return _number(value, f"goals_{side}_average_{venue}")


def estimate_expected_goals(
    home_stats: dict,
    away_stats: dict,
    prior_goals: float = 1.35,
    prior_matches: int = 8,
) -> dict:
    """Estimate each side's goals using venue-specific attack/defence rates.

    Raw rate = mean(team scoring average, opponent conceding average).
    Shrinkage weight = played_matches / (played_matches + prior_matches).
    The returned diagnostics make every adjustment inspectable.
    """
    prior = _number(prior_goals, "prior_goals")
    if type(prior_matches) is not int or prior_matches < 0:
        raise ValueError("prior_matches_must_be_non_negative_integer")

    home_played = _played(home_stats, "home")
    away_played = _played(away_stats, "away")
    if home_played < 1 or away_played < 1:
        raise ValueError("insufficient_home_away_sample")

    home_attack = _average(home_stats, "for", "home")
    away_defence = _average(away_stats, "against", "away")
    away_attack = _average(away_stats, "for", "away")
    home_defence = _average(home_stats, "against", "home")

    home_raw = (home_attack + away_defence) / 2
    away_raw = (away_attack + home_defence) / 2
    home_weight = home_played / (home_played + prior_matches) if home_played + prior_matches else 1.0
    away_weight = away_played / (away_played + prior_matches) if away_played + prior_matches else 1.0
    home_lambda = home_raw * home_weight + prior * (1 - home_weight)
    away_lambda = away_raw * away_weight + prior * (1 - away_weight)

    return {
        "home_lambda": round(home_lambda, 6),
        "away_lambda": round(away_lambda, 6),
        "method": "venue_goal_average_mean_with_linear_shrinkage",
        "prior_goals_per_team": prior,
        "prior_matches": prior_matches,
        "inputs": {
            "home_scored_home": home_attack,
            "away_conceded_away": away_defence,
            "away_scored_away": away_attack,
            "home_conceded_home": home_defence,
            "home_played": home_played,
            "away_played": away_played,
            "home_raw": home_raw,
            "away_raw": away_raw,
            "home_weight": home_weight,
            "away_weight": away_weight,
        },
    }
