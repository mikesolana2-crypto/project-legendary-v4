import pytest

from audit.walk_forward import walk_forward_backtest


def match(match_id, kickoff, updated, home, away, home_goals, away_goals):
    return {
        "matchID": match_id,
        "leagueShortcut": "bl1",
        "leagueSeason": 2026,
        "matchDateTimeUTC": kickoff,
        "lastUpdateDateTime": updated,
        "team1": {"teamName": home},
        "team2": {"teamName": away},
        "matchIsFinished": True,
        "matchResults": [{
            "resultTypeID": 2,
            "pointsTeam1": home_goals,
            "pointsTeam2": away_goals,
        }],
    }


def test_walk_forward_uses_only_results_updated_before_target_kickoff():
    target = "2026-08-04T15:00:00Z"
    payload = {"data": [
        match(1, "2026-08-01T15:00:00Z", "2026-08-01T17:00:00Z", "H", "X", 2, 0),
        match(2, "2026-08-02T15:00:00Z", "2026-08-02T17:00:00Z", "H", "Y", 1, 1),
        match(3, "2026-08-01T16:00:00Z", "2026-08-01T18:00:00Z", "Z", "A", 0, 1),
        match(4, "2026-08-03T15:00:00Z", "2026-08-03T17:00:00Z", "W", "A", 2, 2),
        # Played before target but result last updated after target kickoff: exclude.
        match(5, "2026-08-03T10:00:00Z", "2026-08-04T16:00:00Z", "H", "A", 0, 5),
        # Same kickoff is not prior history.
        match(6, target, "2026-08-04T20:00:00Z", "M", "N", 0, 4),
        match(7, target, "2026-08-04T18:00:00Z", "H", "A", 1, 0),
    ]}

    report = walk_forward_backtest(payload)

    # The late-updated match is still a valid target outcome itself, but
    # it must not be used as history for the later same-kickoff target.
    assert report["eligible_forecasts"] == 2
    assert report["prior_history_matches"] == {"min": 3, "max": 4, "mean": 3.5}
    assert report["metrics"]["1x2_brier"] is not None
    assert report["baseline_metrics"]["1x2_brier"] is not None
    assert report["model_minus_baseline"]["1x2_brier"] == pytest.approx(
        report["metrics"]["1x2_brier"] - report["baseline_metrics"]["1x2_brier"]
    )
    assert "lastUpdateDateTime" in report["baseline_method"]


def test_walk_forward_returns_no_metrics_without_team_history():
    payload = {"data": [
        match(1, "2026-08-01T15:00:00Z", "2026-08-01T17:00:00Z", "H", "A", 2, 0),
    ]}
    report = walk_forward_backtest(payload)
    assert report["eligible_forecasts"] == 0
    assert report["metrics"] is None
    assert report["excluded_insufficient_team_history"] == 1


def test_walk_forward_excludes_duplicate_ids_and_invalid_final_scores():
    valid = match(1, "2026-08-01T15:00:00Z", "2026-08-01T17:00:00Z", "H", "A", 2, 0)
    duplicate = match(1, "2026-08-02T15:00:00Z", "2026-08-02T17:00:00Z", "H", "A", 1, 0)
    invalid = match(3, "2026-08-03T15:00:00Z", "2026-08-03T17:00:00Z", "H", "A", True, 0)
    report = walk_forward_backtest({"data": [valid, duplicate, invalid]})
    assert report["duplicate_match_ids"] == ["1"]
    assert report["input_finished_matches"] == 0
    assert report["invalid_records"][0]["reason"] == "invalid_or_missing_final_score"


@pytest.mark.parametrize("kwargs", [
    {"min_team_history": 0},
    {"min_team_history": True},
    {"prior_matches": -1},
    {"prior_matches": True},
    {"prior_goals": float("nan")},
    {"prior_goals": True},
])
def test_walk_forward_rejects_invalid_parameters(kwargs):
    with pytest.raises(ValueError):
        walk_forward_backtest({"data": []}, **kwargs)


def test_backtest_runner_loads_matching_staged_snapshot(tmp_path):
    import json
    import sqlite3

    from audit.openligadb_backtest import run

    path = str(tmp_path / "staging.sqlite3")
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE openligadb_snapshots (
            id INTEGER PRIMARY KEY, league_shortcut TEXT, season INTEGER,
            group_key TEXT, source_url TEXT, content_sha256 TEXT,
            payload_json TEXT, validation_json TEXT, retrieved_at_utc TEXT
        )""")
        payload = {"data": [
            match(1, "2026-08-01T15:00:00Z", "2026-08-01T17:00:00Z", "H", "X", 2, 0),
        ]}
        db.execute("""INSERT INTO openligadb_snapshots VALUES
            (1,'bl1',2026,'','https://api.openligadb.de/getmatchdata/bl1/2026',
             'abc',?,?, '2026-12-18T12:00:00Z')""",
                   (json.dumps(payload), json.dumps({"total": 1})))

    report = run(path, "bl1", 2026)

    assert report["source"]["provider"] == "OpenLigaDB"
    assert report["source"]["snapshot_id"] == 1
    assert report["eligible_forecasts"] == 0


def test_walk_forward_excludes_target_without_post_kickoff_result_timestamp():
    row = match(1, "2026-08-01T15:00:00Z", None, "H", "A", 2, 0)
    report = walk_forward_backtest({"data": [row]})
    assert report["eligible_forecasts"] == 0
    assert report["excluded_invalid_outcome_timestamp"] == 1
    assert report["history_rows_without_update_timestamp"] == 1
