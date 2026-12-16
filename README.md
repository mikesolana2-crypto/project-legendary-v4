# Project Legendary V4

A research-only football fixture analysis and prediction system. V4 is designed to produce timestamped, reproducible forecasts and measure them honestly after matches finish.

## Safety and scope

- Research and paper evaluation only. No sportsbook connections, deposits, wager placement, or automated betting.
- A probability is a model estimate, not a guarantee or betting recommendation.
- No prediction is produced when fixture identity or required input data cannot be verified.
- Historical performance is reported only from forecasts recorded before kickoff. Reconstructed post-match estimates are never counted as historical forecasts.

## Initial architecture

1. **Fixture intake** — fixtures enter through a future data-provider adapter or a manually supplied, source-documented CSV.
2. **Verification gate** — require stable fixture IDs, teams, competition, kickoff time, source, and retrieval timestamp.
3. **Snapshot store** — preserve the exact inputs used for each forecast.
4. **Prediction engine** — independent Poisson baseline, with explicit assumptions and normalized 1X2, totals, and BTTS probabilities.
5. **Immutable forecast log** — forecasts are append-only; corrections are new records, never silent edits.
6. **Outcome audit** — score only forecasts timestamped before kickoff; report Brier score and log loss.

## Current status

The first implementation establishes the probability engine, SQLite schema, and tests. There is no live fixture feed yet, so this repository does not claim to provide live predictions. A provider will be selected only after coverage, terms, rate limits, and cost are reviewed.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest
```

On Windows, activate with `.venv\\Scripts\\activate`.

## Data integrity rules

- Store source URL/name and retrieval time for every imported snapshot.
- Store kickoff in UTC.
- Reject ambiguous or unverified fixtures.
- Record model version, input snapshot ID, creation time, and probabilities together.
- Never use post-match information to create a forecast labelled pre-match.
- Keep provider credentials in environment variables; never commit secrets.

## Roadmap

- [x] Independent Poisson baseline and probability tests
- [x] Append-only SQLite forecast log
- [ ] Source-verified fixture/provider adapter
- [ ] Result ingestion and pre-kickoff eligibility checks
- [ ] Brier score, log loss, and calibration reporting
- [ ] Mobile-friendly research dashboard
- [ ] Scheduled runs after provider and hosting choices are approved
