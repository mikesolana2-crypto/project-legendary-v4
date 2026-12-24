"""Persistent UTC-day quota and cross-process request pacing for API-Football."""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path


MINIMUM_REQUEST_INTERVAL_SECONDS = 6.2


class RequestBudgetError(RuntimeError):
    """Raised when the local provider request allowance cannot be reserved."""


class DailyRequestBudget:
    def __init__(self, database_path: str, daily_limit: int = 100, clock=None, sleeper=None):
        if type(daily_limit) is not int or not 1 <= daily_limit <= 100:
            raise ValueError("daily_limit_must_be_between_1_and_100")
        self.database_path = database_path
        self.daily_limit = daily_limit
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.sleeper = sleeper or time.sleep

    def reserve(self) -> int:
        """Reserve one request and enforce spacing across all app processes.

        Failed network attempts count conservatively. A global timestamp is
        stored in SQLite so separate CLI commands and workers cannot each
        independently exceed the provider's 10-requests/minute allowance.
        """
        while True:
            now = self.clock()
            if now.tzinfo is None or now.utcoffset() is None:
                raise RequestBudgetError("UTC-aware clock required for API request accounting")
            now = now.astimezone(timezone.utc)
            day = now.date().isoformat()
            stamp = now.isoformat().replace("+00:00", "Z")
            try:
                with sqlite3.connect(self.database_path, timeout=30) as db:
                    db.execute("PRAGMA busy_timeout = 30000")
                    db.execute("""CREATE TABLE IF NOT EXISTS api_request_usage (
                        request_date_utc TEXT PRIMARY KEY,
                        request_count INTEGER NOT NULL CHECK (request_count >= 0),
                        updated_at_utc TEXT NOT NULL
                    )""")
                    db.execute("""CREATE TABLE IF NOT EXISTS api_request_rate_state (
                        id INTEGER PRIMARY KEY CHECK (id = 1),
                        last_request_at_utc TEXT
                    )""")
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute(
                        "SELECT request_count FROM api_request_usage WHERE request_date_utc=?",
                        (day,),
                    ).fetchone()
                    current = row[0] if row else 0
                    if current >= self.daily_limit:
                        db.rollback()
                        raise RequestBudgetError(
                            f"API-Football daily request limit reached ({self.daily_limit}/day); "
                            "no request was sent. The counter resets at 00:00 UTC."
                        )

                    last = db.execute(
                        "SELECT last_request_at_utc FROM api_request_rate_state WHERE id=1"
                    ).fetchone()
                    if last and last[0]:
                        try:
                            previous = datetime.fromisoformat(last[0].replace("Z", "+00:00"))
                        except (TypeError, ValueError) as exc:
                            db.rollback()
                            raise RequestBudgetError(
                                "Invalid stored API request timestamp; refusing request."
                            ) from exc
                        if previous.tzinfo is None or previous.utcoffset() is None:
                            db.rollback()
                            raise RequestBudgetError("Invalid stored API request timestamp; refusing request.")
                        elapsed = (now - previous.astimezone(timezone.utc)).total_seconds()
                        if elapsed < 0:
                            db.rollback()
                            raise RequestBudgetError(
                                "System clock moved backwards relative to the last provider request; "
                                "refusing to send until UTC time is corrected."
                            )
                        wait = MINIMUM_REQUEST_INTERVAL_SECONDS - elapsed
                        if wait > 0:
                            db.rollback()
                            self.sleeper(wait)
                            continue

                    reserved = current + 1
                    db.execute(
                        """INSERT INTO api_request_usage
                           (request_date_utc, request_count, updated_at_utc)
                           VALUES (?, ?, ?)
                           ON CONFLICT(request_date_utc) DO UPDATE SET
                             request_count=excluded.request_count,
                             updated_at_utc=excluded.updated_at_utc""",
                        (day, reserved, stamp),
                    )
                    db.execute(
                        """INSERT INTO api_request_rate_state (id, last_request_at_utc)
                           VALUES (1, ?)
                           ON CONFLICT(id) DO UPDATE SET
                             last_request_at_utc=excluded.last_request_at_utc""",
                        (stamp,),
                    )
                    db.commit()
                    return reserved
            except RequestBudgetError:
                raise
            except sqlite3.Error as exc:
                raise RequestBudgetError(
                    "Could not verify the local API request budget; refusing to send request."
                ) from exc

    def usage(self) -> dict:
        """Read the current UTC-day counter without creating or changing data."""
        now = self.clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise RequestBudgetError("UTC-aware clock required for API request accounting")
        now = now.astimezone(timezone.utc)
        day = now.date().isoformat()
        used = 0
        path = Path(self.database_path)
        if path.exists():
            try:
                database_uri = path.resolve().as_uri() + "?mode=ro"
                with sqlite3.connect(database_uri, uri=True) as db:
                    table = db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='api_request_usage'"
                    ).fetchone()
                    if table:
                        row = db.execute(
                            "SELECT request_count FROM api_request_usage WHERE request_date_utc=?",
                            (day,),
                        ).fetchone()
                        used = row[0] if row else 0
            except sqlite3.Error as exc:
                raise RequestBudgetError("Could not read API request usage.") from exc
        return {
            "date_utc": day,
            "requests_used": used,
            "daily_limit": self.daily_limit,
            "requests_remaining": max(0, self.daily_limit - used),
            "resets_at_utc": (now.replace(hour=0, minute=0, second=0, microsecond=0)
                              + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        }
