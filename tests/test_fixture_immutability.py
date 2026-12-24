import sqlite3

import pytest

from database.storage import initialize


def _fixture(db, fixture_id="fx"):
    db.execute(
        """INSERT INTO fixtures
           (id, competition, home_team, away_team, kickoff_utc, source_name,
            source_url, retrieved_at_utc, verification_status)
           VALUES (?, 'League', 'Home', 'Away', '2099-01-01T15:00:00Z',
                   'Provider', 'https://provider.example/fx',
                   '2098-12-31T12:00:00Z', 'verified')""",
        (fixture_id,),
    )


def _prediction(db, fixture_id="fx"):
    db.execute(
        """INSERT INTO data_snapshots
           (id, fixture_id, captured_at_utc, source_name, source_url,
            payload_json, content_sha256)
           VALUES ('snap', ?, '2098-12-31T12:00:00Z', 'Provider',
                   'https://provider.example/stats', '{}', 'hash')""",
        (fixture_id,),
    )
    db.execute(
        """INSERT INTO predictions
           (id, fixture_id, snapshot_id, created_at_utc, model_version,
            home_lambda, away_lambda, probabilities_json)
           VALUES ('pred', ?, 'snap', '2098-12-31T12:01:00Z',
                   'test-model', 1.2, 0.8, '{}')""",
        (fixture_id,),
    )


def test_fixture_identity_and_provider_provenance_are_locked_after_forecast(tmp_path):
    path = str(tmp_path / "immutable-fixture.db")
    initialize(path)
    with sqlite3.connect(path) as db:
        _fixture(db)
        _prediction(db)
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE fixtures SET home_team='Changed' WHERE id='fx'")
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE fixtures SET source_url='https://changed.example' WHERE id='fx'")


def test_verified_fixture_cannot_be_downgraded_after_forecast(tmp_path):
    path = str(tmp_path / "no-downgrade.db")
    initialize(path)
    with sqlite3.connect(path) as db:
        _fixture(db)
        _prediction(db)
        with pytest.raises(sqlite3.IntegrityError, match="cannot be downgraded"):
            db.execute("UPDATE fixtures SET verification_status='unverified' WHERE id='fx'")


def test_fixture_identity_remains_editable_before_research_records(tmp_path):
    path = str(tmp_path / "pre-research.db")
    initialize(path)
    with sqlite3.connect(path) as db:
        _fixture(db)
        db.execute("UPDATE fixtures SET source_name='Corrected Provider' WHERE id='fx'")
        assert db.execute("SELECT source_name FROM fixtures WHERE id='fx'").fetchone()[0] == "Corrected Provider"


def test_replace_cannot_rewrite_append_only_research_records(tmp_path):
    path = str(tmp_path / "no-replace.db")
    initialize(path)
    with sqlite3.connect(path) as db:
        _fixture(db)
        _prediction(db)
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(
                """INSERT OR REPLACE INTO data_snapshots
                   (id, fixture_id, captured_at_utc, source_name, source_url,
                    payload_json, content_sha256)
                   VALUES ('snap', 'fx', '2098-12-31T12:02:00Z', 'Changed',
                           'https://changed.example', '{}', 'changed')"""
            )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(
                """INSERT OR REPLACE INTO predictions
                   (id, fixture_id, snapshot_id, created_at_utc, model_version,
                    home_lambda, away_lambda, probabilities_json)
                   VALUES ('pred', 'fx', 'snap', '2098-12-31T12:03:00Z',
                           'changed-model', 2.0, 2.0, '{}')"""
            )
        db.execute(
            """INSERT INTO outcomes
               (fixture_id, recorded_at_utc, home_goals, away_goals, source_name, source_url)
               VALUES ('fx', '2099-01-01T17:00:00Z', 1, 0, 'Official',
                       'https://official.example/result')"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(
                """INSERT OR REPLACE INTO outcomes
                   (fixture_id, recorded_at_utc, home_goals, away_goals, source_name, source_url)
                   VALUES ('fx', '2099-01-01T18:00:00Z', 9, 9, 'Changed',
                           'https://changed.example/result')"""
            )
        db.execute(
            """INSERT INTO fixture_verifications
               (verification_id, fixture_id, source_name, source_url, verified_at_utc, method, notes)
               VALUES ('verification-1', 'fx', 'Official',
                       'https://official.example/fx', '2098-12-31T13:00:00Z', 'manual', 'checked')"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(
                """INSERT OR REPLACE INTO fixture_verifications
                   (verification_id, fixture_id, source_name, source_url, verified_at_utc, method, notes)
                   VALUES ('verification-1', 'fx', 'Changed',
                           'https://changed.example/fx', '2098-12-31T14:00:00Z', 'manual', 'rewritten')"""
            )
