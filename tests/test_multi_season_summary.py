import pytest

from audit.multi_season_summary import summarize_reports, summary_csv


def report(season, eligible, model, baseline, model_gap, baseline_gap):
    metrics = {"1x2_brier": model, "over_2_5_brier": model + 0.1}
    baseline_metrics = {"1x2_brier": baseline, "over_2_5_brier": baseline + 0.1}
    return {
        "input_finished_matches": 10,
        "eligible_forecasts": eligible,
        "dataset_diagnostics": {"competitions": [f"bl1:{season}"]},
        "metrics": metrics,
        "baseline_metrics": baseline_metrics,
        "model_minus_baseline": {
            key: metrics[key] - baseline_metrics[key] for key in metrics
        },
        "metric_sample_counts": {"1x2_brier": eligible, "over_2_5_brier": eligible},
        "calibration_bins": {
            "model": {"over_2_5": [{
                "count": eligible, "absolute_gap": model_gap,
            }]},
            "baseline": {"over_2_5": [{
                "count": eligible, "absolute_gap": baseline_gap,
            }]},
        },
        "data_quality_warnings": [],
    }


def test_multi_season_summary_weights_metrics_by_sample_count():
    summary = summarize_reports([
        report(2022, 10, 0.2, 0.25, 0.10, 0.05),
        report(2023, 30, 0.3, 0.35, 0.20, 0.10),
    ])

    assert summary["season_count"] == 2
    assert summary["input_finished_matches"] == 20
    assert summary["eligible_forecasts"] == 40
    assert summary["metrics"]["1x2_brier"] == pytest.approx(0.275)
    assert summary["baseline_metrics"]["1x2_brier"] == pytest.approx(0.325)
    assert summary["model_minus_baseline"]["1x2_brier"] == pytest.approx(-0.05)
    assert summary["calibration_summary"]["model"]["over_2_5"]["weighted_absolute_gap"] == pytest.approx(0.175)
    assert summary["calibration_summary"]["model"]["over_2_5"]["sample_count"] == 40
    comparison = summary["calibration_comparison"]["over_2_5"]
    assert comparison["model_gap"] == pytest.approx(0.175)
    assert comparison["baseline_gap"] == pytest.approx(0.0875)
    assert comparison["model_better_calibrated"] is False
    assert summary["calibration_warnings"]
    assert summary["seasons"][0]["calibration_summary"]["model"]["over_2_5"]["weighted_absolute_gap"] == pytest.approx(0.10)


def test_multi_season_summary_rejects_duplicate_season_reports():
    with pytest.raises(ValueError, match="duplicate season"):
        summarize_reports([report(2022, 10, 0.2, 0.25, 0.1, 0.1),
                           report(2022, 10, 0.2, 0.25, 0.1, 0.1)])


def test_multi_season_summary_csv_contains_aggregate_and_season_rows():
    import csv
    import io

    summary = summarize_reports([
        report(2022, 10, 0.2, 0.25, 0.1, 0.1),
        report(2023, 10, 0.3, 0.35, 0.2, 0.1),
    ])
    rows = list(csv.DictReader(io.StringIO(summary_csv(summary))))

    assert any(row["section"] == "aggregate_metric" and row["source"] == "model"
               and row["metric"] == "1x2_brier" for row in rows)
    assert any(row["section"] == "calibration" and row["metric"] == "over_2_5"
               and row["sample_count"] == "20" for row in rows)
    assert any(row["section"] == "calibration_comparison"
               and row["metric"] == "over_2_5" and row["value"] for row in rows)
    assert any(row["section"] == "season_metric" and row["season"] == "bl1:2023"
               for row in rows)
