"""Independent Poisson goal model.

This module deliberately contains no data fetching. Callers must supply
expected goals derived from documented, pre-match inputs.
"""
from __future__ import annotations

import math
from typing import Any


def poisson_pmf(goals: int, rate: float) -> float:
    """Return P(X=goals) for a Poisson variable with mean rate."""
    if not isinstance(goals, int) or goals < 0:
        raise ValueError("goals must be a non-negative integer")
    if not math.isfinite(rate) or rate < 0:
        raise ValueError("rate must be a finite non-negative number")
    if rate == 0:
        return 1.0 if goals == 0 else 0.0
    return math.exp(-rate + goals * math.log(rate) - math.lgamma(goals + 1))


def score_matrix(home_lambda: float, away_lambda: float, max_goals: int = 12) -> list[list[float]]:
    """Build a truncated independent score matrix and normalize its mass.

    Normalization makes the finite matrix sum to one. The truncation limit is
    included in the returned metadata by callers when needed.
    """
    if not math.isfinite(home_lambda) or home_lambda < 0:
        raise ValueError("home_lambda must be finite and non-negative")
    if not math.isfinite(away_lambda) or away_lambda < 0:
        raise ValueError("away_lambda must be finite and non-negative")
    if not isinstance(max_goals, int) or max_goals < 1:
        raise ValueError("max_goals must be an integer >= 1")

    home = [poisson_pmf(i, home_lambda) for i in range(max_goals + 1)]
    away = [poisson_pmf(i, away_lambda) for i in range(max_goals + 1)]
    matrix = [[h * a for a in away] for h in home]
    total = sum(map(sum, matrix))
    if total <= 0:
        raise ArithmeticError("score matrix has no probability mass")
    return [[value / total for value in row] for row in matrix]


def match_probabilities(home_lambda: float, away_lambda: float, max_goals: int = 12) -> dict[str, Any]:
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

    return {
        "home_win": home_win,
        "draw": draw,
        "away_win": away_win,
        "over_2_5": over_25,
        "under_2_5": 1.0 - over_25,
        "btts_yes": btts_yes,
        "btts_no": 1.0 - btts_yes,
        "max_goals": max_goals,
        "method": "independent_poisson_truncated_normalized",
    }


def top_scorelines(
    home_lambda: float,
    away_lambda: float,
    limit: int = 5,
    max_goals: int = 12,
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
