import sqlite3

import pytest

from database.storage import initialize


def _database(tmp_path):
    path = str(tmp_path / "provider-metadata.db")
    initialize(path)
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures
               (id, competition, home_team, away_team, kickoff_utc, source_name,
                source_url, retrieved_at_utc, verification_status)
               VALUES ('fx', 'League', 'Home', 'Away', '2099-01-01T15:00:00Z',
                       'API-Football', 'https://provider.example/fx',
                       '2098-12-31T12:00:00Z', 'unverified')"""
        )
        db.execute(
            """INSERT INTO provider_fixture_metadata
               (fixture_id, league_id, season, home_team_id, away_team_id)
               VALUES ('fx', 39, 2026, 10, 20)"""
        )
    return path


def test_provider_fixture_metadata_is_immutable(tmp_path):
    path = _database(tmp_path)
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE provider_fixture_metadata SET league_id=40 WHERE fixture_id='fx'")
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("DELETE FROM provider_fixture_metadata WHERE fixture_id='fx'")


@pytest.mark.parametrize("values", [
    (0, 2026, 10, 20),
    (39, 1800, 10, 20),
    (39, 2026, 0, 20),
    (39, 2026, 10, 10),
])
def test_invalid_provider_fixture_metadata_is_rejected(tmp_path, values):
    path = str(tmp_path / "invalid-provider-metadata.db")
    initialize(path)
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures
               (id, competition, home_team, away_team, kickoff_utc, source_name,
                source_url, retrieved_at_utc, verification_status)
               VALUES ('fx', 'League', 'Home', 'Away', '2099-01-01T15:00:00Z',
                       'API-Football', 'https://provider.example/fx',
                       '2098-12-31T12:00:00Z', 'unverified')"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="invalid provider fixture metadata"):
            db.execute(
                """INSERT INTO provider_fixture_metadata
                   (fixture_id, league_id, season, home_team_id, away_team_id)
                   VALUES ('fx', ?, ?, ?, ?)""",
                values,
            )


def test_replace_cannot_rewrite_provider_fixture_metadata(tmp_path):
    path = _database(tmp_path)
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(
                """INSERT OR REPLACE INTO provider_fixture_metadata
                   (fixture_id, league_id, season, home_team_id, away_team_id)
                   VALUES ('fx', 40, 2027, 11, 21)"""
            )
