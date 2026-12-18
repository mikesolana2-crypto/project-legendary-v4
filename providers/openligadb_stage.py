"""Manually stage OpenLigaDB snapshots in a separate local research database."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from providers.openligadb import OpenLigaDBClient, validate_matches


def _initialize(database_path: str) -> None:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS openligadb_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                league_shortcut TEXT NOT NULL,
                season INTEGER NOT NULL,
                group_key TEXT NOT NULL,
                group_order_id INTEGER,
                last_changed TEXT NOT NULL,
                retrieved_at_utc TEXT NOT NULL,
                source_url TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                validation_json TEXT NOT NULL,
                UNIQUE (league_shortcut, season, group_key, last_changed)
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS openligadb_snapshots_latest
            ON openligadb_snapshots
                (league_shortcut, season, group_key, retrieved_at_utc DESC)
        """)


def stage(database_path: str, league_shortcut: str, season: int | str,
          group_order_id: int | None = None,
          client: OpenLigaDBClient | None = None) -> dict:
    """Stage a season snapshot, or cache one matchday using its change marker.

    OpenLigaDB's getlastchangedate endpoint requires a groupOrderId. For a
    full-season request there is no season-wide marker, so fetch the season
    endpoint directly and use its retrieval timestamp as snapshot identity.
    """
    client = client or OpenLigaDBClient()
    league = client._league(league_shortcut)
    season_value = client._season(season)
    if group_order_id is not None and (
        type(group_order_id) is not int or group_order_id < 1
    ):
        raise ValueError("group_order_id must be a positive integer")

    _initialize(database_path)
    group_key = str(group_order_id) if group_order_id is not None else ""

    if group_order_id is None:
        # The provider exposes last-change dates per matchday only. Avoid
        # calling that endpoint without a group (which returns HTTP 404).
        payload = client.matches(league, int(season_value))
        last_changed = payload.get("source", {}).get("retrieved_at_utc")
        if not isinstance(last_changed, str) or not last_changed:
            raise ValueError("season_snapshot_missing_retrieval_timestamp")
        full_fetch_performed = True
        existing = None
    else:
        with sqlite3.connect(database_path) as db:
            existing = db.execute("""
                SELECT id, last_changed, content_sha256, validation_json
                FROM openligadb_snapshots
                WHERE league_shortcut=? AND season=? AND group_key=?
                ORDER BY retrieved_at_utc DESC, id DESC LIMIT 1
            """, (league, int(season_value), group_key)).fetchone()

        changed = client.last_changed(league, int(season_value), group_order_id)
        last_changed = changed["last_changed"]
        if existing and existing[1] == last_changed:
            return {
                "status": "unchanged",
                "snapshot_id": existing[0],
                "last_changed": last_changed,
                "content_sha256": existing[2],
                "validation": json.loads(existing[3]),
                "full_fetch_performed": False,
            }
        payload = client.matches(league, int(season_value), group_order_id)
        full_fetch_performed = True

    validation = validate_matches(payload)
    payload_text = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    validation_text = json.dumps(validation, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(payload_text.encode("utf-8")).hexdigest()
    retrieved = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    source_url = payload["source"]["url"]

    with sqlite3.connect(database_path) as db:
        cursor = db.execute("""
            INSERT OR IGNORE INTO openligadb_snapshots
            (league_shortcut, season, group_key, group_order_id, last_changed,
             retrieved_at_utc, source_url, payload_json, content_sha256, validation_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (league, int(season_value), group_key, group_order_id, last_changed,
              retrieved, source_url, payload_text, digest, validation_text))
        if cursor.rowcount:
            snapshot_id = cursor.lastrowid
            status = "staged"
        else:
            row = db.execute("""
                SELECT id FROM openligadb_snapshots
                WHERE league_shortcut=? AND season=? AND group_key=? AND last_changed=?
            """, (league, int(season_value), group_key, last_changed)).fetchone()
            snapshot_id = row[0]
            status = "unchanged"

    return {
        "status": status,
        "snapshot_id": snapshot_id,
        "last_changed": last_changed,
        "content_sha256": digest,
        "validation": validation,
        "full_fetch_performed": full_fetch_performed,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Stage OpenLigaDB data locally for research.")
    parser.add_argument("league_shortcut")
    parser.add_argument("season", type=int, help="four-digit season starting year")
    parser.add_argument("--group", type=int, default=None, help="optional matchday/group ID")
    parser.add_argument("--database", default="openligadb-staging.sqlite3")
    args = parser.parse_args()
    print(json.dumps(stage(args.database, args.league_shortcut, args.season, args.group), indent=2))
