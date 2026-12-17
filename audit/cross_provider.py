"""Read-only comparison of API-Football fixtures with staged OpenFoot snapshots."""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

KICKOFF_TOLERANCE_SECONDS = 300
_SUFFIXES = {"fc", "fk", "fa", "sc", "sk", "pfk", "club"}
_TRANSLATION = str.maketrans({"ı": "i", "ə": "e", "ş": "s", "ç": "c", "ğ": "g", "ö": "o", "ü": "u"})


def _parse_time(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _canonical_status(value):
    """Map provider-specific labels to comparable broad match states."""
    if not isinstance(value, str) or not value.strip():
        return None
    status = value.strip().casefold()
    if status in {"ns", "not started", "scheduled", "timed"}:
        return "scheduled"
    if status in {"ft", "aet", "pen", "finished", "after extra time", "after penalties"}:
        return "finished"
    if status in {"1h", "2h", "ht", "et", "p", "live", "inplay", "in_play"}:
        return "live"
    return status


def _team_key(value):
    if not isinstance(value, str):
        return ""
    normalized = unicodedata.normalize("NFKD", value.casefold().translate(_TRANSLATION))
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    tokens = re.findall(r"[a-z0-9]+", normalized)
    return " ".join(token for token in tokens if token not in _SUFFIXES)


def _read_only(path):
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(str(resolved))
    return sqlite3.connect(f"file:{resolved}?mode=ro", uri=True)


def _api_payload_details(raw):
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}
    candidates = payload.get("response") or payload.get("data") or []
    if isinstance(candidates, dict):
        candidates = [candidates]
    if not isinstance(candidates, list) or not candidates:
        candidates = [payload]
    item = next((entry for entry in candidates if isinstance(entry, dict)), {})
    fixture = item.get("fixture") if isinstance(item.get("fixture"), dict) else {}
    goals = item.get("goals") if isinstance(item.get("goals"), dict) else {}
    status = fixture.get("status") if isinstance(fixture.get("status"), dict) else {}
    home, away = goals.get("home"), goals.get("away")
    valid = (isinstance(home, int) and not isinstance(home, bool) and home >= 0
             and isinstance(away, int) and not isinstance(away, bool) and away >= 0)
    return {"status": status.get("short") or status.get("long"),
            "home_goals": home if valid else None, "away_goals": away if valid else None}


def _load_api_fixtures(path):
    with _read_only(path) as db:
        rows = db.execute("""
            SELECT f.id, f.competition, f.home_team, f.away_team, f.kickoff_utc,
                   f.source_name, f.retrieved_at_utc, s.captured_at_utc, s.payload_json
            FROM fixtures f
            LEFT JOIN data_snapshots s ON s.id = (
                SELECT id FROM data_snapshots WHERE fixture_id = f.id
                ORDER BY captured_at_utc DESC, id DESC LIMIT 1
            )
            ORDER BY f.kickoff_utc
        """).fetchall()
    result = []
    for row in rows:
        result.append({
            "fixture_id": row[0], "competition": row[1], "home_team": row[2],
            "away_team": row[3], "kickoff_utc": row[4], "source_name": row[5],
            "captured_at_utc": row[7] or row[6], **_api_payload_details(row[8]),
        })
    return result


def _load_openfoot_fixtures(path):
    with _read_only(path) as db:
        snapshots = db.execute("""
            SELECT staged_at_utc, raw_payload_json FROM openfoot_snapshots
            ORDER BY staged_at_utc, snapshot_id
        """).fetchall()
    latest = {}
    for staged_at, raw in snapshots:
        try:
            payload = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            continue
        matches = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(matches, list):
            continue
        for match in matches:
            if not isinstance(match, dict) or not isinstance(match.get("id"), str):
                continue
            home = match.get("homeTeam") if isinstance(match.get("homeTeam"), dict) else {}
            away = match.get("awayTeam") if isinstance(match.get("awayTeam"), dict) else {}
            score = match.get("score") if isinstance(match.get("score"), dict) else {}
            hg, ag = score.get("home"), score.get("away")
            valid = (isinstance(hg, int) and not isinstance(hg, bool) and hg >= 0
                     and isinstance(ag, int) and not isinstance(ag, bool) and ag >= 0)
            latest[match["id"]] = {
                "fixture_id": match["id"], "competition": match.get("competitionId"),
                "home_team": home.get("name"), "away_team": away.get("name"),
                "kickoff_utc": match.get("kickoffAt"), "status": match.get("status"),
                "home_goals": hg if valid else None, "away_goals": ag if valid else None,
                "source_name": "OpenFoot", "captured_at_utc": staged_at,
            }
    return list(latest.values())


def build_cross_provider_report(core_database, staging_database,
                                kickoff_tolerance_seconds=KICKOFF_TOLERANCE_SECONDS):
    """Compare local provider snapshots without modifying either database."""
    if not 0 <= kickoff_tolerance_seconds <= 3600:
        raise ValueError("kickoff tolerance must be between 0 and 3600 seconds")
    try:
        api_rows = _load_api_fixtures(core_database)
        open_rows = _load_openfoot_fixtures(staging_database)
    except FileNotFoundError as exc:
        return {
            "available": False, "status": "STAGING_OR_CORE_DATABASE_NOT_FOUND",
            "message": "Both the core research database and OpenFoot staging database must be present.",
            "missing_path": Path(str(exc)).name,
            "summary": {"api_football": 0, "openfoot": 0, "matched": 0,
                        "unmatched_api": 0, "unmatched_openfoot": 0, "ambiguous": 0},
            "matches": [],
        }
    except sqlite3.Error:
        return {
            "available": False, "status": "DATABASE_READ_ERROR",
            "message": "A provider database could not be read. No data was changed.",
            "summary": {"api_football": 0, "openfoot": 0, "matched": 0,
                        "unmatched_api": 0, "unmatched_openfoot": 0, "ambiguous": 0},
            "matches": [],
        }

    by_teams = {}
    for row in open_rows:
        key = (_team_key(row["home_team"]), _team_key(row["away_team"]))
        if all(key):
            by_teams.setdefault(key, []).append(row)

    # Build the complete candidate graph before assigning any pair. A greedy
    # one-pass match can hide collisions: whichever API row happens to be read
    # first would consume the OpenFoot row and make the other look merely absent.
    candidates_by_api = {}
    api_indices_by_open = {}
    for api_index, api in enumerate(api_rows):
        key = (_team_key(api["home_team"]), _team_key(api["away_team"]))
        api_time = _parse_time(api["kickoff_utc"])
        candidates = []
        if all(key) and api_time:
            for candidate in by_teams.get(key, []):
                other_time = _parse_time(candidate["kickoff_utc"])
                if other_time and abs((api_time - other_time).total_seconds()) <= kickoff_tolerance_seconds:
                    candidates.append(candidate)
        candidates_by_api[api_index] = candidates
        for candidate in candidates:
            api_indices_by_open.setdefault(candidate["fixture_id"], []).append(api_index)

    matches, used_open = [], set()
    unmatched_api = ambiguous = 0
    for api_index, api in enumerate(api_rows):
        candidates = candidates_by_api[api_index]
        contested = [
            candidate for candidate in candidates
            if len(api_indices_by_open.get(candidate["fixture_id"], [])) > 1
        ]
        is_unique_pair = len(candidates) == 1 and not contested
        if not is_unique_pair:
            if candidates:
                ambiguous += 1
                state = "ambiguous"
            else:
                unmatched_api += 1
                state = "unmatched"
            matches.append({
                "match_status": state, "api_fixture_id": api["fixture_id"],
                "api_home_team": api["home_team"], "api_away_team": api["away_team"],
                "api_kickoff_utc": api["kickoff_utc"], "api_source": api["source_name"],
                "openfoot_candidates": len(candidates),
                "competing_api_fixtures": max(
                    (len(api_indices_by_open.get(c["fixture_id"], [])) for c in candidates),
                    default=0,
                ),
            })
            continue

        other = candidates[0]
        used_open.add(other["fixture_id"])
        api_time = _parse_time(api["kickoff_utc"])
        api_status, open_status = api.get("status"), other.get("status")
        api_state, open_state = _canonical_status(api_status), _canonical_status(open_status)
        status_comparison = (
            "same" if api_state and open_state and api_state == open_state
            else "different" if api_state and open_state else "not_available"
        )
        result_comparison = "not_comparable"
        if api_state == "finished" and open_state == "finished":
            if api["home_goals"] is not None and other["home_goals"] is not None:
                result_comparison = "agree" if (api["home_goals"], api["away_goals"]) == (other["home_goals"], other["away_goals"]) else "disagree"
            else:
                result_comparison = "final_score_missing"
        other_time = _parse_time(other["kickoff_utc"])
        matches.append({
            "match_status": "matched", "api_fixture_id": api["fixture_id"],
            "openfoot_fixture_id": other["fixture_id"], "home_team": api["home_team"],
            "away_team": api["away_team"], "api_kickoff_utc": api["kickoff_utc"],
            "openfoot_kickoff_utc": other["kickoff_utc"],
            "kickoff_delta_seconds": int(abs((api_time - other_time).total_seconds())),
            "api_source": api["source_name"], "openfoot_source": other["source_name"],
            "api_captured_at_utc": api["captured_at_utc"],
            "openfoot_captured_at_utc": other["captured_at_utc"],
            "api_status": api_status, "openfoot_status": open_status,
            "status_comparison": status_comparison,
            "api_score": [api["home_goals"], api["away_goals"]] if api["home_goals"] is not None else None,
            "openfoot_score": [other["home_goals"], other["away_goals"]] if other["home_goals"] is not None else None,
            "result_comparison": result_comparison, "verification_status": "not_changed",
        })

    summary = {
        "api_football": len(api_rows), "openfoot": len(open_rows),
        "matched": sum(row["match_status"] == "matched" for row in matches),
        "unmatched_api": unmatched_api, "unmatched_openfoot": len(open_rows) - len(used_open),
        "ambiguous": ambiguous,
        "status_differences": sum(row.get("status_comparison") == "different" for row in matches),
        "result_agreements": sum(row.get("result_comparison") == "agree" for row in matches),
        "result_disagreements": sum(row.get("result_comparison") == "disagree" for row in matches),
    }
    return {
        "available": True, "status": "READ_ONLY_COMPARISON",
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "matching_rule": "normalized home/away team names plus kickoff within configured tolerance",
        "kickoff_tolerance_seconds": kickoff_tolerance_seconds, "summary": summary,
        "matches": matches,
        "limitations": [
            "A candidate match is not independent proof of fixture truth.",
            "Status differences can result from different provider capture times.",
            "Final-score comparison is reported only when both providers identify the match as finished and supply valid scores.",
            "No fixture is verified and no outcome or forecast is created by this report.",
        ],
    }
