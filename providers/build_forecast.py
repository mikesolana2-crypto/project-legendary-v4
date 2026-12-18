"""Fetch pre-match team stats and create a documented research forecast.

Usage:
  python -m providers.build_forecast apifootball-123 --database legendary.sqlite3

This uses season venue-specific goals for/against, not provider xG. Fixtures
must first be independently verified. Two provider calls are made per fixture.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone, timedelta

from database.storage import initialize
from engine.expected_goals import estimate_expected_goals
from engine.forecast import create_forecast
from providers.api_football import ApiFootballClient
from providers.local_form import local_form_report
from providers.team_cache import cached_team_statistics


def _statistics_cutoff_date(request_started: datetime, kickoff: datetime) -> str:
    """Use only completed UTC calendar days for team-statistics inputs.

    The provider's date filter is date-granular, so today's aggregate may
    contain matches played later than this forecast's capture time. The
    cutoff is therefore no later than yesterday, and always before kickoff.
    """
    if request_started.tzinfo is None or kickoff.tzinfo is None:
        raise ValueError("request_and_kickoff_times_must_be_timezone_aware")
    latest_completed_day = request_started.astimezone(timezone.utc).date() - timedelta(days=1)
    last_pre_kickoff_day = kickoff.astimezone(timezone.utc).date() - timedelta(days=1)
    return min(latest_completed_day, last_pre_kickoff_day).isoformat()


def build(database_path: str, fixture_id: str, client: ApiFootballClient | None = None) -> dict:
    initialize(database_path)
    client = client or ApiFootballClient(database_path=database_path)
    with sqlite3.connect(database_path) as db:
        row = db.execute(
            """SELECT f.kickoff_utc, f.verification_status, m.league_id, m.season,
                      m.home_team_id, m.away_team_id
               FROM fixtures f JOIN provider_fixture_metadata m ON m.fixture_id=f.id
               WHERE f.id=?""",
            (fixture_id,),
        ).fetchone()
    if row is None:
        raise ValueError("fixture_or_provider_metadata_missing")
    kickoff = datetime.fromisoformat(row[0].replace("Z", "+00:00"))
    if row[1] != "verified":
        raise ValueError("fixture_not_verified")
    request_started = datetime.now(timezone.utc)
    if request_started >= kickoff:
        raise ValueError("fixture_already_started_or_kickoff_passed")

    league_id, season, home_id, away_id = row[2], row[3], row[4], row[5]
    # The provider cutoff is date-granular. Always exclude the current UTC
    # day, even for tomorrow's fixtures, because later matches today could
    # otherwise leak into an earlier forecast.
    cutoff_text = _statistics_cutoff_date(request_started, kickoff)
    home_response, home_captured, home_cached = cached_team_statistics(
        database_path, client, league_id, season, home_id, cutoff_text)
    away_response, away_captured, away_cached = cached_team_statistics(
        database_path, client, league_id, season, away_id, cutoff_text)
    home_stats = home_response.get("response")
    away_stats = away_response.get("response")
    if not isinstance(home_stats, dict) or not isinstance(away_stats, dict):
        raise ValueError("team_statistics_unavailable_for_competition")
    captured = datetime.now(timezone.utc)
    if captured >= kickoff:
        raise ValueError("statistics_collection_finished_after_kickoff")
    estimates = estimate_expected_goals(home_stats, away_stats)

    # Local form is derived only from outcomes already stored in this
    # database. It is included as transparent context, not used to alter
    # lambdas or probabilities until separately validated out of sample.
    form_report = local_form_report(database_path, fixture_id, captured, limit=5)

    statistics_endpoint = "https://v3.football.api-sports.io/teams/statistics"
    source_requests = [
        {
            "team_id": home_id,
            "url": (
                f"{statistics_endpoint}?league={league_id}&season={season}"
                f"&team={home_id}&date={cutoff_text}"
            ),
        },
        {
            "team_id": away_id,
            "url": (
                f"{statistics_endpoint}?league={league_id}&season={season}"
                f"&team={away_id}&date={cutoff_text}"
            ),
        },
    ]
    snapshot = {
        "provider": "API-Football",
        "provider_endpoint": "teams/statistics",
        "fixture_id": fixture_id,
        "league_id": league_id,
        "season": season,
        "home_team_id": home_id,
        "away_team_id": away_id,
        "captured_at_utc": captured.isoformat().replace("+00:00", "Z"),
        "statistics_cutoff_date": cutoff_text,
        "team_statistics_cache": {
            "home": {"captured_at_utc": home_captured, "reused": home_cached},
            "away": {"captured_at_utc": away_captured, "reused": away_cached},
        },
        "source_requests": source_requests,
        "estimator": estimates,
        "recent_form": form_report,
        "recent_form_usage": "descriptive_only_not_used_in_probabilities",
        "home_team_statistics": home_stats,
        "away_team_statistics": away_stats,
    }
    # The canonical database source_url remains a direct provider request;
    # the immutable snapshot lists both team-specific requests above.
    source_url = source_requests[0]["url"]
    result = create_forecast(
        database_path=database_path,
        fixture_id=fixture_id,
        snapshot_payload=snapshot,
        source_name="API-Football team statistics (both teams) plus local recorded form",
        source_url=source_url,
        captured_at_utc=captured.isoformat().replace("+00:00", "Z"),
        home_lambda=estimates["home_lambda"],
        away_lambda=estimates["away_lambda"],
        model_version="goal-average-shrinkage-poisson-0.2.0",
    )
    return {"estimates": estimates, "recent_form": form_report, "forecast": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture_id")
    parser.add_argument("--database", default="legendary.sqlite3")
    args = parser.parse_args()
    print(json.dumps(build(args.database, args.fixture_id), indent=2))
