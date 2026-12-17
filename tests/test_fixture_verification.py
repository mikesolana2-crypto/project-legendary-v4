import sqlite3
import pytest
from database.storage import dashboard_data, initialize
from providers.verify_fixture import verify


def _fixture(path):
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
            ('fixture-1','Test League','Alpha FC','Beta FC','2027-01-01T15:00:00Z',
             'API-Football','https://provider.example/fixtures/1',
             '2026-12-17T10:00:00Z','unverified')""")


def test_manual_verification_preserves_provider_provenance(tmp_path):
    path = str(tmp_path / "verification.db")
    initialize(path)
    _fixture(path)
    result = verify(path, "fixture-1", "Official League",
                    "https://league.example/match/1", "Teams and kickoff checked")
    with sqlite3.connect(path) as db:
        fixture = db.execute(
            "SELECT source_name, source_url, verification_status FROM fixtures"
        ).fetchone()
        evidence = db.execute(
            "SELECT source_name, source_url, verified_at_utc, method, notes "
            "FROM fixture_verifications"
        ).fetchone()
    assert fixture == ("API-Football", "https://provider.example/fixtures/1", "verified")
    assert evidence[0:2] == ("Official League", "https://league.example/match/1")
    assert evidence[2].endswith("Z")
    assert evidence[3:] == ("manual", "Teams and kickoff checked")
    assert result["verification_id"]


def test_verification_evidence_is_immutable(tmp_path):
    path = str(tmp_path / "immutable.db")
    initialize(path)
    _fixture(path)
    verify(path, "fixture-1", "Official League", "https://league.example/match/1")
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE fixture_verifications SET notes='changed'")
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("DELETE FROM fixture_verifications")


def test_fixture_cannot_be_promoted_without_evidence(tmp_path):
    path = str(tmp_path / "guard.db")
    initialize(path)
    _fixture(path)
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="evidence is required"):
            db.execute("UPDATE fixtures SET verification_status='verified'")


def test_duplicate_manual_verification_is_rejected(tmp_path):
    path = str(tmp_path / "duplicate.db")
    initialize(path)
    _fixture(path)
    verify(path, "fixture-1", "Official League", "https://league.example/match/1")
    with pytest.raises(ValueError, match="already_verified"):
        verify(path, "fixture-1", "Official League", "https://league.example/match/1")


def test_dashboard_exposes_separate_verification_evidence(tmp_path):
    path = str(tmp_path / "dashboard.db")
    initialize(path)
    _fixture(path)
    verify(path, "fixture-1", "Official League", "https://league.example/match/1")
    row = dashboard_data(path)["fixtures"][0]
    assert row["source_name"] == "API-Football"
    assert row["verification_source_name"] == "Official League"
    assert row["verification_source_url"] == "https://league.example/match/1"


def test_invalid_evidence_url_is_rejected(tmp_path):
    path = str(tmp_path / "invalid.db")
    initialize(path)
    _fixture(path)
    with pytest.raises(ValueError, match="HTTPS"):
        verify(path, "fixture-1", "Official League", "http://league.example/match/1")
