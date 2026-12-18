import json
import sqlite3

import pytest

from providers.openfoot import OpenFootError
from providers.stage_openfoot import fetch_all_pages, stage_pages, stage_payload, validate_snapshot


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



def test_fetch_all_pages_follows_cursors_and_stops_at_last_page():
    first = good_payload()
    first["meta"]["total_count"] = 2
    first["meta"]["pagination"] = {"next_cursor": "cursor-2"}
    second = good_payload()
    second["data"][0]["id"] = "match-2"
    second["meta"]["total_count"] = 2
    second["meta"]["pagination"] = {"next_cursor": None}

    class FakeClient:
        def __init__(self):
            self.calls = []

        def matches(self, competition, season):
            self.calls.append(("first", competition, season))
            return first

        def get(self, endpoint, params):
            self.calls.append((endpoint, params))
            return second

    client = FakeClient()
    pages = fetch_all_pages(client, "comp_premier_league_aze", "2026/27")

    assert len(pages) == 2
    assert pages[0][0] is None
    assert pages[1][0] == "cursor-2"
    assert client.calls[1][1]["cursor"] == "cursor-2"


def test_fetch_all_pages_rejects_repeated_cursor():
    payload = good_payload()
    payload["meta"]["pagination"] = {"next_cursor": "same-cursor"}

    class RepeatingClient:
        def matches(self, competition, season):
            return payload

        def get(self, endpoint, params):
            return payload

    with pytest.raises(OpenFootError, match="cursor repeated"):
        fetch_all_pages(RepeatingClient(), "comp_premier_league_aze", "2026/27")



def test_fetch_all_pages_rejects_non_string_cursor():
    payload = good_payload()
    payload["meta"]["pagination"] = {"next_cursor": 123}

    class InvalidCursorClient:
        def matches(self, competition, season):
            return payload

    with pytest.raises(OpenFootError, match="cursor repeated or was invalid"):
        fetch_all_pages(InvalidCursorClient(), "comp_premier_league_aze", "2026/27")



def test_multi_page_staging_is_atomic_when_a_page_insert_fails(tmp_path):
    staging = tmp_path / "openfoot-staging.sqlite3"
    from providers.stage_openfoot import initialize_staging_db

    initialize_staging_db(staging)
    with sqlite3.connect(staging) as db:
        db.execute("""
            CREATE TRIGGER reject_second_page
            BEFORE INSERT ON openfoot_snapshots
            WHEN NEW.request_descriptor LIKE '%"page":2%'
            BEGIN
                SELECT RAISE(ABORT, 'forced second-page failure');
            END
        """)

    second = good_payload()
    second["data"][0]["id"] = "match-2"
    pages = [(None, good_payload()), ("cursor-2", second)]

    with pytest.raises(sqlite3.IntegrityError, match="forced second-page failure"):
        stage_pages(pages, "comp_premier_league_aze", "2026/27", staging)

    with sqlite3.connect(staging) as db:
        count = db.execute("SELECT COUNT(*) FROM openfoot_snapshots").fetchone()[0]
    assert count == 0


def test_multi_page_staging_preserves_each_page_cursor_and_number(tmp_path):
    staging = tmp_path / "openfoot-staging.sqlite3"
    second = good_payload()
    second["data"][0]["id"] = "match-2"

    reports = stage_pages(
        [(None, good_payload()), ("cursor-2", second)],
        "comp_premier_league_aze",
        "2026/27",
        staging,
    )

    assert len(reports) == 2
    with sqlite3.connect(staging) as db:
        descriptors = [
            json.loads(row[0])
            for row in db.execute(
                "SELECT request_descriptor FROM openfoot_snapshots ORDER BY rowid"
            )
        ]
    assert [item["page"] for item in descriptors] == [1, 2]
    assert [item["cursor"] for item in descriptors] == [None, "cursor-2"]



def test_single_page_staging_preserves_explicit_page_number(tmp_path):
    staging = tmp_path / "openfoot-staging.sqlite3"
    stage_payload(
        good_payload(),
        "comp_premier_league_aze",
        "2026/27",
        staging,
        page_number=4,
        request_cursor="cursor-4",
    )
    with sqlite3.connect(staging) as db:
        descriptor = db.execute(
            "SELECT request_descriptor FROM openfoot_snapshots"
        ).fetchone()[0]
    assert json.loads(descriptor) == {
        "method": "GET",
        "endpoint": "/v1/matches",
        "competition": "comp_premier_league_aze",
        "season": "2026/27",
        "page": 4,
        "cursor": "cursor-4",
    }
