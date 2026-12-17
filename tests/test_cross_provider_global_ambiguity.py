import sqlite3

from audit.cross_provider import build_cross_provider_report


def test_cross_provider_marks_shared_candidate_as_ambiguous(tmp_path):
    core, staging = tmp_path / "core.db", tmp_path / "staging.db"
    with sqlite3.connect(core) as db:
        db.executescript("""
            CREATE TABLE fixtures (
                id TEXT PRIMARY KEY, competition TEXT, home_team TEXT, away_team TEXT,
                kickoff_utc TEXT, source_name TEXT, source_url TEXT,
                retrieved_at_utc TEXT, verification_status TEXT
            );
            CREATE TABLE data_snapshots (
                id TEXT PRIMARY KEY, fixture_id TEXT, captured_at_utc TEXT,
                source_name TEXT, source_url TEXT, payload_json TEXT, content_sha256 TEXT
            );
        """)
        for fixture_id in ("api-1", "api-2"):
            db.execute(
                "INSERT INTO fixtures VALUES (?,?,?,?,?,?,?,?,?)",
                (fixture_id, "Premyer Liqa", "Qarabag", "Kapaz",
                 "2026-12-17T14:30:00Z", "API-Football",
                 "https://provider.example", "2026-12-17T09:00:00Z", "unverified"),
            )
    with sqlite3.connect(staging) as db:
        db.execute("""CREATE TABLE openfoot_snapshots (
            snapshot_id TEXT, staged_at_utc TEXT, competition_id TEXT, season TEXT,
            request_descriptor TEXT, response_sha256 TEXT, source_metadata_json TEXT,
            validation_json TEXT, raw_payload_json TEXT
        )""")
        match = {
            "id": "open-1", "competitionId": "comp_premier_league_aze",
            "kickoffAt": "2026-12-17T14:30:00Z", "status": "scheduled",
            "homeTeam": {"id": "home", "name": "Qarabağ FK"},
            "awayTeam": {"id": "away", "name": "FC Kapaz"},
            "score": None,
        }
        import json
        db.execute(
            "INSERT INTO openfoot_snapshots VALUES (?,?,?,?,?,?,?,?,?)",
            ("stage-1", "2026-12-17T12:00:00Z", "comp_premier_league_aze",
             "2026/27", "{}", "hash", "{}", "{}", json.dumps({"data": [match]})),
        )

    report = build_cross_provider_report(core, staging)

    assert report["summary"]["matched"] == 0
    assert report["summary"]["ambiguous"] == 2
    assert report["summary"]["unmatched_api"] == 0
    assert [row["match_status"] for row in report["matches"]] == ["ambiguous", "ambiguous"]
