"""Capture OpenFoot responses in an isolated, append-only staging database.

This command never writes to legendary.sqlite3, verifies fixtures, or creates
forecasts. Raw provider payloads and provenance are retained for review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from providers.openfoot import OpenFootClient, OpenFootError, validate_matches


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _is_identifier(value: Any) -> bool:
    return isinstance(value, (str, int)) and not isinstance(value, bool) and bool(str(value).strip())


def validate_snapshot(payload: dict, competition: str) -> dict:
    """Strictly assess structural eligibility while retaining the untouched payload."""
    summary = validate_matches(payload)
    invalid = list(summary["invalid_records"])
    warnings: list[dict] = []
    matches = payload["data"]
    seen: set[str] = set()

    for index, match in enumerate(matches):
        if not isinstance(match, dict):
            continue

        match_id = match.get("id")
        if _is_identifier(match_id):
            normalized_id = str(match_id)
            if normalized_id in seen and not any(
                item.get("index") == index and item.get("reason") == "duplicate_id"
                for item in invalid
            ):
                invalid.append({"index": index, "reason": "duplicate_id"})
            seen.add(normalized_id)
        else:
            invalid.append({"index": index, "reason": "invalid_match_id"})

        provider_competition = match.get("competitionId")
        if not _is_identifier(provider_competition):
            invalid.append({"index": index, "reason": "invalid_competition_id"})
        elif str(provider_competition) != str(competition):
            invalid.append({
                "index": index,
                "reason": "competition_id_mismatch",
                "actual": str(provider_competition),
            })

        kickoff = match.get("kickoffAt")
        try:
            parsed = datetime.fromisoformat(str(kickoff).replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError("timezone_required")
        except (TypeError, ValueError):
            invalid.append({"index": index, "reason": "invalid_or_timezone_naive_kickoff"})

        status = match.get("status")
        if not isinstance(status, str) or not status.strip():
            invalid.append({"index": index, "reason": "invalid_status"})

        for side in ("homeTeam", "awayTeam"):
            team = match.get(side)
            if not isinstance(team, dict):
                continue
            if not isinstance(team.get("name"), str) or not team["name"].strip():
                invalid.append({"index": index, "reason": f"{side}_missing_name"})
            if not _is_identifier(team.get("id")):
                warnings.append({"index": index, "reason": f"{side}_missing_stable_id"})

        if status == "finished":
            score = match.get("score")
            home = score.get("home") if isinstance(score, dict) else None
            away = score.get("away") if isinstance(score, dict) else None
            valid_home = isinstance(home, int) and not isinstance(home, bool) and home >= 0
            valid_away = isinstance(away, int) and not isinstance(away, bool) and away >= 0
            if not (valid_home and valid_away):
                invalid.append({"index": index, "reason": "finished_match_missing_valid_score"})

    if not summary["source_metadata_present"]:
        warnings.append({"reason": "source_metadata_missing"})
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        warnings.append({"reason": "meta_not_object"})

    return {
        "total": summary["total"],
        "finished": summary["finished"],
        "finished_with_valid_scores": summary["finished_with_valid_scores"],
        "invalid_records": invalid,
        "warnings": warnings,
        "source_metadata_present": summary["source_metadata_present"],
        "duplicate_match_ids": summary["duplicate_match_ids"],
        "status": "READY_FOR_MANUAL_REVIEW" if not invalid and summary["source_metadata_present"] else "REVIEW_REQUIRED",
    }


def initialize_staging_db(path: str | Path) -> None:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS openfoot_snapshots (
                snapshot_id TEXT PRIMARY KEY,
                staged_at_utc TEXT NOT NULL,
                competition_id TEXT NOT NULL,
                season TEXT NOT NULL,
                request_descriptor TEXT NOT NULL,
                response_sha256 TEXT NOT NULL,
                source_metadata_json TEXT NOT NULL,
                validation_json TEXT NOT NULL,
                raw_payload_json TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS openfoot_snapshots_no_update
            BEFORE UPDATE ON openfoot_snapshots
            BEGIN
                SELECT RAISE(ABORT, 'staged source snapshots are immutable');
            END
        """)
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS openfoot_snapshots_no_delete
            BEFORE DELETE ON openfoot_snapshots
            BEGIN
                SELECT RAISE(ABORT, 'staged source snapshots are immutable');
            END
        """)


def _prepare_snapshot(
    payload: dict,
    competition: str,
    season: str,
    *,
    page_number: int,
    request_cursor: str | None,
) -> tuple[dict, tuple]:
    validation = validate_snapshot(payload, competition)
    raw_json = canonical_json(payload)
    response_hash = hashlib.sha256(raw_json.encode("utf-8")).hexdigest()
    meta = payload.get("meta")
    source_metadata = meta if isinstance(meta, dict) else {}
    staged_at = utc_now()
    snapshot_id = str(uuid.uuid4())
    descriptor = canonical_json({
        "method": "GET",
        "endpoint": "/v1/matches",
        "competition": competition,
        "season": season,
        "page": page_number,
        "cursor": request_cursor,
    })
    report = {
        "snapshot_id": snapshot_id,
        "staged_at_utc": staged_at,
        "competition": competition,
        "season": season,
        "response_sha256": response_hash,
        **validation,
    }
    row = (
        snapshot_id, staged_at, competition, season, descriptor,
        response_hash, canonical_json(source_metadata),
        canonical_json(validation), raw_json,
    )
    return report, row


def stage_pages(
    pages: list[tuple[str | None, dict]],
    competition: str,
    season: str,
    database_path: str | Path,
    *,
    start_page_number: int = 1,
) -> list[dict]:
    """Stage a complete fetched page set in one SQLite transaction.

    If any page insert fails, SQLite rolls back the entire batch so the
    staging database cannot contain a partial pagination run.
    """
    if not pages:
        raise ValueError("at least one OpenFoot page is required")

    prepared = [
        _prepare_snapshot(
            payload,
            competition,
            season,
            page_number=page_number,
            request_cursor=request_cursor,
        )
        for page_number, (request_cursor, payload) in enumerate(pages, start=start_page_number)
    ]
    initialize_staging_db(database_path)
    with sqlite3.connect(database_path) as db:
        db.execute("BEGIN IMMEDIATE")
        for _, row in prepared:
            db.execute("""
                INSERT INTO openfoot_snapshots (
                    snapshot_id, staged_at_utc, competition_id, season,
                    request_descriptor, response_sha256, source_metadata_json,
                    validation_json, raw_payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, row)

    reports = []
    for report, _ in prepared:
        reports.append({
            **report,
            "staging_database": str(database_path),
            "core_database_modified": False,
            "forecasts_created": 0,
            "fixtures_verified": 0,
        })
    return reports


def stage_payload(
    payload: dict,
    competition: str,
    season: str,
    database_path: str | Path,
    *,
    page_number: int = 1,
    request_cursor: str | None = None,
) -> dict:
    """Stage one payload while preserving the original single-page API."""
    return stage_pages(
        [(request_cursor, payload)],
        competition,
        season,
        database_path,
        start_page_number=page_number,
    )[0]


def fetch_all_pages(client: OpenFootClient, competition: str, season: str, max_pages: int = 100) -> list[tuple[str | None, dict]]:
    """Fetch every cursor page before writing any snapshots."""
    pages: list[tuple[str | None, dict]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()

    for _ in range(max_pages):
        if cursor is None:
            payload = client.matches(competition, season)
        else:
            payload = client.get("matches", {
                "competition": competition,
                "season": season,
                "cursor": cursor,
            })

        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise OpenFootError("OpenFoot returned an invalid paginated matches response.")
        pages.append((cursor, payload))

        meta = payload.get("meta")
        pagination = meta.get("pagination") if isinstance(meta, dict) else None
        next_cursor = pagination.get("next_cursor") if isinstance(pagination, dict) else None
        if next_cursor is None or next_cursor == "":
            return pages
        if not isinstance(next_cursor, str) or next_cursor in seen_cursors or next_cursor == cursor:
            raise OpenFootError("OpenFoot pagination cursor repeated or was invalid.")
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    raise OpenFootError(f"OpenFoot pagination exceeded the safety limit of {max_pages} pages.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage all OpenFoot cursor pages without importing them into the core database.")
    parser.add_argument("--competition", required=True, help="OpenFoot competition ID")
    parser.add_argument("--season", required=True, help="Season, e.g. 2026/27")
    parser.add_argument("--database", default="openfoot-staging.sqlite3", help="Separate staging SQLite file")
    args = parser.parse_args()

    try:
        client = OpenFootClient()
        pages = fetch_all_pages(client, args.competition, args.season)
        all_matches = [
            match
            for _, payload in pages
            for match in payload["data"]
        ]
        first_meta = pages[0][1].get("meta", {})
        aggregate_payload = {"data": all_matches, "meta": first_meta}
        aggregate_validation = validate_snapshot(aggregate_payload, args.competition)

        expected_total = first_meta.get("total_count") if isinstance(first_meta, dict) else None
        page_totals = [
            payload.get("meta", {}).get("total_count")
            for _, payload in pages
            if isinstance(payload.get("meta"), dict)
        ]
        valid_expected_total = (
            isinstance(expected_total, int)
            and not isinstance(expected_total, bool)
            and expected_total >= 0
        )
        count_mismatch = valid_expected_total and (
            len(all_matches) != expected_total
            or any(total != expected_total for total in page_totals)
        )
        if expected_total is not None and not valid_expected_total:
            aggregate_validation["warnings"].append({
                "reason": "pagination_total_invalid",
            })
            aggregate_validation["status"] = "REVIEW_REQUIRED"
        if count_mismatch:
            aggregate_validation["warnings"].append({
                "reason": "pagination_total_mismatch",
                "expected_total": expected_total,
                "retrieved_total": len(all_matches),
            })
            aggregate_validation["status"] = "REVIEW_REQUIRED"

        page_reports = stage_pages(
            pages,
            args.competition,
            args.season,
            args.database,
        )

        report = {
            "competition": args.competition,
            "season": args.season,
            "pages_staged": len(page_reports),
            "total": len(all_matches),
            "unique_match_ids": len({
                str(match["id"])
                for match in all_matches
                if isinstance(match, dict) and _is_identifier(match.get("id"))
            }),
            "expected_total": expected_total,
            "pagination_complete": (not count_mismatch) if valid_expected_total else None,
            **aggregate_validation,
            "page_snapshots": [
                {
                    "snapshot_id": item["snapshot_id"],
                    "response_sha256": item["response_sha256"],
                    "total": item["total"],
                }
                for item in page_reports
            ],
            "staging_database": str(args.database),
            "core_database_modified": False,
            "forecasts_created": 0,
            "fixtures_verified": 0,
        }
    except (OpenFootError, ValueError, sqlite3.Error) as exc:
        print(f"OpenFoot staging failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["status"] == "READY_FOR_MANUAL_REVIEW" else 2


if __name__ == "__main__":
    raise SystemExit(main())
