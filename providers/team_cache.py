"""Persistent cache of dated team-statistics responses.

Cache entries are immutable and may only be reused after their capture time.
The date cutoff is part of the key; today's aggregate is never requested here.
"""
import json
import sqlite3
from datetime import datetime, timezone


def _utc(value):
    if value.tzinfo is None:
        raise ValueError("timezone_required")
    return value.astimezone(timezone.utc)


def cached_team_statistics(database_path, client, league_id, season, team_id,
                           cutoff, clock=lambda: datetime.now(timezone.utc)):
    from datetime import date, timedelta
    day = date.fromisoformat(cutoff)
    now = _utc(clock())
    if day >= now.date():
        raise ValueError("cutoff_must_be_before_today")
    key = (int(league_id), int(season), int(team_id), day.isoformat())
    with sqlite3.connect(database_path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS team_statistics_cache (
            league_id INTEGER NOT NULL, season INTEGER NOT NULL,
            team_id INTEGER NOT NULL, cutoff TEXT NOT NULL,
            captured_at_utc TEXT NOT NULL, payload_json TEXT NOT NULL,
            PRIMARY KEY (league_id, season, team_id, cutoff))""")
        row = db.execute("""SELECT captured_at_utc, payload_json FROM team_statistics_cache
            WHERE league_id=? AND season=? AND team_id=? AND cutoff=?""", key).fetchone()
    if row and _utc(datetime.fromisoformat(row[0])) <= now:
        return json.loads(row[1]), row[0], True
    response = client.team_statistics(*key)
    captured = _utc(clock())
    if captured < now:
        raise ValueError("clock_moved_backwards")
    if not isinstance(response.get("response"), dict):
        raise ValueError("team_statistics_unavailable_for_competition")
    stamp = captured.isoformat()
    with sqlite3.connect(database_path) as db:
        db.execute("""INSERT OR IGNORE INTO team_statistics_cache
            VALUES (?, ?, ?, ?, ?, ?)""", (*key, stamp, json.dumps(response, sort_keys=True)))
        row = db.execute("""SELECT captured_at_utc, payload_json FROM team_statistics_cache
            WHERE league_id=? AND season=? AND team_id=? AND cutoff=?""", key).fetchone()
    if _utc(datetime.fromisoformat(row[0])) > captured:
        raise ValueError("cache_capture_in_future")
    return json.loads(row[1]), row[0], False
