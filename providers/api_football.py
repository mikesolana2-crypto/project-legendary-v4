"""API-Football v3 adapter with a persistent, conservative daily request cap.

Requires API_FOOTBALL_KEY in the environment. Requests are counted in the
configured SQLite database before being sent, including failed attempts.
The default cap is 100 per UTC day and can only be lowered by configuration.
Competition-level coverage varies, so callers must validate response data.
"""
from __future__ import annotations

import json
import os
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
        clock=None,
        sleeper=None,
    ):
        configured_key = api_key if api_key is not None else os.getenv("API_FOOTBALL_KEY")
        if not isinstance(configured_key, str) or not configured_key.strip():
            raise ProviderError("Set a non-empty API_FOOTBALL_KEY in the environment; never commit it.")
        self.api_key = configured_key.strip()
        try:
            configured_limit = (
                daily_request_limit
                if daily_request_limit is not None
                else int(os.getenv("API_FOOTBALL_DAILY_REQUEST_LIMIT", str(MAX_DAILY_REQUESTS)))
            )
            self._budget = DailyRequestBudget(
                database_path or os.getenv("LEGENDARY_DB", "legendary.sqlite3"),
                configured_limit,
                clock=clock,
                sleeper=sleeper,
            )
        except (ValueError, TypeError) as exc:
            raise ProviderError(
                "API_FOOTBALL_DAILY_REQUEST_LIMIT must be an integer between 1 and 100."
            ) from exc

    def get(self, endpoint: str, params: dict) -> dict:
        if not isinstance(endpoint, str):
            raise ProviderError("Unsupported API-Football endpoint.")
        normalized_endpoint = endpoint.strip("/")
        if normalized_endpoint not in {"fixtures", "teams/statistics"}:
            raise ProviderError("Unsupported API-Football endpoint.")
        if not isinstance(params, dict):
            raise ProviderError("Provider query parameters must be an object.")
        try:
            self._budget.reserve()
        except RequestBudgetError as exc:
            raise ProviderError(str(exc)) from exc

        query = urlencode(params)
        url = f"{BASE_URL}/{normalized_endpoint}?{query}"
        request = Request(url, headers={"x-apisports-key": self.api_key})
        try:
            with urlopen(request, timeout=25) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise ProviderError(f"API-Football HTTP {exc.code}") from exc
        except (URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            # Avoid exposing proxy, network or parser details through API errors.
            raise ProviderError("API-Football request failed.") from exc
        if not isinstance(body, dict):
            raise ProviderError("API-Football returned an invalid response shape.")
        errors = body.get("errors")
        if errors:
            # Do not echo arbitrary provider payloads into logs or API errors.
            raise ProviderError("API-Football returned provider errors.")
        if "response" not in body or not isinstance(body["response"], list):
            raise ProviderError("API-Football response is missing a valid results list.")
        return body

    @staticmethod
    def _positive_int(value) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if 0 < value <= 9223372036854775807 else None
        if isinstance(value, str) and value.isdigit():
            parsed = int(value)
            return parsed if 0 < parsed <= 9223372036854775807 else None
        return None

    @staticmethod
    def _require_positive_id(value, field_name: str) -> int:
        if type(value) is not int or not 0 < value <= 9223372036854775807:
            raise ProviderError(f"{field_name} must be a positive integer.")
        return value

    @staticmethod
    def _require_iso_date(value: str) -> str:
        if not isinstance(value, str):
            raise ProviderError("Date must use YYYY-MM-DD.")
        try:
            parsed = datetime.strptime(value, "%Y-%m-%d")
        except ValueError as exc:
            raise ProviderError("Date must use YYYY-MM-DD.") from exc
        if parsed.date().isoformat() != value:
            raise ProviderError("Date must use YYYY-MM-DD.")
        return value

    def fixtures_for_date(self, date: str) -> list[dict]:
        date = self._require_iso_date(date)
        body = self.get("fixtures", {"date": date, "timezone": "UTC"})
        source_url = f"{BASE_URL}/fixtures?date={date}&timezone=UTC"
        fixtures = []
        for item in body["response"]:
            if not isinstance(item, dict):
                continue
            fixture = item.get("fixture")
            teams = item.get("teams")
            league = item.get("league")
            if not all(isinstance(value, dict) for value in (fixture, teams, league)):
                continue
            home = teams.get("home")
            away = teams.get("away")
            if not isinstance(home, dict) or not isinstance(away, dict):
                continue
            fixture_id = self._positive_int(fixture.get("id"))
            league_id = self._positive_int(league.get("id"))
            season = self._positive_int(league.get("season"))
            home_id = self._positive_int(home.get("id"))
            away_id = self._positive_int(away.get("id"))
            kickoff = fixture.get("date")
            try:
                kickoff_at = datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
            except (AttributeError, TypeError, ValueError):
                continue
            if kickoff_at.tzinfo is None or kickoff_at.utcoffset() is None:
                continue
            if kickoff_at.astimezone(timezone.utc).date().isoformat() != date:
                continue
            home_name = home.get("name")
            away_name = away.get("name")
            competition = league.get("name")
            if not all(isinstance(value, str) and value.strip() and len(value.strip()) <= 200
                       for value in (home_name, away_name, competition)):
                continue
            if home_name.strip().casefold() == away_name.strip().casefold():
                continue
            if not all((fixture_id, league_id, season, home_id, away_id)):
                continue
            if home_id == away_id or not 1900 <= season <= 2200:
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
                "provider_league_id": league_id,
                "season": season,
                "provider_home_team_id": home_id,
                "provider_away_team_id": away_id,
            })
        return fixtures

    def team_statistics(self, league_id: int, season: int, team_id: int, date: str) -> dict:
        """Return team statistics limited to the requested YYYY-MM-DD cutoff."""
        league_id = self._require_positive_id(league_id, "league_id")
        team_id = self._require_positive_id(team_id, "team_id")
        if type(season) is not int or not 1900 <= season <= 2200:
            raise ProviderError("season must be an integer between 1900 and 2200.")
        date = self._require_iso_date(date)
        return self.get("teams/statistics", {
            "league": league_id, "season": season, "team": team_id, "date": date
        })

    def fixture_by_id(self, fixture_id: int) -> dict:
        """Fetch one fixture and its current status/score by provider ID."""
        fixture_id = self._require_positive_id(fixture_id, "fixture_id")
        return self.get("fixtures", {"id": fixture_id})
