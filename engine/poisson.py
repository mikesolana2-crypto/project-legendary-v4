"""Independent Poisson goal model.

This module deliberately contains no data fetching. Callers must supply
expected goals derived from documented, pre-match inputs.
"""
from __future__ import annotations

import math
from typing import Any


def _validate_rate(rate: float, name: str = "rate") -> float:
    if isinstance(rate, bool) or not isinstance(rate, (int, float)):
        raise ValueError(f"{name} must be finite and between 0 and 100")
    value = float(rate)
    if not math.isfinite(value) or value < 0 or value > 100:
        raise ValueError(f"{name} must be finite and between 0 and 100")
    return value


def _adaptive_max_goals(rate: float, tail_tolerance: float = 5e-13) -> int:
    """Choose a cutoff whose Poisson upper tail has a Chernoff bound <= tolerance."""
    rate = _validate_rate(rate)
    if rate == 0:
        return 1
    cutoff = max(1, math.ceil(rate) + 1)
    while cutoff <= 256:
        # For k > lambda: P(X >= k) <= exp(-lambda) * (e*lambda/k)^k.
        log_bound = -rate + cutoff * (1.0 + math.log(rate / cutoff))
        if log_bound <= math.log(tail_tolerance):
            return cutoff - 1
        cutoff += 1
    raise ValueError("rate_too_large_for_supported_tail_tolerance")


def _effective_max_goals(home_lambda: float, away_lambda: float, max_goals: int | None) -> int:
    home_rate = _validate_rate(home_lambda, "home_lambda")
    away_rate = _validate_rate(away_lambda, "away_lambda")
    if max_goals is None:
        return max(_adaptive_max_goals(home_rate), _adaptive_max_goals(away_rate))
    if type(max_goals) is not int or not 1 <= max_goals <= 256:
        raise ValueError("max_goals must be an integer between 1 and 256")
    return max_goals


def poisson_pmf(goals: int, rate: float) -> float:
    """Return P(X=goals) for a Poisson variable with mean rate."""
    if type(goals) is not int or goals < 0:
        raise ValueError("goals must be a non-negative integer")
    rate = _validate_rate(rate)
    if rate == 0:
        return 1.0 if goals == 0 else 0.0
    return math.exp(-rate + goals * math.log(rate) - math.lgamma(goals + 1))


def score_matrix(home_lambda: float, away_lambda: float, max_goals: int | None = None) -> list[list[float]]:
    """Build a truncated independent score matrix and normalize its mass.

    Normalization makes the finite matrix sum to one. The truncation limit is
    included in the returned metadata by callers when needed.
    """
    effective_max = _effective_max_goals(home_lambda, away_lambda, max_goals)
    home = [poisson_pmf(i, float(home_lambda)) for i in range(effective_max + 1)]
    away = [poisson_pmf(i, float(away_lambda)) for i in range(effective_max + 1)]
    matrix = [[h * a for a in away] for h in home]
    total = sum(map(sum, matrix))
    if total <= 0:
        raise ArithmeticError("score matrix has no probability mass")
    return [[value / total for value in row] for row in matrix]


def match_probabilities(home_lambda: float, away_lambda: float, max_goals: int | None = None) -> dict[str, Any]:
    """Calculate 1X2, over/under 2.5, and BTTS from the score matrix."""
    matrix = score_matrix(home_lambda, away_lambda, max_goals)
    home_win = draw = away_win = over_25 = btts_yes = 0.0

    for home_goals, row in enumerate(matrix):
        for away_goals, probability in enumerate(row):
            if home_goals > away_goals:
                home_win += probability
            elif home_goals == away_goals:
                draw += probability
            else:
                away_win += probability
            if home_goals + away_goals >= 3:
                over_25 += probability
            if home_goals > 0 and away_goals > 0:
                btts_yes += probability

    effective_max = len(matrix) - 1
    return {
        "home_win": home_win,
        "draw": draw,
        "away_win": away_win,
        "over_2_5": over_25,
        "under_2_5": 1.0 - over_25,
        "btts_yes": btts_yes,
        "btts_no": 1.0 - btts_yes,
        "max_goals": effective_max,
        "tail_tolerance": 1e-12 if max_goals is None else None,
        "per_team_tail_tolerance": 5e-13 if max_goals is None else None,
        "method": "independent_poisson_adaptive_tail" if max_goals is None else "independent_poisson_explicit_truncation",
    }


def top_scorelines(
    home_lambda: float,
    away_lambda: float,
    limit: int = 5,
    max_goals: int | None = None,
) -> list[dict[str, float | int]]:
    """Return the most likely exact scores from the same normalized matrix."""
    if type(limit) is not int or not 1 <= limit <= 25:
        raise ValueError("limit must be an integer between 1 and 25")
    matrix = score_matrix(home_lambda, away_lambda, max_goals)
    scores = [
        (home_goals, away_goals, probability)
        for home_goals, row in enumerate(matrix)
        for away_goals, probability in enumerate(row)
    ]
    scores.sort(key=lambda item: (-item[2], item[0], item[1]))
    return [
        {
            "home_goals": home_goals,
            "away_goals": away_goals,
            "probability": round(probability, 8),
        }
        for home_goals, away_goals, probability in scores[:limit]
    ]
