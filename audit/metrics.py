"""Scoring functions for forecasts recorded before kickoff."""
from __future__ import annotations

import math


def brier_score(probabilities: list[float], outcome_index: int) -> float:
    if not probabilities or not 0 <= outcome_index < len(probabilities):
        raise ValueError("invalid probability vector or outcome index")
    if any(not math.isfinite(p) or p < 0 or p > 1 for p in probabilities):
        raise ValueError("probabilities must be finite and between 0 and 1")
    if not math.isclose(sum(probabilities), 1.0, abs_tol=1e-8):
        raise ValueError("probabilities must sum to 1")
    return sum((p - (1.0 if i == outcome_index else 0.0)) ** 2
               for i, p in enumerate(probabilities)) / len(probabilities)


def log_loss(probabilities: list[float], outcome_index: int, epsilon: float = 1e-15) -> float:
    if not probabilities or not 0 <= outcome_index < len(probabilities):
        raise ValueError("invalid probability vector or outcome index")
    p = probabilities[outcome_index]
    if not math.isfinite(p) or p < 0 or p > 1:
        raise ValueError("probabilities must be finite and between 0 and 1")
    return -math.log(max(epsilon, p))


def binary_brier(probability_yes: float, actual_yes: bool) -> float:
    if not math.isfinite(probability_yes) or not 0 <= probability_yes <= 1:
        raise ValueError("probability must be between 0 and 1")
    return (probability_yes - float(actual_yes)) ** 2
