from datetime import datetime, timezone
import sqlite3

import pytest

from database.storage import initialize
from engine.forecast import create_forecast


def verified_db(path):
    initialize(str(path))
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures
            (id, competition, home_team, away_team, kickoff_utc, source_name,
             source_url, retrieved_at_utc, verification_status)
            VALUES ('fx','League','Home','Away','2099-01-01T20:00:00Z',
                    'Official','https://example.com/fx','2098-12-31T10:00:00Z','verified')""")
    return str(path)


@pytest.mark.parametrize("source_name,source_url", [
    ("Official", "https://"),
    ("Official", "https:///missing-host"),
    ("Official", "http://example.com"),
    ("  ", "https://example.com"),
    (None, "https://example.com"),
])
def test_rejects_invalid_source_provenance(tmp_path, source_name, source_url):
    path = verified_db(tmp_path / "test.db")
    with pytest.raises(ValueError, match="source_provenance_required"):
        create_forecast(path, "fx", {}, source_name, source_url,
                        datetime.now(timezone.utc).isoformat(), 1.2, 0.8)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM data_snapshots").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 0


def test_rejects_blank_model_version(tmp_path):
    path = verified_db(tmp_path / "test.db")
    with pytest.raises(ValueError, match="model_version_required"):
        create_forecast(path, "fx", {}, "Official", "https://example.com/data",
                        datetime.now(timezone.utc).isoformat(), 1.2, 0.8, " ")
