# V4 Safety Hardening Review Notes

Branch: `safety/audit-hardening-2026-12-24`

This branch is an isolated proposal. It is not merged into `main`, and no production deployment has been performed.

## Changes

- Move SQLite initialization from module import to FastAPI application startup.
- Add baseline browser security headers, a restrictive same-origin content policy (including blocking embedded objects and nested frames), and no-store response caching for the dashboard and API.
- Convert unhandled request exceptions into a generic 500 response inside the security middleware so those responses receive the same headers and do not expose exception text to clients.
- Validate stored verification and result evidence URLs again in the browser before rendering links; only HTTPS URLs without embedded credentials become clickable, including legacy database rows.
- Replace the fixed 12-goal default score cutoff with an adaptive Poisson cutoff. A Chernoff bound limits the omitted upper tail to at most 5e-13 per team, with a union bound of at most 1e-12 for the two-team score matrix. Explicit fixed cutoffs remain available for reproducibility.
- Version newly generated default/manual forecasts as adaptive-tail model 0.2.0; prior saved forecasts retain their original model version.
- Add database triggers preventing fixture identity/provenance edits or verification downgrades after a forecast or outcome exists.
- Validate provider response shapes, allowed endpoints, positive bounded IDs, timezone-aware kickoffs, UTC date consistency, distinct teams, season bounds, and text lengths before accepting provider fixtures.
- Add shared HTTPS evidence validation, rejecting missing hosts, embedded credentials, malformed ports and whitespace.
- Tighten Brier/log-loss input validation.
- Disable Render auto-deploy and the daily provider scheduler by default. The Render blueprint still specifies paid compute and persistent storage and is not compatible with the current $0/month constraint.

## Added regression coverage

- Adaptive Poisson tail bounds, high-rate cutoffs, explicit legacy truncation and invalid inputs.
- Provider payload shape and fixture validation.
- Fixture identity/provenance immutability and verification downgrade protection.
- Import-time database side-effect prevention.
- Security response headers and CSP embed restrictions, including a simulated unhandled exception.
- Dashboard evidence-link URL validation for verification and outcome records.
- Render blueprint safety assertion syntax.
- HTTPS source validation.
- Strict scoring-metric inputs.
- Manual-only Render deployment and scheduler defaults.

## Validation status and limitations

- The GitHub Actions workflow run observed during this work was recorded as failed at commit `33ab7ec`; GitHub's job-log artifact was unavailable, so the failure cause could not be established.
- The current branch head is newer than that run. The full test suite, dashboard JavaScript check, Docker build and container smoke test have **not** been executed against the current head. Newly added regression tests have been inspected but not run.
- GitHub Actions usage was already exhausted. Do not infer that the current changes pass CI.
- No merge, production deploy, provider API request or paid service change was performed.
- Before merging, run the full workflow on the current branch when Actions minutes are available. Review the CSP against the deployed dashboard and confirm HTTPS termination before using HTTP Basic authentication.
