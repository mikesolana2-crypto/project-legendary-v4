import csv
import io
import json
import sqlite3

import app.main as main
from database.storage import initialize


def test_forecast_csv_exports_probabilities_sources_and_outcomes(tmp_path, monkeypatch):
    path = str(tmp_path / "export.db")
    initialize(path)
    monkeypatch.setattr(main, "DB_PATH", path)
    probabilities = {
        "home_win": 0.5, "draw": 0.25, "away_win": 0.25,
        "over_2_5": 0.6, "under_2_5": 0.4, "btts_yes": 0.55, "btts_no": 0.45,
    }
    snapshot = {
        "input_method": "manual_user_supplied_expected_goals",
        "notes": "Private snapshot details are not exported wholesale.",
    }
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures VALUES
               ('fx','League','=HYPERLINK("https://bad.example")','Away',
                '2027-01-01T15:00:00Z','Manual','https://league.example/fx',
                '2026-12-18T12:00:00Z','verified')"""
        )
        db.execute(
            """INSERT INTO data_snapshots
               (id, fixture_id, captured_at_utc, source_name, source_url, payload_json, content_sha256)
               VALUES ('snap','fx','2026-12-18T12:00:00Z','Official Stats',
                       'https://stats.example/fx',?,'hash')""",
            (json.dumps(snapshot),),
        )
        db.execute(
            """INSERT INTO predictions
               (id, fixture_id, snapshot_id, created_at_utc, model_version,
                home_lambda, away_lambda, probabilities_json)
               VALUES ('pred','fx','snap','2026-12-18T12:01:00Z','manual-test',
                       1.4,0.9,?)""",
            (json.dumps(probabilities),),
        )
        db.execute(
            """INSERT INTO outcomes
               (fixture_id, recorded_at_utc, home_goals, away_goals, source_name, source_url)
               VALUES ('fx','2027-01-01T17:00:00Z',2,1,'Official Result',
                       'https://league.example/result')"""
        )

    response = main.export_forecasts_csv()
    assert response.media_type == "text/csv"
    assert 'filename="legendary-forecasts.csv"' in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.body.decode("utf-8"))))
    assert len(rows) == 1
    row = rows[0]
    assert row["home_team"].startswith("'=")
    assert row["home_win_probability"] == "0.5"
    assert row["btts_yes_probability"] == "0.55"
    assert row["snapshot_source_name"] == "Official Stats"
    assert row["input_method"] == "manual_user_supplied_expected_goals"
    assert row["outcome_home_goals"] == "2"
    assert row["outcome_away_goals"] == "1"
    assert row["outcome_source_name"] == "Official Result"
    assert "Private snapshot details" not in response.body.decode("utf-8")


def test_forecast_csv_returns_headers_when_no_forecasts_exist(tmp_path, monkeypatch):
    path = str(tmp_path / "empty-export.db")
    initialize(path)
    monkeypatch.setattr(main, "DB_PATH", path)
    response = main.export_forecasts_csv()
    rows = list(csv.reader(io.StringIO(response.body.decode("utf-8"))))
    assert len(rows) == 1
    assert rows[0][0] == "prediction_id"
    assert "home_win_probability" in rows[0]
