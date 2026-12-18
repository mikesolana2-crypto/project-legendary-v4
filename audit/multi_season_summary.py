"""Aggregate independent per-season walk-forward reports without hiding sample sizes."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path


def _finite_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))



def _calibration_gaps(calibration: dict) -> dict:
    """Compute sample-weighted ten-bin absolute calibration gaps."""
    result = {}
    for source in ("model", "baseline"):
        result[source] = {}
        for market, bins in (calibration.get(source) or {}).items():
            weighted_gap = 0.0
            sample_count = 0
            for item in bins:
                count = item.get("count", 0)
                gap = item.get("absolute_gap")
                if type(count) is not int or count < 0 or not _finite_number(gap):
                    continue
                weighted_gap += float(gap) * count
                sample_count += count
            result[source][market] = {
                "weighted_absolute_gap": weighted_gap / sample_count if sample_count else None,
                "sample_count": sample_count,
            }
    return result

def summarize_reports(reports: list[dict]) -> dict:
    if not isinstance(reports, list) or not reports:
        raise ValueError("at least one report is required")

    seasons = []
    seen = set()
    metric_totals: dict[str, dict[str, float]] = {}
    calibration_totals: dict[str, dict[str, dict[str, float]]] = {
        source: {} for source in ("model", "baseline")
    }
    total_matches = 0
    total_eligible = 0
    warnings = []

    for index, report in enumerate(reports, start=1):
        if not isinstance(report, dict):
            raise ValueError("each report must be an object")
        diagnostics = report.get("dataset_diagnostics") or {}
        competitions = diagnostics.get("competitions") or []
        if len(competitions) == 1 and isinstance(competitions[0], str):
            season = competitions[0]
        else:
            source_url = (report.get("source") or {}).get("source_url")
            season = source_url or f"report_{index}"
        if season in seen:
            raise ValueError(f"duplicate season report: {season}")
        seen.add(season)

        eligible = report.get("eligible_forecasts", 0)
        matches = report.get("input_finished_matches", 0)
        if type(eligible) is not int or eligible < 0:
            raise ValueError("eligible_forecasts must be a non-negative integer")
        if type(matches) is not int or matches < 0:
            raise ValueError("input_finished_matches must be a non-negative integer")
        total_eligible += eligible
        total_matches += matches
        warnings.extend(report.get("data_quality_warnings") or [])

        season_row = {
            "season": season,
            "input_finished_matches": matches,
            "eligible_forecasts": eligible,
            "metrics": report.get("metrics") or {},
            "baseline_metrics": report.get("baseline_metrics") or {},
            "model_minus_baseline": report.get("model_minus_baseline") or {},
            "data_quality_warnings": report.get("data_quality_warnings") or [],
            "sample_warning": report.get("sample_warning"),
            "calibration_summary": _calibration_gaps(report.get("calibration_bins") or {}),
        }
        seasons.append(season_row)

        counts = report.get("metric_sample_counts") or {}
        for source, field in (("model", "metrics"), ("baseline", "baseline_metrics")):
            for metric, value in (report.get(field) or {}).items():
                if not _finite_number(value):
                    continue
                count = counts.get(metric, eligible)
                if type(count) is not int or count < 0:
                    raise ValueError(f"invalid sample count for {metric}")
                bucket = metric_totals.setdefault(metric, {}).setdefault(
                    source, {"weighted_sum": 0.0, "sample_count": 0}
                )
                bucket["weighted_sum"] += float(value) * count
                bucket["sample_count"] += count

        calibration = report.get("calibration_bins") or {}
        for source in ("model", "baseline"):
            for market, bins in (calibration.get(source) or {}).items():
                bucket = calibration_totals[source].setdefault(
                    market, {"weighted_gap_sum": 0.0, "sample_count": 0}
                )
                for item in bins:
                    count = item.get("count", 0)
                    gap = item.get("absolute_gap")
                    if type(count) is not int or count < 0 or not _finite_number(gap):
                        continue
                    bucket["weighted_gap_sum"] += float(gap) * count
                    bucket["sample_count"] += count

    aggregate_metrics = {}
    aggregate_baseline = {}
    aggregate_delta = {}
    for metric, sources in metric_totals.items():
        model = sources.get("model", {})
        baseline = sources.get("baseline", {})
        model_n, baseline_n = model.get("sample_count", 0), baseline.get("sample_count", 0)
        model_value = (model["weighted_sum"] / model_n) if model_n else None
        baseline_value = (baseline["weighted_sum"] / baseline_n) if baseline_n else None
        aggregate_metrics[metric] = model_value
        aggregate_baseline[metric] = baseline_value
        aggregate_delta[metric] = (
            model_value - baseline_value
            if model_value is not None and baseline_value is not None else None
        )

    calibration_summary = {}
    for source, markets in calibration_totals.items():
        calibration_summary[source] = {
            market: {
                "weighted_absolute_gap": (
                    values["weighted_gap_sum"] / values["sample_count"]
                    if values["sample_count"] else None
                ),
                "sample_count": values["sample_count"],
                "method": "sample-weighted mean absolute gap across ten fixed-width bins",
            }
            for market, values in markets.items()
        }

    calibration_comparison = {}
    for market in sorted(set(calibration_summary["model"]) | set(calibration_summary["baseline"])):
        model_gap = calibration_summary["model"].get(market, {}).get("weighted_absolute_gap")
        baseline_gap = calibration_summary["baseline"].get(market, {}).get("weighted_absolute_gap")
        calibration_comparison[market] = {
            "model_gap": model_gap,
            "baseline_gap": baseline_gap,
            "model_minus_baseline_gap": (
                model_gap - baseline_gap
                if model_gap is not None and baseline_gap is not None else None
            ),
            "model_better_calibrated": (
                model_gap < baseline_gap
                if model_gap is not None and baseline_gap is not None else None
            ),
        }

    calibration_warnings = [
        f"{market}: model calibration gap is worse than baseline "
        f"({values['model_gap']:.4f} vs {values['baseline_gap']:.4f})."
        for market, values in calibration_comparison.items()
        if values["model_better_calibrated"] is False
    ]

    return {
        "evaluation_type": "sample_weighted_multi_season_summary",
        "season_count": len(seasons),
        "seasons": seasons,
        "input_finished_matches": total_matches,
        "eligible_forecasts": total_eligible,
        "metrics": aggregate_metrics,
        "baseline_metrics": aggregate_baseline,
        "model_minus_baseline": aggregate_delta,
        "calibration_summary": calibration_summary,
        "calibration_comparison": calibration_comparison,
        "calibration_warnings": calibration_warnings,
        "data_quality_warnings": sorted(set(warnings)),
        "interpretation": (
            "Metrics are sample-weighted across the supplied season reports. "
            "Calibration gaps are ten-bin diagnostics; lower is better. "
            "Season reports remain separate and should be inspected for variation."
        ),
    }


def summary_csv(summary: dict) -> str:
    output = __import__("io").StringIO(newline="")
    writer = csv.DictWriter(
        output, fieldnames=("section", "season", "source", "metric", "value", "sample_count")
    )
    writer.writeheader()
    writer.writerow({"section": "summary", "metric": "season_count",
                     "value": summary["season_count"]})
    writer.writerow({"section": "summary", "metric": "input_finished_matches",
                     "value": summary["input_finished_matches"]})
    writer.writerow({"section": "summary", "metric": "eligible_forecasts",
                     "value": summary["eligible_forecasts"]})
    for source, field in (("model", "metrics"), ("baseline", "baseline_metrics"),
                          ("model_minus_baseline", "model_minus_baseline")):
        for metric, value in (summary.get(field) or {}).items():
            writer.writerow({"section": "aggregate_metric", "source": source,
                             "metric": metric, "value": value})
    for source, markets in (summary.get("calibration_summary") or {}).items():
        for market, values in markets.items():
            writer.writerow({"section": "calibration", "source": source,
                             "metric": market, "value": values["weighted_absolute_gap"],
                             "sample_count": values["sample_count"]})
    for market, values in (summary.get("calibration_comparison") or {}).items():
        writer.writerow({"section": "calibration_comparison", "metric": market,
                         "source": "model_minus_baseline_gap",
                         "value": values["model_minus_baseline_gap"],
                         "sample_count": (summary.get("calibration_summary", {})
                                          .get("model", {}).get(market, {})
                                          .get("sample_count"))})
    for season in summary.get("seasons", []):
        writer.writerow({"section": "season", "season": season["season"],
                         "metric": "eligible_forecasts",
                         "value": season["eligible_forecasts"]})
        for source, field in (("model", "metrics"), ("baseline", "baseline_metrics"),
                              ("model_minus_baseline", "model_minus_baseline")):
            for metric, value in (season.get(field) or {}).items():
                writer.writerow({"section": "season_metric", "season": season["season"],
                                 "source": source, "metric": metric, "value": value})
        for market, sources in (season.get("calibration_summary") or {}).items():
            model_gap = sources.get("model", {}).get("weighted_absolute_gap")
            baseline_gap = sources.get("baseline", {}).get("weighted_absolute_gap")
            writer.writerow({"section": "season_calibration", "season": season["season"],
                             "metric": market,
                             "value": (model_gap - baseline_gap
                                       if model_gap is not None and baseline_gap is not None else None)})
    return output.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Aggregate per-season backtest JSON reports.")
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--csv-output", type=Path, required=True)
    args = parser.parse_args()
    reports = [json.loads(path.read_text(encoding="utf-8")) for path in args.reports]
    summary = summarize_reports(reports)
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.csv_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n",
                                encoding="utf-8")
    args.csv_output.write_text(summary_csv(summary), encoding="utf-8", newline="")
