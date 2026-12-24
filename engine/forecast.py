"""Create reproducible forecasts from verified pre-match snapshots."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from engine.poisson import match_probabilities


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def create_forecast(
    database_path: str,
    fixture_id: str,
    snapshot_payload: dict,
    source_name: str,
    source_url: str,
    captured_at_utc: str,
    home_lambda: float,
    away_lambda: float,
    model_version: str = "independent-poisson-adaptive-tail-0.2.0",
) -> dict:
    """Persist snapshot and forecast only when both precede kickoff."""
    captured = datetime.fromisoformat(captured_at_utc.replace("Z", "+00:00"))
    created = datetime.now(timezone.utc)
    payload_text = json.dumps(snapshot_payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(payload_text.encode("utf-8")).hexdigest()

    try:
        source = urlsplit(source_url)
        valid_source_url = source.scheme == "https" and bool(source.hostname)
    except (TypeError, ValueError):
        valid_source_url = False
    if not isinstance(source_name, str) or not source_name.strip() or not valid_source_url:
        raise ValueError("source_provenance_required")
    if not isinstance(model_version, str) or not model_version.strip():
        raise ValueError("model_version_required")

    with sqlite3.connect(database_path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        fixture = db.execute(
            "SELECT kickoff_utc, verification_status FROM fixtures WHERE id = ?",
            (fixture_id,),
        ).fetchone()
        if fixture is None:
            raise ValueError("unknown_fixture")
        kickoff = datetime.fromisoformat(fixture[0].replace("Z", "+00:00"))
        if fixture[1] != "verified":
            raise ValueError("fixture_not_verified")
        if captured.tzinfo is None or created.tzinfo is None or kickoff.tzinfo is None:
            raise ValueError("all timestamps must include timezone information")
        if captured >= kickoff or created >= kickoff:
            raise ValueError("snapshot_and_forecast_must_precede_kickoff")
        if captured > created:
            raise ValueError("snapshot_cannot_be_from_the_future")

        snapshot_id = str(uuid.uuid4())
        prediction_id = str(uuid.uuid4())
        probabilities = match_probabilities(home_lambda, away_lambda)
        db.execute(
            """INSERT INTO data_snapshots
            (id, fixture_id, captured_at_utc, source_name, source_url, payload_json, content_sha256)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (snapshot_id, fixture_id, captured_at_utc, source_name, source_url, payload_text, digest),
        )
        db.execute(
            """INSERT INTO predictions
            (id, fixture_id, snapshot_id, created_at_utc, model_version,
             home_lambda, away_lambda, probabilities_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (prediction_id, fixture_id, snapshot_id,
             created.isoformat().replace("+00:00", "Z"), model_version,
             home_lambda, away_lambda, json.dumps(probabilities, sort_keys=True)),
        )
        db.commit()

    return {"prediction_id": prediction_id, "snapshot_id": snapshot_id,
            "created_at_utc": created.isoformat().replace("+00:00", "Z"),
            "probabilities": probabilities}
