"""Daily research orchestration entry point for a scheduled host.

The scheduler plans each phase against the shared SQLite provider quota.
New fixtures remain unverified until independently checked. Only verified,
upcoming fixtures receive forecasts. No sportsbook or betting operations exist.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

from audit.sync_outcomes import sync as sync_outcomes
from database.storage import initialize
from providers.api_football import ApiFootballClient, ProviderError
from providers.build_forecast import build as build_forecast
from providers.request_budget import DailyRequestBudget
from providers.sync_fixtures import sync as sync_fixtures


def run(database_path: str, fixture_days: int = 3, max_forecasts: int = 20) -> dict:
    if not 1 <= fixture_days <= 7:
        raise ValueError("fixture_days must be between 1 and 7")
    if not 1 <= max_forecasts <= 25:
        raise ValueError("max_forecasts must be between 1 and 25")

    initialize(database_path)
    daily_limit = int(os.getenv("API_FOOTBALL_DAILY_REQUEST_LIMIT", "100"))
    budget = DailyRequestBudget(database_path, daily_limit)
    client = ApiFootballClient(database_path=database_path)
    today = datetime.now(timezone.utc).date()

    # Fixture dates cost one request each. Never plan more dates than remain.
    fixture_days_allowed = min(fixture_days, budget.usage()["requests_remaining"])
    fixture_sync = {
        "dates_checked": 0,
        "api_requests": 0,
        "unverified_fixtures_inserted": 0,
        "duplicates_skipped": 0,
    }
    if fixture_days_allowed:
        try:
            fixture_sync = sync_fixtures(
                today, fixture_days_allowed, database_path, client=client
            )
        except ProviderError as exc:
            fixture_sync["error"] = str(exc)

    # Each forecast requires exactly two statistics requests unless both
    # statistics responses are already cached. Budget conservatively for two.
    remaining = budget.usage()["requests_remaining"]
    forecast_slots = min(max_forecasts, remaining // 2)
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
             horizon.isoformat().replace("+00:00", "Z"), forecast_slots),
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
            skipped.append({"fixture_id": fixture_id, "reason": str(exc)})
            if isinstance(exc, ProviderError) and "daily request limit reached" in str(exc):
                break

    # Completed-result checks cost one request per fixture. Spend only what
    # remains after sync and forecasts, leaving the shared guard as final check.
    outcome_slots = min(40, budget.usage()["requests_remaining"])
    outcomes = {
        "checked": 0,
        "outcomes_recorded": 0,
        "still_pending": 0,
        "identity_mismatches": 0,
        "budget_exhausted": False,
    }
    if outcome_slots:
        outcomes = sync_outcomes(database_path, client, max_checks=outcome_slots)

    final_usage = budget.usage()
    return {
        "fixture_sync": fixture_sync,
        "fixture_days_requested": fixture_days,
        "fixture_days_budgeted": fixture_days_allowed,
        "verified_fixture_candidates": len(candidates),
        "forecast_budget_slots": forecast_slots,
        "forecasts_created": len(forecasts),
        "forecast_details": forecasts,
        "forecast_skips": skipped,
        "outcome_check_budget": outcome_slots,
        "outcome_sync": outcomes,
        "provider_usage": final_usage,
        "provider_request_budget_note": (
            "Fixture sync uses one request per date; forecasts are budgeted at "
            "two statistics requests each; result checks use one request each. "
            "The shared SQLite counter is the final guard."
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", default="legendary.sqlite3")
    parser.add_argument("--fixture-days", type=int, default=3)
    parser.add_argument("--max-forecasts", type=int, default=20)
    args = parser.parse_args()
    print(json.dumps(run(args.database, args.fixture_days, args.max_forecasts), indent=2))
