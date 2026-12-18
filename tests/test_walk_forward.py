import pytest

from audit.walk_forward import walk_forward_backtest


def match(match_id, kickoff, updated, home, away, home_goals, away_goals):
    return {
        "matchID": match_id,
        "leagueShortcut": "bl1",
        "leagueSeason": 2026,
        "matchDateTimeUTC": kickoff,
        "lastUpdateDateTime": updated,
        "timeZoneID": "W. Europe Standard Time",
        "team1": {"teamName": home},
        "team2": {"teamName": away},
        "matchIsFinished": True,
        "matchResults": [{
            "resultTypeID": 2,
            "pointsTeam1": home_goals,
            "pointsTeam2": away_goals,
        }],
    }


def test_walk_forward_parses_naive_openligadb_update_timestamps():
    payload = {"data": [
        match(1, "2026-08-01T15:00:00Z", "2026-08-01T20:00:00", "H", "X", 2, 0),
        match(2, "2026-08-02T15:00:00Z", "2026-08-02T20:00:00", "Z", "Y", 0, 1),
        match(3, "2026-08-03T15:00:00Z", "2026-08-03T20:00:00", "H", "Y", 1, 0),
    ]}

    report = walk_forward_backtest(payload)

    assert report["dataset_diagnostics"]["matches_without_update_timestamp"] == 0
    assert report["dataset_diagnostics"]["update_timestamp_coverage"] == 1.0
    assert report["excluded_invalid_outcome_timestamp"] == 0
    assert report["eligible_forecasts"] == 1




def test_missing_timezone_is_inferred_only_from_same_team_same_season_home_fixtures():
    known = match(1, "2026-08-01T15:00:00Z", "2026-08-01T20:00:00", "H", "X", 2, 0)
    missing = match(2, "2026-08-02T15:00:00Z", "2026-08-02T20:00:00", "H", "Y", 1, 0)
    missing["timeZoneID"] = None

    report = walk_forward_backtest({"data": [known, missing]})
    diagnostics = report["dataset_diagnostics"]

    assert diagnostics["matches_without_update_timestamp"] == 0
    assert diagnostics["inferred_update_timezone_matches"] == 1
    assert diagnostics["update_timestamp_coverage"] == 1.0
    assert report["excluded_invalid_outcome_timestamp"] == 0
    assert any("unique timeZoneID" in warning for warning in report["data_quality_warnings"])


def test_missing_timezone_is_not_inferred_when_home_team_zones_conflict():
    first = match(1, "2026-08-01T15:00:00Z", "2026-08-01T20:00:00", "H", "X", 2, 0)
    second = match(2, "2026-08-02T15:00:00Z", "2026-08-02T20:00:00Z", "H", "Z", 1, 0)
    second["timeZoneID"] = "UTC"
    target = match(3, "2026-08-03T15:00:00Z", "2026-08-03T20:00:00", "H", "Y", 1, 0)
    target["timeZoneID"] = None

    report = walk_forward_backtest({"data": [first, second, target]})
    diagnostics = report["dataset_diagnostics"]

    assert diagnostics["matches_without_update_timestamp"] == 1
    assert diagnostics["inferred_update_timezone_matches"] == 0
    assert diagnostics["update_timestamp_coverage"] == pytest.approx(2 / 3)


def test_walk_forward_uses_only_results_updated_before_target_kickoff():
    target = "2026-08-04T15:00:00Z"
    payload = {"data": [
        match(1, "2026-08-01T15:00:00Z", "2026-08-01T17:00:00Z", "H", "X", 2, 0),
        match(2, "2026-08-02T15:00:00Z", "2026-08-02T17:00:00Z", "H", "Y", 1, 1),
        match(3, "2026-08-01T16:00:00Z", "2026-08-01T18:00:00Z", "Z", "A", 0, 1),
        match(4, "2026-08-03T15:00:00Z", "2026-08-03T17:00:00Z", "W", "A", 2, 2),
        match(5, "2026-08-03T10:00:00Z", "2026-08-04T16:00:00Z", "H", "A", 0, 5),
        match(6, target, "2026-08-04T20:00:00Z", "M", "N", 0, 4),
        match(7, target, "2026-08-04T18:00:00Z", "H", "A", 1, 0),
    ]}

    report = walk_forward_backtest(payload)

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


def test_walk_forward_reports_dataset_coverage_diagnostics():
    payload = {"data": [
        match(1, "2026-08-01T15:00:00Z", "2026-08-01T17:00:00Z", "H", "X", 2, 0),
        match(2, "2026-08-02T15:00:00Z", None, "H", "Y", 1, 1),
    ]}
    report = walk_forward_backtest(payload)
    diagnostics = report["dataset_diagnostics"]

    assert diagnostics["raw_records"] == 2
    assert diagnostics["valid_finished_matches"] == 2
    assert diagnostics["invalid_records"] == 0
    assert diagnostics["competition_count"] == 1
    assert diagnostics["competitions"] == ["bl1:2026"]
    assert diagnostics["distinct_team_count"] == 3
    assert diagnostics["kickoff_range_utc"] == {
        "first": "2026-08-01T15:00:00Z",
        "last": "2026-08-02T15:00:00Z",
    }
    assert diagnostics["matches_without_update_timestamp"] == 1
    assert diagnostics["update_timestamp_coverage"] == pytest.approx(0.5)


def test_walk_forward_emits_data_quality_warnings_for_incomplete_snapshot():
    first = match(1, "2026-08-01T15:00:00Z", None, "H", "X", 2, 0)
    second = match(2, "2026-08-02T15:00:00Z", "2026-08-02T17:00:00Z", "H", "Y", 1, 1)
    duplicate = match(2, "2026-08-03T15:00:00Z", "2026-08-03T17:00:00Z", "Y", "H", 0, 1)
    malformed = {"matchID": 3, "matchIsFinished": True}
    report = walk_forward_backtest({"data": [first, second, duplicate, malformed]})

    warnings = report["data_quality_warnings"]
    assert any("malformed record" in warning for warning in warnings)
    assert any("duplicate match ID" in warning for warning in warnings)
    assert any("lack lastUpdateDateTime" in warning for warning in warnings)
    assert report["dataset_diagnostics"]["duplicate_match_ids"] == 1


def test_walk_forward_excludes_target_without_post_kickoff_result_timestamp():
    row = match(1, "2026-08-01T15:00:00Z", None, "H", "A", 2, 0)
    report = walk_forward_backtest({"data": [row]})
    assert report["eligible_forecasts"] == 0
    assert report["excluded_invalid_outcome_timestamp"] == 1
    assert report["history_rows_without_update_timestamp"] == 1


def test_walk_forward_includes_calibration_bins_for_model_and_baseline():
    payload = {"data": [
        match(1, "2026-08-01T15:00:00Z", "2026-08-01T17:00:00Z", "H", "X", 2, 0),
        match(2, "2026-08-02T15:00:00Z", "2026-08-02T17:00:00Z", "H", "Y", 1, 1),
        match(3, "2026-08-01T16:00:00Z", "2026-08-01T18:00:00Z", "Z", "A", 0, 1),
        match(4, "2026-08-03T15:00:00Z", "2026-08-03T17:00:00Z", "W", "A", 2, 2),
        match(5, "2026-08-05T15:00:00Z", "2026-08-05T17:00:00Z", "H", "A", 1, 0),
    ]}
    report = walk_forward_backtest(payload)

    calibration = report["calibration_bins"]
    assert calibration["bin_count"] == 10
    assert set(calibration["model"]) == {
        "1x2_home_win", "1x2_draw", "1x2_away_win", "over_2_5", "btts_yes"
    }
    assert set(calibration["baseline"]) == set(calibration["model"])
    for source in ("model", "baseline"):
        for bins in calibration[source].values():
            assert sum(item["count"] for item in bins) == report["eligible_forecasts"]
            for item in bins:
                assert 0 <= item["lower_bound"] < item["upper_bound"] <= 1
                assert 0 <= item["mean_probability"] <= 1
                assert 0 <= item["observed_frequency"] <= 1
                assert item["absolute_gap"] == pytest.approx(
                    abs(item["mean_probability"] - item["observed_frequency"])
                )


def test_calibration_bins_include_probability_one_in_last_bin():
    from audit.walk_forward import _calibration_bins

    bins = _calibration_bins([(1.0, True), (0.0, False)])
    assert bins[0]["lower_bound"] == 0.0
    assert bins[0]["count"] == 1
    assert bins[-1]["upper_bound"] == 1.0
    assert bins[-1]["count"] == 1


def test_backtest_csv_export_contains_summary_metrics_and_calibration():
    import csv
    import io

    from audit.backtest_export import backtest_csv

    report = {
        "evaluation_type": "expanding_window_walk_forward",
        "input_finished_matches": 12,
        "eligible_forecasts": 8,
        "excluded_insufficient_team_history": 4,
        "excluded_invalid_outcome_timestamp": 0,
        "history_rows_without_update_timestamp": 0,
        "model_method": "Poisson goal-rate model",
        "baseline_method": "Historical frequency",
        "warning": "Research only",
        "sample_warning": "Small sample",
        "data_quality_warnings": ["incomplete source"],
        "dataset_diagnostics": {"raw_records": 12, "update_timestamp_coverage": 1.0},
        "metric_sample_counts": {"1x2_brier": 8},
        "prior_history_matches": {"min": 3, "max": 9, "mean": 5.5},
        "metrics": {"1x2_brier": 0.61},
        "baseline_metrics": {"1x2_brier": 0.64},
        "model_minus_baseline": {"1x2_brier": -0.03},
        "calibration_bins": {
            "model": {"over_2_5": [{
                "lower_bound": 0.5, "upper_bound": 0.6, "count": 8,
                "mean_probability": 0.55, "observed_frequency": 0.5,
                "absolute_gap": 0.05,
            }]},
            "baseline": {"over_2_5": []},
        },
        "source": {"provider": "OpenLigaDB", "validation": {"valid": 12}},
    }

    rows = list(csv.DictReader(io.StringIO(backtest_csv(report))))

    assert rows[0]["section"] == "summary"
    for metric, expected in (
        ("warning", "Research only"),
        ("dataset_diagnostics", '{"raw_records":12,"update_timestamp_coverage":1.0}'),
        ("metric_sample_counts", '{"1x2_brier":8}'),
        ("prior_history_matches", '{"max":9,"mean":5.5,"min":3}'),
    ):
        assert any(row["metric"] == metric and row["value"] == expected for row in rows)
    assert any(row["section"] == "metric" and row["source"] == "model"
               and row["metric"] == "1x2_brier" and row["value"] == "0.61"
               for row in rows)
    calibration = next(row for row in rows if row["section"] == "calibration")
    assert calibration["metric"] == "over_2_5"
    assert calibration["count"] == "8"
    assert calibration["mean_probability"] == "0.55"
    assert any(row["section"] == "source" and row["metric"] == "validation"
               and row["value"] == '{"valid":12}' for row in rows)


def test_backtest_csv_export_handles_empty_report():
    import csv
    import io

    from audit.backtest_export import backtest_csv

    rows = list(csv.DictReader(io.StringIO(backtest_csv({
        "eligible_forecasts": 0, "metrics": None,
        "baseline_metrics": None, "model_minus_baseline": None,
        "calibration_bins": None,
    }))))

    assert len(rows) == 14
    eligible = next(row for row in rows if row["metric"] == "eligible_forecasts")
    assert eligible["value"] == "0"
