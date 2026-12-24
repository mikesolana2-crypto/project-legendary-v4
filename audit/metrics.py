"""Scoring functions for forecasts recorded before kickoff."""
from __future__ import annotations

import math


def _probability(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("probabilities must be numeric values")
    result = float(value)
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError("probabilities must be finite and between 0 and 1")
    return result


def _outcome_index(index: int, length: int) -> int:
    if type(index) is not int or not 0 <= index < length:
        raise ValueError("invalid outcome index")
    return index


def brier_score(probabilities: list[float], outcome_index: int) -> float:
    if not isinstance(probabilities, (list, tuple)) or not probabilities:
        raise ValueError("invalid probability vector")
    outcome_index = _outcome_index(outcome_index, len(probabilities))
    values = [_probability(value) for value in probabilities]
    if not math.isclose(sum(values), 1.0, abs_tol=1e-8):
        raise ValueError("probabilities must sum to 1")
    return sum((p - (1.0 if i == outcome_index else 0.0)) ** 2
               for i, p in enumerate(values)) / len(values)


def log_loss(probabilities: list[float], outcome_index: int, epsilon: float = 1e-15) -> float:
    if not isinstance(probabilities, (list, tuple)) or not probabilities:
        raise ValueError("invalid probability vector")
    outcome_index = _outcome_index(outcome_index, len(probabilities))
    p = _probability(probabilities[outcome_index])
    if isinstance(epsilon, bool) or not isinstance(epsilon, (int, float)):
        raise ValueError("epsilon must be finite and between 0 and 1")
    epsilon = float(epsilon)
    if not math.isfinite(epsilon) or not 0 < epsilon < 1:
        raise ValueError("epsilon must be finite and between 0 and 1")
    return -math.log(max(epsilon, p))


def binary_brier(probability_yes: float, actual_yes: bool) -> float:
    probability = _probability(probability_yes)
    if type(actual_yes) is not bool:
        raise ValueError("actual_yes must be a boolean")
    return (probability - float(actual_yes)) ** 2
