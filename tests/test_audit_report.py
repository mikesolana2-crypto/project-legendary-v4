import hashlib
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
    snapshot_payload = '{}'
    snapshot_hash = hashlib.sha256(snapshot_payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
        ('f','League','Home','Away','2099-01-02T00:00:00Z','Official',
         'https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES
        ('s','f','2099-01-01T01:00:00Z','Official','https://official.example/s',? ,?)""", (snapshot_payload, snapshot_hash))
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
    snapshot_payload = '{}'
    snapshot_hash = hashlib.sha256(snapshot_payload.encode()).hexdigest()
    probabilities = {
        "home_win": 0.6, "draw": 0.25, "away_win": 0.15,
        "over_2_5": 0.55, "btts_yes": 0.5,
    }
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
        ('f','League','Home','Away','2099-01-02T00:00:00Z','Official',
         'https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES
        ('s','f','2099-01-02T01:00:00Z','Official','https://official.example/s',?,?)""", (snapshot_payload, snapshot_hash))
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
    snapshot_payload = '{}'
    snapshot_hash = hashlib.sha256(snapshot_payload.encode()).hexdigest()
    probabilities = {
        "home_win": 0.6, "draw": 0.25, "away_win": 0.15,
        "over_2_5": 0.55, "btts_yes": 0.5,
    }
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
        ('cal','League A','Home','Away','2099-01-02T00:00:00Z','Official',
         'https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES
        ('cal-s','cal','2099-01-01T01:00:00Z','Official','https://official.example/s',?,?)""", (snapshot_payload, snapshot_hash))
        db.execute("""INSERT INTO predictions VALUES
        ('cal-p','cal','cal-s','2099-01-01T02:00:00Z','model-a',1.2,0.8,?,'active')""",
                   (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES
        ('cal','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["calibration"]["btts_yes"][0]["count"] == 1
    assert report["baseline_calibration"]["btts_yes"][0]["count"] == 1
    assert report["baseline_calibration"]["over_2_5"][0]["count"] == 1
    comparison = report["calibration_comparison"]["over_2_5"]
    assert comparison["model_gap"] is not None
    assert comparison["baseline_gap"] is not None
    assert comparison["model_better_calibrated"] in (True, False)
    assert report["segments"]["competition"]["League A"]["scored_forecasts_1x2"] == 1
    assert report["segments"]["model_version"]["model-a"]["1x2_brier"] is not None


def test_audit_excludes_snapshot_captured_after_forecast(tmp_path):
    path = str(tmp_path / "late-snapshot.db")
    initialize(path)
    probabilities = {"home_win": 0.6, "draw": 0.25, "away_win": 0.15, "over_2_5": 0.55, "btts_yes": 0.5}
    payload = '{}'
    digest = hashlib.sha256(payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES ('f','League','Home','Away','2099-01-02T00:00:00Z','Official','https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES ('s','f','2099-01-01T03:00:00Z','Official','https://official.example/s',?,?)""", (payload, digest))
        db.execute("""INSERT INTO predictions VALUES ('p','f','s','2099-01-01T02:00:00Z','test',1.2,0.8,?,'active')""", (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES ('f','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["eligible_forecasts"] == 0
    assert report["excluded_invalid_snapshots"] == 1


def test_audit_excludes_outcome_recorded_before_kickoff(tmp_path):
    path = str(tmp_path / "early-outcome.db")
    initialize(path)
    probabilities = {"home_win": 0.6, "draw": 0.25, "away_win": 0.15, "over_2_5": 0.55, "btts_yes": 0.5}
    payload = '{}'
    digest = hashlib.sha256(payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES ('f','League','Home','Away','2099-01-02T00:00:00Z','Official','https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES ('s','f','2099-01-01T01:00:00Z','Official','https://official.example/s',?,?)""", (payload, digest))
        db.execute("""INSERT INTO predictions VALUES ('p','f','s','2099-01-01T02:00:00Z','test',1.2,0.8,?,'active')""", (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES ('f','2099-01-01T23:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["eligible_forecasts"] == 0
    assert report["excluded_pre_kickoff_outcomes"] == 1


def test_audit_excludes_snapshot_linked_to_different_fixture(tmp_path):
    path = str(tmp_path / "wrong-snapshot.db")
    initialize(path)
    probabilities = {"home_win": 0.6, "draw": 0.25, "away_win": 0.15, "over_2_5": 0.55, "btts_yes": 0.5}
    payload = '{}'
    digest = hashlib.sha256(payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES ('f','League','Home','Away','2099-01-02T00:00:00Z','Official','https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO fixtures VALUES ('other','League','Other','Away2','2099-01-02T00:00:00Z','Official','https://official.example/other','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES ('s','other','2099-01-01T01:00:00Z','Official','https://official.example/s',?,?)""", (payload, digest))
        db.execute("""INSERT INTO predictions VALUES ('p','f','s','2099-01-01T02:00:00Z','test',1.2,0.8,?,'active')""", (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES ('f','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["eligible_forecasts"] == 0
    assert report["excluded_invalid_snapshots"] == 1


def test_audit_reports_malformed_probabilities_without_crashing(tmp_path):
    path = str(tmp_path / "bad-probabilities.db")
    initialize(path)
    payload = '{}'
    digest = hashlib.sha256(payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES ('f','League','Home','Away','2099-01-02T00:00:00Z','Official','https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES ('s','f','2099-01-01T01:00:00Z','Official','https://official.example/s',?,?)""", (payload, digest))
        db.execute("""INSERT INTO predictions VALUES ('p','f','s','2099-01-01T02:00:00Z','test',1.2,0.8,?,'active')""", (json.dumps({"home_win": None}),))
        db.execute("""INSERT INTO outcomes VALUES ('f','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["eligible_forecasts"] == 1
    assert report["scored_forecasts_1x2"] == 0
    assert report["invalid_probability_values"] == 3
    assert report["metrics"]["1x2_brier"] is None


@pytest.mark.parametrize("field", ["home_win", "over_2_5", "btts_yes"])
def test_audit_rejects_boolean_probability_values(tmp_path, field):
    path = str(tmp_path / f"boolean-{field}.db")
    initialize(path)
    probabilities = {
        "home_win": 0.6, "draw": 0.25, "away_win": 0.15,
        "over_2_5": 0.55, "btts_yes": 0.5,
    }
    probabilities[field] = True
    payload = "{}"
    digest = hashlib.sha256(payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
            ('f','League','Home','Away','2099-01-02T00:00:00Z','Official',
             'https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES
            ('s','f','2099-01-01T01:00:00Z','Official','https://official.example/s',?,?)""",
                   (payload, digest))
        db.execute("""INSERT INTO predictions VALUES
            ('p','f','s','2099-01-01T02:00:00Z','test',1.2,0.8,?,'active')""",
                   (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES
            ('f','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
    report = build_report(path)
    assert report["eligible_forecasts"] == 1
    assert report["invalid_probability_values"] == 1
    if field == "home_win":
        assert report["scored_forecasts_1x2"] == 0
    else:
        assert report["scored_forecasts_1x2"] == 1


def test_audit_does_not_create_missing_database(tmp_path):
    path = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        build_report(str(path))
    assert not path.exists()


def test_audit_excludes_superseded_forecasts_and_reports_metric_sample_counts(tmp_path):
    path = str(tmp_path / "superseded.db")
    initialize(path)
    probabilities = {
        "home_win": 0.6, "draw": 0.25, "away_win": 0.15,
        "over_2_5": 0.55, "btts_yes": 0.5,
    }
    payload = "{}"
    digest = hashlib.sha256(payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
            ('f','League','Home','Away','2099-01-02T00:00:00Z','Official',
             'https://official.example/f','2099-01-01T00:00:00Z','verified')""")
        for snapshot_id, prediction_id, status, created in (
            ("old-s", "old-p", "superseded", "2099-01-01T01:30:00Z"),
            ("older-active-s", "older-active-p", "active", "2099-01-01T01:45:00Z"),
            ("new-s", "new-p", "active", "2099-01-01T02:00:00Z"),
        ):
            db.execute("""INSERT INTO data_snapshots VALUES
                (?, 'f', '2099-01-01T01:00:00Z', 'Official',
                 'https://official.example/s', ?, ?)""",
                       (snapshot_id, payload, digest))
            db.execute("""INSERT INTO predictions
                (id, fixture_id, snapshot_id, created_at_utc, model_version,
                 home_lambda, away_lambda, probabilities_json, status)
                VALUES (?, 'f', ?, ?, 'test', 1.2, 0.8, ?, ?)""",
                       (prediction_id, snapshot_id, created, json.dumps(probabilities), status))
        db.execute("""INSERT INTO outcomes VALUES
            ('f','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")

    report = build_report(path)

    assert report["eligible_forecasts"] == 1
    assert report["scored_forecasts_1x2"] == 1
    assert report["excluded_superseded_forecasts"] == 1
    assert report["excluded_earlier_forecasts"] == 1
    assert report["metric_sample_counts"] == {
        "1x2_brier": 1, "1x2_log_loss": 1,
        "over_2_5_brier": 1, "over_2_5_log_loss": 1,
        "btts_brier": 1, "btts_log_loss": 1,
    }
    assert "Fewer than 30" in report["sample_warning"]


def test_audit_compares_model_with_same_competition_chronological_baseline(tmp_path):
    path = str(tmp_path / "baseline.db")
    initialize(path)
    probabilities = {
        "home_win": 0.6, "draw": 0.25, "away_win": 0.15,
        "over_2_5": 0.55, "btts_yes": 0.5,
    }
    payload = "{}"
    digest = hashlib.sha256(payload.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
            ('prior','League','Prior Home','Prior Away','2099-01-01T00:00:00Z','Official',
             'https://official.example/prior','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO outcomes VALUES
            ('prior','2099-01-01T03:00:00Z',3,0,'Official','https://official.example/prior-result')""")
        db.execute("""INSERT INTO fixtures VALUES
            ('target','League','Home','Away','2099-01-02T00:00:00Z','Official',
             'https://official.example/target','2099-01-01T00:00:00Z','verified')""")
        db.execute("""INSERT INTO data_snapshots VALUES
            ('target-s','target','2099-01-01T01:00:00Z','Official',
             'https://official.example/snapshot',?,?)""", (payload, digest))
        db.execute("""INSERT INTO predictions VALUES
            ('target-p','target','target-s','2099-01-01T02:00:00Z','test',
             1.2,0.8,?,'active')""", (json.dumps(probabilities),))
        db.execute("""INSERT INTO outcomes VALUES
            ('target','2099-01-03T00:00:00Z',2,1,'Official','https://official.example/result')""")
        # This later result must not leak into the target's historical baseline.
        db.execute("""INSERT INTO fixtures VALUES
            ('future','League','Future Home','Future Away','2099-01-04T00:00:00Z','Official',
             'https://official.example/future','2099-01-03T00:00:00Z','verified')""")
        db.execute("""INSERT INTO outcomes VALUES
            ('future','2099-01-05T00:00:00Z',0,5,'Official','https://official.example/future-result')""")

    report = build_report(path)

    assert report["eligible_forecasts"] == 1
    assert report["baseline_history_matches"] == {"min": 1, "max": 1, "mean": 1.0}
    assert report["baseline_metrics"]["1x2_brier"] is not None
    assert report["baseline_metrics"]["over_2_5_log_loss"] is not None
    assert report["model_minus_baseline"]["1x2_brier"] == pytest.approx(
        report["metrics"]["1x2_brier"] - report["baseline_metrics"]["1x2_brier"]
    )
    assert "only verified matches" in report["baseline_method"]
