"""Run a walk-forward backtest against a locally staged OpenLigaDB season."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from audit.backtest_export import backtest_csv
from audit.walk_forward import walk_forward_backtest


def run(database_path: str, league_shortcut: str, season: int,
        group_order_id: int | None = None, min_team_history: int = 1) -> dict:
    group_key = str(group_order_id) if group_order_id is not None else ""
    uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        row = db.execute("""
            SELECT id, source_url, content_sha256, payload_json, validation_json
            FROM openligadb_snapshots
            WHERE league_shortcut=? AND season=? AND group_key=?
            ORDER BY retrieved_at_utc DESC, id DESC LIMIT 1
        """, (league_shortcut, season, group_key)).fetchone()
    if row is None:
        raise ValueError("staged_snapshot_not_found")
    snapshot_id, source_url, digest, payload_text, validation_text = row
    payload = json.loads(payload_text)
    validation = json.loads(validation_text)
    report = walk_forward_backtest(payload, min_team_history=min_team_history)
    report["source"] = {
        "provider": "OpenLigaDB",
        "source_url": source_url,
        "snapshot_id": snapshot_id,
        "content_sha256": digest,
        "validation": validation,
    }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a chronology-safe OpenLigaDB backtest.")
    parser.add_argument("league_shortcut")
    parser.add_argument("season", type=int)
    parser.add_argument("--group", type=int, default=None)
    parser.add_argument("--database", default="openligadb-staging.sqlite3")
    parser.add_argument("--min-team-history", type=int, default=1)
    parser.add_argument("--format", choices=("json", "csv"), default="json",
                        help="report format (default: json)")
    parser.add_argument("--output", type=Path, default=None,
                        help="write the report to this file instead of stdout")
    args = parser.parse_args()
    report = run(args.database, args.league_shortcut, args.season,
                 args.group, args.min_team_history)
    rendered = (backtest_csv(report) if args.format == "csv"
                else json.dumps(report, indent=2, allow_nan=False) + "\\n")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8", newline="")
    else:
        sys.stdout.write(rendered)
