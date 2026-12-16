import json
import sqlite3

import pytest

from audit.report import build_report
from database.storage import initialize


def test_audit_scores_only_forecasts_created_before_kickoff(tmp_path):
    path = str(tmp_path / "audit.db")
    initialize(path)
    probabilities = {
        "home_win": 0.6, "draw": 0.25, "away_win": 0.15,
        "over_2_5": 0.55, "btts_yes": 0.5,
    }
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
        ('f','League','Home','Away','2099-01-02T00:00:00Z','Official',
         'https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES
        ('s','f','2099-01-01T01:00:00Z','Official','https://official.example/s','{}','hash')""")
        db.execute("""INSERT INTO predictions VALUES
        ('p','f','s','2099-01-01T02:00:00Z','test',1.2,0.8,?,'active')""",
                   (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES
        ('f','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["eligible_forecasts"] == 1
    assert report["scored_forecasts_1x2"] == 1
    assert report["metrics"]["1x2_brier"] is not None


def test_post_kickoff_forecast_is_excluded(tmp_path):
    path = str(tmp_path / "late.db")
    initialize(path)
    probabilities = {
        "home_win": 0.6, "draw": 0.25, "away_win": 0.15,
        "over_2_5": 0.55, "btts_yes": 0.5,
    }
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
        ('f','League','Home','Away','2099-01-02T00:00:00Z','Official',
         'https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES
        ('s','f','2099-01-02T01:00:00Z','Official','https://official.example/s','{}','hash')""")
        db.execute("""INSERT INTO predictions VALUES
        ('p','f','s','2099-01-02T01:00:00Z','test',1.2,0.8,?,'active')""",
                   (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES
        ('f','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["eligible_forecasts"] == 0
    assert report["excluded_post_kickoff_forecasts"] == 1
    assert report["metrics"] is None



def test_report_includes_calibration_and_model_segments(tmp_path):
    path = str(tmp_path / "calibration.db")
    initialize(path)
    probabilities = {
        "home_win": 0.6, "draw": 0.25, "away_win": 0.15,
        "over_2_5": 0.55, "btts_yes": 0.5,
    }
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
        ('cal','League A','Home','Away','2099-01-02T00:00:00Z','Official',
         'https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES
        ('cal-s','cal','2099-01-01T01:00:00Z','Official','https://official.example/s','{}','hash')""")
        db.execute("""INSERT INTO predictions VALUES
        ('cal-p','cal','cal-s','2099-01-01T02:00:00Z','model-a',1.2,0.8,?,'active')""",
                   (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES
        ('cal','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["calibration"]["btts_yes"][0]["count"] == 1
    assert report["segments"]["competition"]["League A"]["scored_forecasts_1x2"] == 1
    assert report["segments"]["model_version"]["model-a"]["1x2_brier"] is not None
