"""OpenLigaDB free, read-only football data adapter.

This is a staging/research adapter only: it never verifies fixtures, writes to
the core database, or creates forecasts. OpenLigaDB data is community-entered
and coverage/completeness must be checked before any downstream use.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE_URL = "https://api.openligadb.de"
USER_AGENT = (
    "ProjectLegendaryV4/1.0 "
    "(+https://github.com/mikesolana2-crypto/project-legendary-v4)"
)


class OpenLigaDBError(RuntimeError):
    """Safe provider error without response headers or credentials."""


class OpenLigaDBClient:
    def __init__(self, timeout: int = 15):
        if type(timeout) is not int or timeout < 1 or timeout > 60:
            raise ValueError("timeout must be an integer from 1 to 60 seconds")
        self.timeout = timeout

    def get(self, path: str):
        url = f"{BASE_URL}/{path.lstrip('/')}"
        request = Request(url, headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        })
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise OpenLigaDBError(f"OpenLigaDB HTTP {exc.code}") from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise OpenLigaDBError(
                f"OpenLigaDB request failed: {type(exc).__name__}"
            ) from exc
        if not isinstance(payload, (dict, list, str)):
            raise OpenLigaDBError("OpenLigaDB returned an invalid response.")
        return payload

    @staticmethod
    def _league(league_shortcut: str) -> str:
        if not isinstance(league_shortcut, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{2,16}", league_shortcut
        ):
            raise ValueError("invalid league shortcut")
        return quote(league_shortcut, safe="")

    @staticmethod
    def _season(season: int | str) -> str:
        value = str(season)
        if not re.fullmatch(r"\d{4}", value):
            raise ValueError("season must be a four-digit starting year")
        return value

    def matches(self, league_shortcut: str, season: int | str,
                group_order_id: int | None = None) -> dict:
        league = self._league(league_shortcut)
        season_value = self._season(season)
        path = f"getmatchdata/{league}/{season_value}"
        if group_order_id is not None:
            if type(group_order_id) is not int or group_order_id < 1:
                raise ValueError("group_order_id must be a positive integer")
            path += f"/{group_order_id}"
        payload = self.get(path)
        if not isinstance(payload, list):
            raise OpenLigaDBError("OpenLigaDB match response was not a list.")
        return {
            "data": payload,
            "source": {
                "name": "OpenLigaDB",
                "url": f"{BASE_URL}/{path}",
                "license": "ODbL-1.0",
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            },
        }

    def last_changed(self, league_shortcut: str, season: int | str,
                     group_order_id: int | None = None) -> dict:
        league = self._league(league_shortcut)
        season_value = self._season(season)
        path = f"getlastchangedate/{league}/{season_value}"
        if group_order_id is not None:
            if type(group_order_id) is not int or group_order_id < 1:
                raise ValueError("group_order_id must be a positive integer")
            path += f"/{group_order_id}"
        payload = self.get(path)
        if not isinstance(payload, str) or not payload.strip():
            raise OpenLigaDBError("OpenLigaDB last-change response was invalid.")
        return {"last_changed": payload, "source_url": f"{BASE_URL}/{path}"}


def validate_matches(payload: dict) -> dict:
    """Validate structure and final-score availability without repairing data."""
    matches = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(matches, list):
        raise ValueError("payload must contain a data list")

    ids = [str(m.get("matchID")) for m in matches
           if isinstance(m, dict) and m.get("matchID") is not None]
    counts = Counter(ids)
    duplicates = sorted(match_id for match_id, count in counts.items() if count > 1)
    invalid = []
    finished = 0
    scored = 0
    valid_dates = 0

    for index, match in enumerate(matches):
        if not isinstance(match, dict):
            invalid.append({"index": index, "reason": "match_not_object"})
            continue
        required = ("matchID", "leagueShortcut", "leagueSeason",
                    "matchDateTimeUTC", "team1", "team2", "matchIsFinished")
        missing = [field for field in required if match.get(field) is None]
        if missing:
            invalid.append({"index": index, "reason": "missing_fields", "fields": missing})
            continue
        if (not isinstance(match["team1"], dict)
                or not isinstance(match["team2"], dict)
                or not match["team1"].get("teamName")
                or not match["team2"].get("teamName")):
            invalid.append({"index": index, "reason": "invalid_team"})
            continue
        if type(match["matchIsFinished"]) is not bool:
            invalid.append({"index": index, "reason": "invalid_finished_flag"})
            continue
        try:
            kickoff = datetime.fromisoformat(
                str(match["matchDateTimeUTC"]).replace("Z", "+00:00")
            )
            if kickoff.tzinfo is None:
                raise ValueError("timezone required")
            valid_dates += 1
        except (TypeError, ValueError):
            invalid.append({"index": index, "reason": "invalid_kickoff"})
            continue

        if match["matchIsFinished"]:
            finished += 1
            results = match.get("matchResults")
            final = [
                result for result in results if isinstance(result, dict)
                and result.get("resultTypeID") == 2
            ] if isinstance(results, list) else []
            if len(final) != 1:
                invalid.append({"index": index, "reason": "final_result_missing_or_ambiguous"})
                continue
            home, away = final[0].get("pointsTeam1"), final[0].get("pointsTeam2")
            if type(home) is int and type(away) is int and home >= 0 and away >= 0:
                scored += 1
            else:
                invalid.append({"index": index, "reason": "invalid_final_score"})

    source = payload.get("source") if isinstance(payload, dict) else {}
    return {
        "total": len(matches),
        "finished": finished,
        "finished_with_valid_scores": scored,
        "valid_kickoff_dates": valid_dates,
        "invalid_records": invalid,
        "duplicate_match_ids": duplicates,
        "source": source if isinstance(source, dict) else {},
        "source_metadata_present": isinstance(source, dict) and bool(source.get("url")),
    }
