import json
import sqlite3

import pytest

from audit.report import build_report
from database.storage import initialize


def test_empty_audit_has_no_claimed_accuracy(tmp_path):
    db_path = str(tmp_path / "empty.db")
    initialize(db_path)
    report = build_report(db_path)
    assert report["eligible_forecasts"] == 0
    assert report["metrics"] is None


def test_prediction_rows_are_immutable(tmp_path):
    db_path = str(tmp_path / "immutable.db")
    initialize(db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("""INSERT INTO fixtures
        VALUES ('f1','League','Home','Away','2099-01-01T00:00:00Z',
        'Source','https://example.com/f','2098-12-31T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots
        VALUES ('s1','f1','2098-12-31T00:00:00Z','Source','https://example.com/s','{}','hash')""")
        db.execute("""INSERT INTO predictions
        VALUES ('p1','f1','s1','2098-12-31T01:00:00Z','test',1.0,1.0,'{}','active')""")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE predictions SET model_version='changed' WHERE id='p1'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM predictions WHERE id='p1'")


def test_source_snapshots_are_immutable(tmp_path):
    db_path = str(tmp_path / "snapshot.db")
    initialize(db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("""INSERT INTO fixtures
        VALUES ('f2','League','Home','Away','2099-01-01T00:00:00Z',
        'Source','https://example.com/f','2098-12-31T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots
        VALUES ('s2','f2','2098-12-31T00:00:00Z','Source','https://example.com/s','{}','hash')""")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE data_snapshots SET payload_json='changed' WHERE id='s2'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM data_snapshots WHERE id='s2'")



def test_recorded_outcomes_are_immutable(tmp_path):
    db_path = str(tmp_path / "outcome-immutable.db")
    initialize(db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("""INSERT INTO fixtures VALUES
        ('f3','League','Home','Away','2099-01-01T00:00:00Z','Source',
         'https://example.com/f','2098-12-31T00:00:00Z','verified')""")
        db.execute("""INSERT INTO outcomes VALUES
        ('f3','2099-01-02T00:00:00Z',1,0,'Official','https://example.com/result')""")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE outcomes SET home_goals=9 WHERE fixture_id='f3'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM outcomes WHERE fixture_id='f3'")
