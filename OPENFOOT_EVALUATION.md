# OpenFoot adapter evaluation (research-only)

This branch adds a read-only OpenFoot API v1 client and a data-quality validator.
It deliberately does not import provider data into the core database or create
forecasts yet. The initial evaluation must establish competition coverage,
response provenance, score completeness, stable IDs, and quota behaviour first.

Set `OPENFOOT_API_KEY` in your local environment (or private `.env`; never
commit the secret). The API key must remain server-side and must never be placed
in dashboard/browser JavaScript.

Example:

```bash
export OPENFOOT_API_KEY='your-secret-key'
python - <<'PY'
from providers.openfoot import OpenFootClient, validate_matches
client = OpenFootClient()
payload = client.matches('comp_premier_league_aze', '2026/27')
print(validate_matches(payload))
PY
```

The Starter plan includes fixtures/results and standings, with 5,000 requests
per month and a 60 requests/minute limit. xG shot maps, lineups, and live events
are not included in Starter. Availability varies by competition and source.
Always preserve the response's `meta` provenance/licensing data alongside
captured records. Never treat a successful HTTP response as proof that all
matches in a season are present.

The validator counts finished matches with valid non-negative integer scores,
flags missing required fields, detects duplicate match IDs, and reports
whether source metadata was supplied. It does not infer missing values or
repair inconsistent records.

No forecasts are produced by this adapter. OpenFoot records must remain
separate from the existing API-Football provider until team/competition identity
mapping, independent fixture verification, source licensing, and date-safe
feature construction have been reviewed.
