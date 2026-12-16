"""API-Football v3 adapter.

Requires API_FOOTBALL_KEY in the environment. The free tier is limited to
100 requests/day and 10 requests/minute; callers must cache and throttle.
Competition-level coverage varies, so the provider's coverage flags must be
checked before using statistics as model inputs.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_URL = "https://v3.football.api-sports.io"


class ProviderError(RuntimeError):
    pass


class ApiFootballClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("API_FOOTBALL_KEY")
        if not self.api_key:
            raise ProviderError("Set API_FOOTBALL_KEY in the environment; never commit it.")
        self._last_request = 0.0

    def get(self, endpoint: str, params: dict) -> dict:
        # Stay below the free-plan per-minute limit.
        elapsed = time.monotonic() - self._last_request
        if elapsed < 6.2:
            time.sleep(6.2 - elapsed)
        query = urlencode(params)
        url = f"{BASE_URL}/{endpoint.lstrip('/')}?{query}"
        request = Request(url, headers={"x-apisports-key": self.api_key})
        try:
            with urlopen(request, timeout=25) as response:
                body = json.loads(response.read().decode("utf-8"))
                self._last_request = time.monotonic()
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
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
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
            if not all((fixture_id, kickoff, home_name, away_name, competition)):
                continue
            fixtures.append({
                "id": f"apifootball-{fixture_id}",
                "competition": competition,
                "home_team": home_name,
                "away_team": away_name,
                "kickoff_utc": kickoff,
                "source_name": "API-Football",
                "source_url": source_url,
                "retrieved_at_utc": now,
                "verification_status": "unverified",
                "provider_fixture_id": str(fixture_id),
                "provider_league_id": league.get("id"),
                "season": league.get("season"),
                "status": (fixture.get("status") or {}).get("short"),
            })
        return fixtures
