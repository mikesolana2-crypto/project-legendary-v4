import json
import sqlite3

from database.storage import dashboard_data, initialize


def _database(tmp_path, snapshot_payload, status="active"):
    path = str(tmp_path / "dashboard.db")
    initialize(path)
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures VALUES
               ('fx','League','Home FC','Away FC','2099-01-01T20:00:00Z',
                'Official','https://official.example/fx','2098-12-31T10:00:00Z','verified')"""
        )
        db.execute(
            """INSERT INTO data_snapshots
               (id, fixture_id, captured_at_utc, source_name, source_url, payload_json, content_sha256)
               VALUES ('snap','fx','2098-12-31T12:00:00Z','Official',
                       'https://official.example/data',?,'not-needed-for-dashboard')""",
            (snapshot_payload,),
        )
        db.execute(
            """INSERT INTO predictions
               (id, fixture_id, snapshot_id, created_at_utc, model_version,
                home_lambda, away_lambda, probabilities_json, status)
               VALUES ('pred','fx','snap','2098-12-31T12:01:00Z','test-model',
                       1.2,0.8,'{}',?)""",
            (status,)
        )
    return path


def test_dashboard_returns_only_recent_form_summary_from_snapshot(tmp_path):
    form = {
        "home": {"matches": 5, "wins": 3, "draws": 1, "losses": 1,
                 "goals_for": 9, "goals_against": 4, "fixture_ids": ["a", "b"]},
        "away": {"matches": 4, "wins": 1, "draws": 2, "losses": 1,
                 "goals_for": 5, "goals_against": 5, "fixture_ids": ["c"]},
    }
    payload = json.dumps({
        "recent_form": form,
        "recent_form_usage": "descriptive_only_not_used_in_probabilities",
        "large_provider_payload": {"unused": "not exposed by dashboard"},
    })
    result = dashboard_data(_database(tmp_path, payload))
    prediction = result["predictions"][0]
    assert prediction["recent_form"] == form
    assert prediction["home_lambda"] == 1.2
    assert len(prediction["top_scorelines"]) == 5
    assert prediction["top_scorelines"][0]["home_goals"] == 1
    assert prediction["top_scorelines"][0]["away_goals"] == 0
    assert prediction["away_lambda"] == 0.8
    assert prediction["snapshot_source_name"] == "Official"
    assert prediction["snapshot_source_url"] == "https://official.example/data"
    assert prediction["snapshot_captured_at_utc"] == "2098-12-31T12:00:00Z"
    assert prediction["recent_form_usage"] == "descriptive_only_not_used_in_probabilities"
    assert "large_provider_payload" not in prediction
    assert "snapshot_payload_json" not in prediction


def test_dashboard_handles_legacy_and_malformed_snapshot_payloads(tmp_path):
    path = _database(tmp_path, "{not-json")
    result = dashboard_data(path)
    assert result["predictions"][0]["recent_form"] is None
    assert result["predictions"][0]["recent_form_usage"] is None



def test_dashboard_exposes_forecast_status_for_candidate_filtering(tmp_path):
    path = _database(tmp_path, "{}", status="superseded")
    prediction = dashboard_data(path)["predictions"][0]
    assert prediction["status"] == "superseded"


def test_watchlist_excludes_superseded_and_missing_probability_values():
    html = ( __import__("pathlib").Path(__file__).resolve().parents[1]
             / "app" / "dashboard.html").read_text(encoding="utf-8")
    assert 'if(p.status!=="active")continue;' in html
    assert 'function validProbability(value){return typeof value==="number"&&Number.isFinite(value)&&value>=0&&value<=1;}' in html
    assert 'value:validProbability(probs[key])?probs[key]:NaN' in html
    assert 'validProbability(probability)' in html
    assert 'const value=validProbability(p[key])?p[key]:NaN;' in html
    assert 'const home=row.home_goals,away=row.away_goals,probability=row.probability;' in html
    assert '!validProbability(probability)' in html
