import json
import sqlite3

import pytest

from providers.stage_openfoot import stage_payload, validate_snapshot


def good_payload():
    return {
        "data": [{
            "id": "match-1",
            "competitionId": "comp_premier_league_aze",
            "kickoffAt": "2026-08-14T15:30:00Z",
            "status": "finished",
            "homeTeam": {"id": "team-a", "name": "Team A"},
            "awayTeam": {"id": "team-b", "name": "Team B"},
            "score": {"home": 1, "away": 0},
        }],
        "meta": {"sources": [{"name": "provider-source"}], "licence": "example"},
    }


def test_stage_writes_raw_snapshot_to_separate_database(tmp_path):
    staging = tmp_path / "openfoot-staging.sqlite3"
    report = stage_payload(good_payload(), "comp_premier_league_aze", "2026/27", staging)
    assert report["status"] == "READY_FOR_MANUAL_REVIEW"
    assert report["core_database_modified"] is False
    assert report["forecasts_created"] == 0
    with sqlite3.connect(staging) as db:
        row = db.execute(
            "SELECT response_sha256, source_metadata_json, raw_payload_json FROM openfoot_snapshots"
        ).fetchone()
    assert len(row[0]) == 64
    assert json.loads(row[1])["licence"] == "example"
    assert json.loads(row[2])["data"][0]["id"] == "match-1"


def test_invalid_timestamp_or_competition_is_held_for_review():
    payload = good_payload()
    payload["data"][0]["kickoffAt"] = "2026-08-14T15:30:00"
    result = validate_snapshot(payload, "different-competition")
    reasons = {item["reason"] for item in result["invalid_records"]}
    assert "invalid_or_timezone_naive_kickoff" in reasons
    assert "competition_id_mismatch" in reasons
    assert result["status"] == "REVIEW_REQUIRED"


def test_finished_match_without_valid_score_is_held():
    payload = good_payload()
    payload["data"][0]["score"] = {"home": True, "away": 0}
    result = validate_snapshot(payload, "comp_premier_league_aze")
    assert any(item["reason"] == "finished_match_missing_valid_score" for item in result["invalid_records"])
    assert result["status"] == "REVIEW_REQUIRED"


def test_staged_snapshots_are_append_only(tmp_path):
    staging = tmp_path / "openfoot-staging.sqlite3"
    stage_payload(good_payload(), "comp_premier_league_aze", "2026/27", staging)
    with sqlite3.connect(staging) as db:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("DELETE FROM openfoot_snapshots")
