"""Chronology-safe competition baseline probabilities for forecast evaluation."""
from __future__ import annotations

from datetime import datetime


def probabilities_from_history(
    history: list[dict],
    competition: str,
    target_kickoff: datetime,
) -> dict[str, float]:
    """Build smoothed probabilities using only earlier, already-recorded results.

    Laplace smoothing (one pseudo-count per outcome) avoids zero-probability
    classes. The caller supplies timezone-aware UTC datetimes.
    """
    prior = []
    for row in history:
        if row["competition"] != competition:
            continue
        kickoff = row["kickoff"]
        recorded = row["recorded"]
        if kickoff.tzinfo is None or recorded.tzinfo is None:
            continue
        if kickoff < target_kickoff and recorded < target_kickoff and recorded >= kickoff:
            prior.append(row)

    home = draw = away = over = btts = 0
    for row in prior:
        hg, ag = row["home_goals"], row["away_goals"]
        if type(hg) is not int or hg < 0 or type(ag) is not int or ag < 0:
            continue
        if hg > ag:
            home += 1
        elif hg == ag:
            draw += 1
        else:
            away += 1
        over += int(hg + ag >= 3)
        btts += int(hg > 0 and ag > 0)

    n = len(prior)
    return {
        "home_win": (home + 1) / (n + 3),
        "draw": (draw + 1) / (n + 3),
        "away_win": (away + 1) / (n + 3),
        "over_2_5": (over + 1) / (n + 2),
        "btts_yes": (btts + 1) / (n + 2),
        "history_matches": n,
    }
