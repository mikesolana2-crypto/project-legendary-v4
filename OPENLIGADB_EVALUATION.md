# OpenLigaDB adapter evaluation (research-only)

Project Legendary includes a read-only adapter for OpenLigaDB. It requires no API
key and the API is currently free to access without registration. Access terms
may change, so re-check the provider terms before any production use.

Official references:

- API samples and endpoint patterns: https://github.com/OpenLigaDB/OpenLigaDB-Samples
- API terms: https://www.openligadb.de/en/terms-of-use
- Data license: https://www.openligadb.de/en/license

## Scope and safeguards

The adapter supports season-wide and matchday retrieval through
`getmatchdata/{leagueShortcut}/{season}[/{groupOrderId}]`, and a lightweight
`getlastchangedate` request for cache invalidation. It sets a descriptive
User-Agent and validates path parameters. It does not automatically poll,
retry, import fixtures into the core database, verify fixtures, or create
forecasts.

OpenLigaDB asks clients to use the last-change endpoint to avoid unnecessary
full downloads, cache responses, make only a few requests per day outside live
matches, and back off after 429/5xx responses. Do not call the API from each
dashboard visitor's browser.

## Data quality limitations

OpenLigaDB data is entered and maintained by community users, without editorial
review or a guarantee of accuracy, completeness, or timeliness. Coverage varies
by league and season. The provider has no public immutable historical snapshots
or change history. It is therefore a supplementary source, not independent
proof that a fixture or score is correct.

The validator counts a final score only when exactly one
`matchResults` entry has `resultTypeID == 2`. It does not mistake a
half-time result for a final score, infer missing scores, or repair duplicate
IDs. A valid response must still be checked for league coverage and completeness.

OpenLigaDB sometimes omits `timeZoneID` while returning a timezone-less
`lastUpdateDateTime`. In that case, the evaluator may use a timezone only when
the same home team in the same competition and season has exactly one recognized
provider timezone on another fixture. The inferred count is reported explicitly.
If no unique same-team timezone exists, the timestamp remains unusable; the
evaluator does not guess from the league name or the machine's local timezone.

## Licensing

OpenLigaDB data is licensed under ODbL 1.0. Public use requires attribution,
for example:

> Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0

If a modified database is publicly redistributed, the database must also be
made available under ODbL 1.0. The provider says internally stored data and
models/forecasts calculated from it are not themselves a redistributed
database. Team crests, logos, and externally hosted images are not covered by
the data license and are not used by this adapter.

## Local staging example

The optional staging command stores immutable response snapshots in a separate
SQLite file. It checks the lightweight last-change endpoint first and avoids a
full download when the provider says the data has not changed:

```bash
python -m providers.openligadb_stage bl1 2026 --database openligadb-staging.sqlite3
# Optional matchday-specific cache:
python -m providers.openligadb_stage bl1 2026 --group 8 --database openligadb-staging.sqlite3
```

The full-season command intentionally creates a fresh snapshot on each manual\nrun; retain the local SQLite file rather than repeatedly rerunning it. The\nmatchday-specific command uses the provider's per-group change marker for cache\nvalidation. The staging database is separate from `legendary.sqlite3`; it does not import
fixtures or scores into the core database. The command is manual, not scheduled.
Run it sparingly, keep the local cache, and do not automate frequent polling.

After staging a full season, run the expanding-window historical replay:

```bash
python -m audit.openligadb_backtest bl1 2026 --database openligadb-staging.sqlite3
```

The backtest requires each target result to have a valid
`lastUpdateDateTime` at or after kickoff. Its historical features use only
same-competition matches with both kickoff and `lastUpdateDateTime` strictly
before each target kickoff. It estimates venue-specific team goal rates with
shrinkage and compares them against a historical frequency baseline. Matches
lacking sufficient earlier home/away team history are excluded. The report
includes exclusion counts and sample warnings. Because OpenLigaDB has no
immutable historical snapshots, this remains a research diagnostic, not proof
of the information available to a historical bettor or of live predictive
performance.

This is an optional data-source evaluation. It is not enabled in the production
forecast pipeline and does not replace the existing fixture-verification
process.


## Held-out Bundesliga 2025/26 evaluation

A separate post-development holdout was run on the completed Bundesliga 2025/26
season (`bl1:2025`), after the 2022/23–2024/25 development evaluation. The
workflow completed on 18 December 2026.

Dataset checks:

- 306 finished matches; 306 valid records.
- 0 invalid records and 0 duplicate match IDs.
- 288 eligible forecasts; 18 excluded for insufficient earlier home/away team history.
- 0 target results excluded for an invalid or pre-kickoff update timestamp.
- Timestamp coverage: 100%. For 261 matches with a missing `timeZoneID`, the
  evaluator used the unique recognized provider timezone seen on another home
  fixture for that same team and season. This inference is explicitly counted
  in the report; ambiguous cases remain unresolved.

| Metric (lower is better) | Model | Baseline | Model minus baseline |
|---|---:|---:|---:|
| 1X2 Brier | 0.2068 | 0.2177 | -0.0109 |
| 1X2 log loss | 1.0346 | 1.0792 | -0.0446 |
| Over 2.5 Brier | 0.2359 | 0.2341 | +0.0018 |
| Over 2.5 log loss | 0.6644 | 0.6614 | +0.0031 |
| BTTS Brier | 0.2383 | 0.2385 | -0.0003 |
| BTTS log loss | 0.6693 | 0.6701 | -0.0007 |

The model beat the baseline on both 1X2 metrics and both BTTS metrics, but
underperformed on both Over 2.5 metrics. Ten-bin calibration diagnostics also
showed larger model gaps than baseline for home-win, away-win and Over 2.5
probabilities; the model's draw and BTTS gaps were smaller.

This is one league-season holdout, not proof of betting value or reliable live
performance. Calibration bins remain noisy, and OpenLigaDB does not provide
immutable historical snapshots. The inferred timezone count and provider
limitations must be considered when interpreting the results. Investigate the
Over 2.5 weakness and validate any changes on later, untouched data.

## Walk-forward probability calibration

The walk-forward report includes ten fixed-width reliability bins for each
1X2 class, Over 2.5, and BTTS Yes, for both the model and historical baseline.
Each non-empty bin reports its sample count, mean predicted probability,
observed event frequency, and absolute calibration gap. Compare the mean
probability with the observed frequency; sparse bins are noisy and must not be
treated as proof of calibration. These are aggregate diagnostics, not
individual-match predictions or a substitute for a larger untouched test set.

The multi-season summary compares sample-weighted calibration gaps for the model
and baseline by market, and repeats the comparison for each season. A positive
model-minus-baseline gap means the model is less calibrated by this diagnostic;
these warnings are descriptive and do not imply that post-hoc calibration will
improve out-of-sample scoring. Inspect each season and validate any calibration
method using strictly earlier data before applying it to later fixtures.

## Exporting backtest reports

JSON remains the default output and is written to the terminal. To save a
spreadsheet-friendly CSV containing summary counts, model/baseline metrics,
source provenance, and calibration-bin rows:

```bash
python -m audit.openligadb_backtest bl1 2026 --database openligadb-staging.sqlite3 --format csv --output reports/bl1-2026.csv
```

To save the complete nested report as JSON instead:

```bash
python -m audit.openligadb_backtest bl1 2026 --database openligadb-staging.sqlite3 --output reports/bl1-2026.json
```

The CSV summary also preserves the dataset coverage diagnostics, per-metric
sample counts, and prior-history depth as compact JSON values. This makes it
possible to inspect the data behind each score without switching to the JSON
report. The exporter performs no network or database writes; it only reads the
staged snapshot and writes the requested report file.

## Dataset quality warnings

The report also emits `data_quality_warnings` when the staged snapshot contains
malformed records, duplicate match IDs, missing result-update timestamps, multiple
competitions, or no valid finished matches. These warnings are separate from
forecast-sample warnings: a report can have a sizeable eligible sample and still
have source-quality limitations. Review both before interpreting model metrics.
