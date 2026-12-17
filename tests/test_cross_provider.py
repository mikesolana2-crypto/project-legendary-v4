import json
import sqlite3

from audit.cross_provider import build_cross_provider_report


def _core(path, api_name="Qarabag", api_kickoff="2026-12-17T14:30:00Z"):
    with sqlite3.connect(path) as db:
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
        db.execute("INSERT INTO fixtures VALUES (?,?,?,?,?,?,?,?,?)",
                   ("api-1", "Premyer Liqa", api_name, "Kapaz", api_kickoff,
                    "API-Football", "https://provider.example", "2026-12-17T09:00:00Z", "unverified"))
        payload = {"response": [{
            "fixture": {"status": {"short": "NS"}},
            "teams": {"home": {"name": api_name}, "away": {"name": "Kapaz"}},
            "goals": {"home": None, "away": None},
        }]}
        db.execute("INSERT INTO data_snapshots VALUES (?,?,?,?,?,?,?)",
                   ("snap-1", "api-1", "2026-12-17T09:00:00Z", "API-Football",
                    "https://provider.example", json.dumps(payload), "hash"))


def _staging(path, status="scheduled", score=None):
    match = {
        "id": "open-1", "competitionId": "comp_premier_league_aze",
        "kickoffAt": "2026-12-17T14:30:00.000Z", "status": status,
        "homeTeam": {"id": "home", "name": "Qarabağ FK"},
        "awayTeam": {"id": "away", "name": "FC Kapaz"}, "score": score,
    }
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE openfoot_snapshots (
            snapshot_id TEXT, staged_at_utc TEXT, competition_id TEXT, season TEXT,
            request_descriptor TEXT, response_sha256 TEXT, source_metadata_json TEXT,
            validation_json TEXT, raw_payload_json TEXT
        )""")
        db.execute("INSERT INTO openfoot_snapshots VALUES (?,?,?,?,?,?,?,?,?)",
                   ("stage-1", "2026-12-17T12:00:00Z", "comp_premier_league_aze", "2026/27",
                    "{}", "hash", "{}", "{}", json.dumps({"data": [match]})))


def test_cross_provider_matches_accent_and_club_suffix_variants(tmp_path):
    core, staging = tmp_path / "core.db", tmp_path / "staging.db"
    _core(core)
    _staging(staging)
    report = build_cross_provider_report(core, staging)
    assert report["available"] is True
    assert report["summary"]["matched"] == 1
    assert report["matches"][0]["match_status"] == "matched"
    assert report["matches"][0]["status_comparison"] == "same"
    assert report["matches"][0]["verification_status"] == "not_changed"


def test_cross_provider_does_not_match_different_kickoff(tmp_path):
    core, staging = tmp_path / "core.db", tmp_path / "staging.db"
    _core(core, api_kickoff="2026-12-17T18:00:00Z")
    _staging(staging)
    report = build_cross_provider_report(core, staging)
    assert report["summary"]["matched"] == 0
    assert report["summary"]["unmatched_api"] == 1


def test_cross_provider_compares_final_scores_only_when_both_finished(tmp_path):
    core, staging = tmp_path / "core.db", tmp_path / "staging.db"
    _core(core)
    _staging(staging, status="finished", score={"home": 2, "away": 1})
    with sqlite3.connect(core) as db:
        db.execute("UPDATE data_snapshots SET payload_json=? WHERE id='snap-1'", (
            json.dumps({"response": [{
                "fixture": {"status": {"short": "FT"}},
                "teams": {"home": {"name": "Qarabag"}, "away": {"name": "Kapaz"}},
                "goals": {"home": 2, "away": 1},
            }]}),
        ))
    report = build_cross_provider_report(core, staging)
    assert report["summary"]["result_agreements"] == 1
    assert report["matches"][0]["result_comparison"] == "agree"


def test_cross_provider_missing_database_is_reported_without_error(tmp_path):
    report = build_cross_provider_report(tmp_path / "missing-core.db", tmp_path / "missing-stage.db")
    assert report["available"] is False
    assert report["status"] == "STAGING_OR_CORE_DATABASE_NOT_FOUND"


def test_provider_finished_status_aliases_are_equivalent(tmp_path):
    core, staging = tmp_path / "core.db", tmp_path / "staging.db"
    _core(core)
    _staging(staging, status="finished", score={"home": 2, "away": 1})
    with sqlite3.connect(core) as db:
        db.execute("UPDATE data_snapshots SET payload_json=? WHERE id='snap-1'", (
            json.dumps({"response": [{
                "fixture": {"status": {"short": "FT"}},
                "teams": {"home": {"name": "Qarabag"}, "away": {"name": "Kapaz"}},
                "goals": {"home": 2, "away": 1},
            }]}),
        ))
    report = build_cross_provider_report(core, staging)
    assert report["matches"][0]["status_comparison"] == "same"
    assert report["matches"][0]["result_comparison"] == "agree"


def test_openfoot_fixture_is_not_matched_twice(tmp_path):
    core, staging = tmp_path / "core.db", tmp_path / "staging.db"
    _core(core)
    with sqlite3.connect(core) as db:
        db.execute("INSERT INTO fixtures VALUES (?,?,?,?,?,?,?,?,?)",
                   ("api-2", "Premyer Liqa", "Qarabag", "Kapaz",
                    "2026-12-17T14:30:00Z", "API-Football", "https://provider.example",
                    "2026-12-17T09:00:00Z", "unverified"))
    _staging(staging)
    report = build_cross_provider_report(core, staging)
    assert report["summary"]["matched"] == 0
    assert report["summary"]["unmatched_api"] == 0
    assert report["summary"]["ambiguous"] == 2
    assert report["summary"]["unmatched_openfoot"] == 1


def test_one_api_fixture_with_multiple_openfoot_candidates_is_ambiguous(tmp_path):
    core, staging = tmp_path / "core.db", tmp_path / "staging.db"
    _core(core)
    _staging(staging)
    with sqlite3.connect(staging) as db:
        match = {
            "id": "open-2", "competitionId": "comp_premier_league_aze",
            "kickoffAt": "2026-12-17T14:31:00Z", "status": "scheduled",
            "homeTeam": {"id": "home", "name": "Qarabağ FK"},
            "awayTeam": {"id": "away", "name": "FC Kapaz"}, "score": None,
        }
        db.execute(
            "INSERT INTO openfoot_snapshots VALUES (?,?,?,?,?,?,?,?,?)",
            ("stage-2", "2026-12-17T12:01:00Z", "comp_premier_league_aze",
             "2026/27", "{}", "hash-2", "{}", "{}",
             json.dumps({"data": [match]})),
        )
    report = build_cross_provider_report(core, staging)
    assert report["summary"]["matched"] == 0
    assert report["summary"]["ambiguous"] == 1
    assert report["matches"][0]["openfoot_candidates"] == 2
    assert report["summary"]["unmatched_openfoot"] == 2
