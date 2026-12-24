# Project Legendary V4

A research-only football fixture analysis and prediction system. V4 is designed to produce timestamped, reproducible forecasts and measure them honestly after matches finish.

## Safety and scope

- Research and paper evaluation only. No sportsbook connections, deposits, wager placement, or automated betting.
- A probability is a model estimate, not a guarantee or betting recommendation.
- Unverified fixtures cannot receive forecasts or appear on the dashboard.
- Historical performance includes only forecasts recorded before kickoff. Reconstructed post-match estimates are never counted as historical forecasts.

## Current components

- Independent Poisson score model: 1X2, Over/Under 2.5, BTTS, using an adaptive score cutoff with a documented upper-tail error bound; explicit legacy cutoffs remain available for reproducibility.
- SQLite fixture, source-snapshot, prediction and outcome storage.
- Append-only prediction and source-snapshot records.
- API-Football v3 fixture adapter with a persistent UTC-day request counter and bounded request usage.
- API-Football team-statistics adapter and pre-match venue goal-rate estimator with transparent shrinkage.
- Forecast command that requires a verified fixture and uses a date cutoff that excludes same-day match data.
- Local recent-form summaries embedded in forecast snapshots, using only same-league/season outcomes recorded before forecast capture; descriptive only and not yet used to alter probabilities.
- Manual independent fixture verification gate, including an authenticated dashboard review queue.
- Forecast creation with pre-kickoff timestamp enforcement.
- Sourced final-score recording, API-Football result synchronization and Brier/log-loss audit.
- Daily orchestration command for fixture sync, verified-fixture forecasts and completed results.
- authenticated mobile research dashboard and HTTP Basic authentication support, including expected-goal rates, source evidence, readable probability percentages, top model scorelines and recent-form context for saved forecasts.
- Upcoming-fixture market research watchlist showing 1X2, goals-total and BTTS probability groups separately; it checks probability sums, withholds inconsistent groups, distinguishes manual inputs from model forecasts, and excludes bookmaker odds, expected-value claims and wager execution.
- GitHub Actions test workflow and Dockerfile.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Copy `.env.example` to `.env` for local settings. On Windows, activate with `.venv\\Scripts\\activate`.

## Fixture provider

The API-Football v3 adapter requires `API_FOOTBALL_KEY`. The provider's current free tier is 100 requests/day and 10 requests/minute; coverage and available data vary by competition and season. No paid plan is required for the adapter's basic fixture sync. The account and key must be created by the user; never commit the key.

One date consumes one request:

```bash
export API_FOOTBALL_KEY='your-key-in-environment-only'
python -m providers.sync_fixtures --from 2026-12-17 --days 1
```

Provider fixtures are deliberately stored as **unverified**. The sync also stores provider league/season/team IDs for later statistics retrieval. Check the fixture against an official league/club source, then promote it:

```bash
python -m providers.verify_fixture apifootball-123 "Official league site" https://official.example/fixture
```

Only independently verified fixtures appear on the dashboard or qualify for forecasts. Fixture sync collects schedules and IDs; the separate team-statistics adapter retrieves venue-specific goals-for/goals-against averages. Competition coverage is not guaranteed.

## Optional OpenLigaDB source (research only)

OpenLigaDB currently offers a free, no-registration API and ODbL 1.0 data, but
coverage is selective and community-maintained. Its data is not editorially
reviewed and it has no immutable history. The new adapter is read-only: it
validates final scores, records source/license provenance, and does not verify
fixtures, write to the core database, or create forecasts. Run
`python -m providers.openligadb_stage bl1 2026 --database openligadb-staging.sqlite3`
to manually stage a local snapshot; it checks the provider's last-change marker
first and skips unchanged full downloads. The staging file stays separate from
the core database. After staging a full season, run
`python -m audit.openligadb_backtest bl1 2026 --database openligadb-staging.sqlite3`
for an expanding-window replay that excludes results not recorded before each
match's kickoff. This is research-only because the provider has no immutable
historical snapshots. Follow the provider's cache and low-frequency request guidance. See [the OpenLigaDB evaluation](OPENLIGADB_EVALUATION.md)
before using it. Public attribution and ODbL share-alike obligations apply.

You can also run this without installing anything locally: open the repository's **Actions** tab, choose **OpenLigaDB historical backtest**, select **Run workflow**, and enter a league shortcut and comma-separated season starting years (for example `2022,2023,2024`, up to five seasons). The post-merge push-triggered holdout evaluation uses the completed Bundesliga 2025/26 season (`bl1`, `2025`), which is kept separate from the earlier 2022/23–2024/25 development evaluation. Manual runs default to `2022,2023,2024` unless a different list is supplied. The workflow stages the snapshot, runs the chronology-safe backtest, and exports JSON and CSV diagnostics. When it finishes, download the **openligadb-multi-season-backtests** artifact from that run; it contains each season's SQLite snapshot and reports, plus a sample-weighted combined JSON/CSV summary. Artifacts are retained for 14 days. Each manual run makes a lightweight last-change check and downloads the season only when the provider marker has changed. This is a manually rerunnable research workflow with one initial post-merge run; it is not a scheduled job.


## Forecast pipeline

The baseline includes an automated goal-rate estimate from API-Football team statistics. It uses home/away goals-for and goals-against averages, then shrinks small samples toward a documented 1.35 goals-per-team prior. This is a goal-based proxy, **not provider xG**. It requires competition coverage and enough home/away matches. A same-day fixture uses yesterday as the statistics cutoff to avoid same-day leakage.

Each new forecast snapshot also records local recent form for both teams. It uses only outcomes already stored in SQLite, restricted to the same provider league and season, with both match kickoff and result-recording timestamps strictly before forecast capture. This adds no provider API requests. Form is currently **descriptive context only**; it does not change expected-goal rates or probabilities. Empty form means no qualifying local results have been recorded, not that a team has no recent matches. See [the local-form rules](docs/local-form.md).

**Offline/manual mode:** the dashboard can also create an upcoming fixture from an official schedule URL and save the verification evidence without calling a provider. For a verified manual fixture, the dashboard can create a forecast from explicitly user-entered home/away expected-goal rates (0–10), with a cited statistics URL and method notes. These values are marked `manual_user_supplied_expected_goals`; they are not fetched, estimated or endorsed by the application. This path makes no API requests and should not be confused with the API-Football goal-average estimator.

After independently verifying a provider fixture, run:

```bash
python -m providers.build_forecast apifootball-123 --database legendary.sqlite3
```

For controlled experiments, the lower-level function still accepts caller-supplied expected goals:

```python
from engine.forecast import create_forecast

result = create_forecast(
    database_path="legendary.sqlite3",
    fixture_id="apifootball-123",
    snapshot_payload={"description": "documented pre-match inputs"},
    source_name="Official statistics source",
    source_url="https://official.example/stats",
    captured_at_utc="2026-12-16T12:00:00Z",
    home_lambda=1.35,
    away_lambda=0.95,
)
print(result)
```

The function rejects unverified fixtures and snapshots/forecasts at or after kickoff. Do not use example values as real team estimates.

## Scheduled daily research

After setting `API_FOOTBALL_KEY`, you can run the daily orchestration command manually from a scheduled host. The web app also supports an optional built-in scheduler when `ENABLE_DAILY_RESEARCH=true` is set; it runs once daily at 02:15 UTC when the app process is alive:

```bash
python -m jobs.daily_research --database /data/legendary.sqlite3 --fixture-days 3 --max-forecasts 20
```

It syncs a bounded fixture window, forecasts only independently verified upcoming fixtures, and checks recent completed results. Each forecast uses two team-statistics API calls; the daily job caps forecasts at 25 and recent result checks at 40 so the fixture sync + forecasts + results stay below the 100-request free-tier quota in the worst configured case. Newly imported fixtures still require independent official-source verification before forecasts can be created.

## Recording results and auditing

After a match has finished, record its final score from a documented source:

```bash
python -m audit.record_outcome apifootball-123 2 1 "Official league site" https://official.example/result
```

The audit report is available at `GET /api/audit`. It reports Brier score and log loss for eligible pre-kickoff forecasts only. Lower scores are better; these metrics do not by themselves establish betting value. Superseded forecasts are excluded so revised predictions do not inflate the evaluation sample; the report exposes per-metric sample counts and warns when the 1X2 sample is below 30. Treat small samples as preliminary, not proof of predictive skill. The audit also compares the model with a same-competition historical-frequency baseline using Laplace smoothing. For each forecast, only verified matches with both kickoff and result-recorded timestamps earlier than that forecast's kickoff are eligible; future results and same-time results are excluded. The baseline and model are scored on the same valid forecast samples. Only the latest saved forecast revision for each fixture is scored; earlier active revisions and explicitly superseded records are excluded so one match cannot inflate the sample count. A negative model-minus-baseline difference is better for Brier score and log loss. With no earlier history, neutral priors are used.

## Dashboard and security

- `GET /` — mobile-friendly dashboard
- `GET /api/health` — health status
- `GET /api/dashboard` — verified fixtures, forecasts and unverified review queue
- `POST /api/fixtures/manual` — create and verify an upcoming fixture from an official schedule source without a provider API call
- `POST /api/fixtures/{fixture_id}/forecast/manual` — save a research forecast from manually supplied expected-goal rates and cited method/source
- `POST /api/fixtures/{fixture_id}/verify` — submit the official source name and HTTPS URL after manually confirming a fixture
- `POST /api/fixtures/{fixture_id}/outcome` — record a completed score with an official HTTPS result source after full-time
- `GET /api/audit` — forecast performance report
- `GET /api/export/forecasts.csv` — authenticated CSV export of forecasts, probabilities, source provenance and recorded outcomes
- `GET /api/provider-usage` — authenticated current UTC-day API request count and remaining allowance

Set `DASHBOARD_USERNAME` and `DASHBOARD_PASSWORD` to enable HTTP Basic authentication. Set `ENABLE_DAILY_RESEARCH=true` to activate the in-process 02:15 UTC scheduler; it remains disabled unless explicitly enabled and an API key is present. In production, set `APP_ENV=production`; the app refuses dashboard access if credentials are missing. Keep credentials in the hosting provider's secret manager, never in Git.

## Container deployment

A Dockerfile is included. A production host must provide a persistent writable volume mounted at `/data`, set `APP_ENV=production`, and configure dashboard credentials as platform secrets. Set `API_FOOTBALL_KEY` only if provider sync is enabled. Without persistent storage, SQLite data can disappear on restart or redeploy. The Render workspace is connected, but no services have been created and no deployment has been performed. The checked-in Render blueprint is deliberately manual-deploy only (`autoDeployTrigger: "off"`) and keeps the daily provider scheduler disabled by default. It still specifies paid compute and persistent disk, so it is **not** a $0/month deployment and must remain undeployed under the current cost constraint.

## Remaining work

- [x] Collect venue-specific team goal statistics and derive transparent expected-goal estimates from verified pre-match inputs.
- [x] Cache dated team statistics with capture provenance; add a standalone recent-form aggregator.
- [x] Include local match-level form in forecast snapshots (descriptive only; probability integration requires separate validation).
- [x] Run a separate Bundesliga 2025/26 holdout evaluation (288 eligible forecasts); see [the OpenLigaDB evaluation](OPENLIGADB_EVALUATION.md).
- [ ] Investigate the Over 2.5 scoring and calibration regression found in the 2025/26 holdout.
- [ ] Add xG/xGA where competition coverage supports it, injuries and confirmed lineups.
- [x] Add automated result synchronization for completed API-Football fixtures.
- [x] Add probability calibration bins and model/competition-segment audit metrics.
- [ ] Re-run the full CI workflow on the current hardening branch; an earlier historical pass does not validate these later changes.
- [ ] Connect a persistent hosting target and deploy the dashboard. Render requires a paid web service for a persistent disk; the estimated smallest service is about $7/month plus $0.25/month for a 1 GB disk, subject to current pricing.
- [x] Add a daily orchestration command; it still needs a scheduled host, provider key and independently verified fixtures.
