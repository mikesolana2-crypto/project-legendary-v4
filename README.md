# Project Legendary V4

A research-only football fixture analysis and prediction system. V4 is designed to produce timestamped, reproducible forecasts and measure them honestly after matches finish.

## Safety and scope

- Research and paper evaluation only. No sportsbook connections, deposits, wager placement, or automated betting.
- A probability is a model estimate, not a guarantee or betting recommendation.
- No prediction is produced when fixture identity or required input data cannot be verified.
- Historical performance is reported only from forecasts recorded before kickoff. Reconstructed post-match estimates are never counted as historical forecasts.

## Current components

- Independent Poisson score model and 1X2, totals and BTTS probabilities.
- SQLite schema for fixtures, source snapshots, forecasts and outcomes.
- Append-only prediction records enforced by database triggers.
- Strict fixture CSV intake with provenance and timestamp checks.
- Forecast scoring primitives (Brier score and log loss).
- FastAPI read-only dashboard, designed for mobile screens.
- GitHub Actions tests on pushes and pull requests.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. On Windows, activate with `.venv\\Scripts\\activate`.

## Importing fixtures

The CSV must include these columns:

```text
id,competition,home_team,away_team,kickoff_utc,source_name,source_url,retrieved_at_utc,verification_status
```

Timestamps must include a timezone (UTC is recommended); source URLs must use HTTPS. Only rows explicitly marked `verified` are accepted. This is a completeness/provenance gate, not proof that a source is authoritative. Only import fixtures after checking them against an official competition or club source.

```bash
python -m app.import_fixtures fixtures.csv
```

## Dashboard endpoints

- `GET /` — mobile-friendly dashboard
- `GET /api/health` — health status
- `GET /api/dashboard` — verified fixtures and recorded forecasts

The dashboard is empty until real, source-verified data is imported. It does not fabricate demo matches or predictions.

## Data integrity rules

- Store source name/URL and retrieval time for every imported record.
- Store kickoff in UTC.
- Reject ambiguous or unverified fixtures.
- Store model version, input snapshot ID, creation time and probabilities together.
- Never use post-match information to create a forecast labelled pre-match.
- Keep provider credentials in environment variables; never commit secrets.

## Not yet connected

There is no live fixture or statistics provider configured. A provider will be selected only after coverage, terms, rate limits and cost are reviewed. Automated scheduled collection and public hosting also require an approved provider and hosting configuration; no paid services or credentials are assumed.

## Roadmap

- [x] Independent Poisson baseline and probability tests
- [x] Append-only SQLite forecast log
- [x] Fixture CSV intake and provenance checks
- [x] Initial scoring functions
- [x] Read-only mobile dashboard
- [x] CI test workflow
- [ ] Authoritative live fixture/statistics provider
- [ ] Input snapshot capture and prediction creation pipeline
- [ ] Result ingestion and full Brier/log-loss/calibration reporting
- [ ] Scheduled collection and hosted dashboard
