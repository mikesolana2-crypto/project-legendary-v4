"""API-Football v3 adapter with a persistent, conservative daily request cap.

Requires API_FOOTBALL_KEY in the environment. Requests are counted in the
configured SQLite database before being sent, including failed attempts.
The default cap is 100 per UTC day and can only be lowered by configuration.
Competition-level coverage varies, so callers must validate response data.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from providers.request_budget import DailyRequestBudget, RequestBudgetError

BASE_URL = "https://v3.football.api-sports.io"
MAX_DAILY_REQUESTS = 100


class ProviderError(RuntimeError):
    pass


class ApiFootballClient:
    def __init__(
        self,
        api_key: str | None = None,
        database_path: str | None = None,
        daily_request_limit: int | None = None,
    ):
        self.api_key = api_key or os.getenv("API_FOOTBALL_KEY")
        if not self.api_key:
            raise ProviderError("Set API_FOOTBALL_KEY in the environment; never commit it.")
        try:
            configured_limit = (
                daily_request_limit
                if daily_request_limit is not None
                else int(os.getenv("API_FOOTBALL_DAILY_REQUEST_LIMIT", str(MAX_DAILY_REQUESTS)))
            )
            self._budget = DailyRequestBudget(
                database_path or os.getenv("LEGENDARY_DB", "legendary.sqlite3"),
                configured_limit,
            )
        except (ValueError, TypeError) as exc:
            raise ProviderError(
                "API_FOOTBALL_DAILY_REQUEST_LIMIT must be an integer between 1 and 100."
            ) from exc
        self._last_request = 0.0

    def get(self, endpoint: str, params: dict) -> dict:
        elapsed = time.monotonic() - self._last_request
        if elapsed < 6.2:
            time.sleep(6.2 - elapsed)
        try:
            self._budget.reserve()
        except RequestBudgetError as exc:
            raise ProviderError(str(exc)) from exc

        query = urlencode(params)
        url = f"{BASE_URL}/{endpoint.lstrip('/')}?{query}"
        request = Request(url, headers={"x-apisports-key": self.api_key})
        # Enforce the per-client 10-requests/minute spacing even after failures.
        self._last_request = time.monotonic()
        try:
            with urlopen(request, timeout=25) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise ProviderError(f"API-Football HTTP {exc.code}") from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderError(f"API-Football request failed: {exc}") from exc
        errors = body.get("errors")
        if errors:
            raise ProviderError(f"API-Football returned errors: {errors}")
        return body

    def fixtures_for_date(self, date: str) -> list[dict]:
        body = self.get("fixtures", {"date": date, "timezone": "UTC"})
        source_url = f"{BASE_URL}/fixtures?date={date}&timezone=UTC"
        fixtures = []
        for item in body.get("response", []):
            fixture = item.get("fixture") or {}
            teams = item.get("teams") or {}
            league = item.get("league") or {}
            home = teams.get("home") or {}
            away = teams.get("away") or {}
            fixture_id = fixture.get("id")
            kickoff = fixture.get("date")
            home_name = home.get("name")
            away_name = away.get("name")
            competition = league.get("name")
            league_id = league.get("id")
            season = league.get("season")
            home_id = home.get("id")
            away_id = away.get("id")
            if not all((fixture_id, kickoff, home_name, away_name, competition,
                        league_id, season, home_id, away_id)):
                continue
            fixtures.append({
                "id": f"apifootball-{fixture_id}",
                "competition": competition,
                "home_team": home_name,
                "away_team": away_name,
                "kickoff_utc": kickoff,
                "source_name": "API-Football",
                "source_url": source_url,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "verification_status": "unverified",
                "provider_fixture_id": str(fixture_id),
                "provider_league_id": int(league_id),
                "season": int(season),
                "provider_home_team_id": int(home_id),
                "provider_away_team_id": int(away_id),
            })
        return fixtures

    def team_statistics(self, league_id: int, season: int, team_id: int, date: str) -> dict:
        """Return team statistics limited to the requested YYYY-MM-DD cutoff."""
        return self.get("teams/statistics", {
            "league": league_id, "season": season, "team": team_id, "date": date
        })

    def fixture_by_id(self, fixture_id: int) -> dict:
        """Fetch one fixture and its current status/score by provider ID."""
        return self.get("fixtures", {"id": fixture_id})
