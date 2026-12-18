"""Daily research orchestration entry point for a scheduled host.

Run once per UTC day:
  python -m jobs.daily_research --database /data/legendary.sqlite3

New fixtures remain unverified until independently checked. Only verified,
upcoming fixtures receive forecasts. No sportsbook or betting operations exist.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from audit.sync_outcomes import sync as sync_outcomes
from database.storage import initialize
from providers.api_football import ApiFootballClient
from providers.build_forecast import build as build_forecast
from providers.sync_fixtures import sync as sync_fixtures


def run(database_path: str, fixture_days: int = 3, max_forecasts: int = 20) -> dict:
    if not 1 <= fixture_days <= 7:
        raise ValueError("fixture_days must be between 1 and 7")
    if not 1 <= max_forecasts <= 25:
        raise ValueError("max_forecasts must be between 1 and 25 to protect the 100-request daily quota")
    initialize(database_path)
    client = ApiFootballClient(database_path=database_path)
    today = datetime.now(timezone.utc).date()
    fixture_sync = sync_fixtures(today, fixture_days, database_path, client=client)

    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=7)
    with sqlite3.connect(database_path) as db:
        candidates = db.execute(
            """SELECT f.id FROM fixtures f
               JOIN provider_fixture_metadata m ON m.fixture_id=f.id
               LEFT JOIN predictions p ON p.fixture_id=f.id
               WHERE f.verification_status='verified'
                 AND f.kickoff_utc > ?
                 AND f.kickoff_utc <= ?
                 AND p.id IS NULL
               ORDER BY f.kickoff_utc LIMIT ?""",
            (now.isoformat().replace("+00:00", "Z"),
             horizon.isoformat().replace("+00:00", "Z"), max_forecasts),
        ).fetchall()

    forecasts = []
    skipped = []
    for (fixture_id,) in candidates:
        try:
            forecasts.append({
                "fixture_id": fixture_id,
                "result": build_forecast(database_path, fixture_id, client),
            })
        except Exception as exc:
            # Keep the batch running, but expose each skipped fixture and reason.
            skipped.append({"fixture_id": fixture_id, "reason": str(exc)})

    outcomes = sync_outcomes(database_path, client)
    return {
        "fixture_sync": fixture_sync,
        "verified_fixture_candidates": len(candidates),
        "forecasts_created": len(forecasts),
        "forecast_details": forecasts,
        "forecast_skips": skipped,
        "outcome_sync": outcomes,
        "provider_request_budget_note": "Each forecast uses 2 team-statistics calls; fixture sync uses one call per date.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", default="legendary.sqlite3")
    parser.add_argument("--fixture-days", type=int, default=3)
    parser.add_argument("--max-forecasts", type=int, default=20)
    args = parser.parse_args()
    print(json.dumps(run(args.database, args.fixture_days, args.max_forecasts), indent=2))
