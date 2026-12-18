"""Spreadsheet-friendly export for walk-forward backtest reports."""
from __future__ import annotations

import csv
import io
import json


COLUMNS = (
    "section", "source", "metric", "value", "lower_bound", "upper_bound",
    "count", "mean_probability", "observed_frequency", "absolute_gap",
)


def backtest_csv(report: dict) -> str:
    """Flatten summary metrics and calibration bins into a stable CSV schema."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=COLUMNS, extrasaction="ignore")
    writer.writeheader()

    for key in (
        "evaluation_type", "input_finished_matches", "eligible_forecasts",
        "excluded_insufficient_team_history", "excluded_invalid_outcome_timestamp",
        "history_rows_without_update_timestamp", "model_method", "baseline_method",
        "warning", "sample_warning", "data_quality_warnings", "dataset_diagnostics",
        "metric_sample_counts", "prior_history_matches",
    ):
        value = report.get(key)
        if isinstance(value, (dict, list)):
            value = json.dumps(value, sort_keys=True, separators=(",", ":"))
        writer.writerow({"section": "summary", "metric": key, "value": value})

    source = report.get("source")
    if source:
        for key in ("provider", "source_url", "snapshot_id", "content_sha256", "validation"):
            value = source.get(key)
            if isinstance(value, (dict, list)):
                value = json.dumps(value, sort_keys=True, separators=(",", ":"))
            writer.writerow({"section": "source", "metric": key, "value": value})

    for source_name, metric_key in (
        ("model", "metrics"),
        ("baseline", "baseline_metrics"),
        ("model_minus_baseline", "model_minus_baseline"),
    ):
        for metric, value in (report.get(metric_key) or {}).items():
            writer.writerow({
                "section": "metric",
                "source": source_name,
                "metric": metric,
                "value": value,
            })

    calibration = report.get("calibration_bins") or {}
    for source_name in ("model", "baseline"):
        for market, bins in (calibration.get(source_name) or {}).items():
            for item in bins:
                writer.writerow({
                    "section": "calibration",
                    "source": source_name,
                    "metric": market,
                    "lower_bound": item.get("lower_bound"),
                    "upper_bound": item.get("upper_bound"),
                    "count": item.get("count"),
                    "mean_probability": item.get("mean_probability"),
                    "observed_frequency": item.get("observed_frequency"),
                    "absolute_gap": item.get("absolute_gap"),
                })

    return output.getvalue()
