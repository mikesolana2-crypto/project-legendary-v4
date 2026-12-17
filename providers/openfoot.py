"""OpenFoot API v1 read-only adapter.

This adapter only retrieves and validates source data. It does not create
forecasts, mark fixtures verified, or write to the production database.
Keep OPENFOOT_API_KEY server-side; never expose it in browser code.
"""
from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_URL = "https://openfootapi.com/v1"


class OpenFootError(RuntimeError):
    """Typed provider/API failure with a safe message."""


class OpenFootClient:
    def __init__(self, api_key: str | None = None, timeout: int = 20):
        self.api_key = api_key or os.getenv("OPENFOOT_API_KEY")
        if not self.api_key:
            raise OpenFootError(
                "Set OPENFOOT_API_KEY in the environment; never commit it."
            )
        self.timeout = timeout

    def get(self, endpoint: str, params: dict | None = None):
        query = urlencode(params or {})
        url = f"{BASE_URL}/{endpoint.lstrip('/')}"
        if query:
            url = f"{url}?{query}"
        request = Request(
            url,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "application/json",
                "User-Agent": "ProjectLegendaryV4/1.0",
            },
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            # Do not echo request headers or credentials in errors.
            try:
                detail = json.loads(exc.read().decode("utf-8"))
                code = (detail.get("error") or {}).get("code", "http_error")
            except Exception:
                code = "http_error"
            raise OpenFootError(f"OpenFoot API HTTP {exc.code}: {code}") from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise OpenFootError(f"OpenFoot API request failed: {type(exc).__name__}") from exc

        if not isinstance(payload, dict):
            raise OpenFootError("OpenFoot API returned an invalid response envelope.")
        if payload.get("error"):
            error = payload["error"]
            raise OpenFootError(
                f"OpenFoot API error: {error.get('code', 'unknown_error')}"
            )
        return payload

    def matches(self, competition: str, season: str) -> dict:
        if not competition or not season:
            raise ValueError("competition and season are required")
        payload = self.get(
            "matches", {"competition": competition, "season": season}
        )
        data = payload.get("data")
        if not isinstance(data, list):
            raise OpenFootError("OpenFoot matches response did not contain a data list.")
        return payload

    def standings(self, competition: str) -> dict:
        if not competition:
            raise ValueError("competition is required")
        payload = self.get("standings", {"competition": competition})
        if "data" not in payload:
            raise OpenFootError("OpenFoot standings response did not contain data.")
        return payload


def validate_matches(payload: dict) -> dict:
    """Summarize data quality without silently repairing provider records."""
    matches = payload.get("data")
    if not isinstance(matches, list):
        raise ValueError("matches payload must contain a data list")

    ids = [m.get("id") for m in matches if isinstance(m, dict)]
    duplicate_ids = sorted({item for item in ids if ids.count(item) > 1 and item})
    invalid = []
    finished = 0
    scored = 0
    for index, match in enumerate(matches):
        if not isinstance(match, dict):
            invalid.append({"index": index, "reason": "match_not_object"})
            continue
        required = ("id", "competitionId", "kickoffAt", "status", "homeTeam", "awayTeam")
        missing = [field for field in required if not match.get(field)]
        if missing:
            invalid.append({"index": index, "reason": "missing_fields", "fields": missing})
            continue
        if match["status"] == "finished":
            finished += 1
            score = match.get("score")
            if (
                isinstance(score, dict)
                and isinstance(score.get("home"), int)
                and isinstance(score.get("away"), int)
                and score["home"] >= 0
                and score["away"] >= 0
            ):
                scored += 1

    meta = payload.get("meta") or {}
    return {
        "total": len(matches),
        "finished": finished,
        "finished_with_valid_scores": scored,
        "invalid_records": invalid,
        "duplicate_match_ids": duplicate_ids,
        "source_metadata_present": bool(meta.get("sources")),
        "meta": meta,
    }
