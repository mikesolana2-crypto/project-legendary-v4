"""Descriptive recent form from completed, dated match records."""
from datetime import datetime, timezone


def recent_form(matches, team_id, cutoff, limit=5):
    """Aggregate only completed matches before the exclusive UTC cutoff."""
    if cutoff.tzinfo is None or not 1 <= limit <= 20:
        raise ValueError("invalid_cutoff_or_limit")
    eligible = []
    seen = set()
    for match in matches:
        try:
            fixture = match["fixture"]
            if fixture["status"]["short"] not in ("FT", "AET", "PEN"):
                continue
            stamp = datetime.fromisoformat(fixture["date"].replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp >= cutoff:
                continue
            home = match["teams"]["home"]["id"]
            away = match["teams"]["away"]["id"]
            if team_id not in (home, away):
                continue
            h, a = match["goals"]["home"], match["goals"]["away"]
            if type(h) is not int or type(a) is not int or min(h, a) < 0:
                continue
            fid = fixture["id"]
            if fid in seen:
                continue
            seen.add(fid)
            eligible.append((stamp.astimezone(timezone.utc), str(fid),
                             h if team_id == home else a,
                             a if team_id == home else h))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    selected = sorted(eligible, reverse=True)[:limit]
    return {"matches": len(selected), "wins": sum(g > c for _, _, g, c in selected),
            "draws": sum(g == c for _, _, g, c in selected),
            "losses": sum(g < c for _, _, g, c in selected),
            "goals_for": sum(g for _, _, g, _ in selected),
            "goals_against": sum(c for _, _, _, c in selected),
            "fixture_ids": [fid for _, fid, _, _ in selected]}
