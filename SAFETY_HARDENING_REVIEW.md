# V4 Safety Hardening Review Notes

Branch: `safety/audit-hardening-2026-12-24`

This branch is an isolated proposal. It is not merged into `main`, and no production deployment has been performed.

## Changes

- Move SQLite initialization from module import to FastAPI application startup.
- Add baseline browser security headers, a restrictive same-origin content policy (including blocking embedded objects and nested frames), and no-store response caching for the dashboard and API.
- Convert unhandled request exceptions into a generic 500 response inside the security middleware so those responses receive the same headers and do not expose exception text to clients.
- Validate every stored evidence URL again in the browser before rendering verification, outcome, recorded-forecast, or watchlist links; only HTTPS URLs without embedded credentials become clickable, including legacy database rows.
- Percent-encode apostrophes in fixture identifiers before embedding them in inline dashboard handlers, preventing malformed or executable JavaScript when legacy IDs contain quote characters.
- Make the provider request limiter fail closed on a backwards system-clock jump instead of entering an unbounded wait loop.
- Validate and trim provider API keys at construction; keep arbitrary network/parser exception details out of surfaced provider errors.
- Expand `.dockerignore` to exclude SQLite journal/sidecar files, local logs and private key files from Docker image layers.
- Expose forecast lifecycle status to dashboard rendering and exclude superseded forecasts from the upcoming research watchlist; treat null/missing market probabilities as unavailable rather than numeric zero.
- Use UTF-8 byte comparisons for constant-time HTTP Basic credential checks so non-ASCII usernames/passwords do not cause runtime errors.
- Require actual finite JSON numbers in the dashboard for market probabilities and scoreline probabilities; malformed strings, booleans, nulls and out-of-range values are withheld instead of coerced or clamped.
- Replace the fixed 12-goal default score cutoff with an adaptive Poisson cutoff. A Chernoff bound limits the omitted upper tail to at most 5e-13 per team, with a union bound of at most 1e-12 for the two-team score matrix. Explicit fixed cutoffs remain available for reproducibility.
- Version newly generated default/manual forecasts as adaptive-tail model 0.2.0; prior saved forecasts retain their original model version.
- Add database triggers preventing fixture identity/provenance edits or verification downgrades after a forecast or outcome exists.
- Validate provider response shapes, allowed endpoints, positive bounded IDs, timezone-aware kickoffs, UTC date consistency, distinct teams, season bounds, and text lengths before accepting provider fixtures.
- Add shared HTTPS evidence validation, rejecting missing hosts, embedded credentials, malformed ports and whitespace.
- Tighten Brier/log-loss input validation.
- Escape spreadsheet formula-like CSV text after all leading whitespace, including Unicode and control whitespace, and cover the helper with regression tests.
- Make provider fixture metadata append-only and reject invalid league/season/team identifiers at the database boundary.
- Add duplicate-key guards to append-only verification, snapshot, prediction, outcome and provider-metadata tables so `INSERT OR REPLACE` cannot silently rewrite existing audit records.
- Serialize manual fixture duplicate detection with `BEGIN IMMEDIATE`, preventing concurrent requests from both passing a deferred read before inserting duplicate fixtures.
- Serialize fixture verification status checks and evidence writes with `BEGIN IMMEDIATE`, preventing concurrent verification requests from recording multiple evidence rows for one fixture.
- Disable Render auto-deploy and the daily provider scheduler by default. The Render blueprint still specifies paid compute and persistent storage and is not compatible with the current $0/month constraint.

## Added regression coverage

- Adaptive Poisson tail bounds, high-rate cutoffs, explicit legacy truncation and invalid inputs.
- Provider payload shape and fixture validation.
- Fixture identity/provenance immutability and verification downgrade protection.
- Import-time database side-effect prevention.
- Security response headers and CSP embed restrictions, including a simulated unhandled exception.
- Dashboard evidence-link URL validation for verification, outcome, recorded forecast and watchlist records.
- Safe fixture identifier encoding for inline JavaScript handlers.
- Provider request-budget clock rollback behavior and provider key/error handling.
- Docker build-context exclusions for local data and credentials.
- Unicode dashboard authentication, active-only watchlist candidate filtering and strict numeric probability rendering.
- CSV formula-injection escaping across Unicode/control whitespace and append-only provider metadata / replace-style write protection.
- Render blueprint safety assertion syntax.
- HTTPS source validation.
- Strict scoring-metric inputs.
- Manual-only Render deployment and scheduler defaults.
- Concurrent manual fixture creation and concurrent fixture verification.

## Newly confirmed database integrity gap

The `fixtures_verified_requires_evidence` trigger only runs on `UPDATE OF verification_status`. It does not run when a fixture row is inserted with `verification_status='verified'`. The normal application creation paths currently insert fixtures as unverified and then record evidence through the verification function, but the database itself does not enforce that invariant for direct SQL/import paths. A verified row can therefore be inserted without a corresponding `fixture_verifications` row and subsequently qualify for forecast creation.

Before treating the evidence gate as a database-level guarantee, add a `BEFORE INSERT ON fixtures` trigger that rejects an initially verified row, or otherwise redesign the insertion workflow so evidence and verified status are established atomically. Add a regression test that attempts a direct verified insert without evidence and expects an integrity error. Audit test fixtures/helpers that currently insert verified rows directly; they may need to create an unverified fixture and attach evidence before promotion. This finding is confirmed by inspection of `database/schema.sql` and `engine/forecast.py`; no runtime exploit test has been run.

## Validation status and limitations

- Code snapshot reviewed before the documentation-only status updates: `204d41f47a6acdfc6b730ce675b870cdf1c778cf`. The `main` branch was at `410fba1a51286a92137fa2be51b017b2d96be985`.
- At that code snapshot, GitHub compare reported the safety branch was **104 commits ahead of main and 0 behind**. It is an accumulated feature/hardening branch, not a small patch branch; merging it would bring the full accumulated history. Subsequent review-note-only commits add documentation, not application code. Do not open or merge a PR until the full diff and intended commit history are reviewed.
- The current test workflow triggers on pushes to `main`, pull requests, and explicit manual dispatch; it deliberately does not run on safety-branch pushes. No CI check is attached to the current head.
- A historical Actions run on 24 December (`51627630311`, commit `390327e5dcde3f7185b6856fe63ae7300511c533`) failed in its `pytest` job after a few seconds. GitHub did not return step details, and the job-log download returned a missing-blob response. This does not establish that pytest assertions failed.
- The full test suite, dashboard JavaScript check, Docker build and container smoke test have **not** been verified against the current branch head. All recently added regression tests, including the two concurrency tests, have been inspected but not run.
- Do not infer that the current changes pass CI. Runtime validation remains a launch blocker.
- No merge, production deploy, provider API request or paid service change was performed.
- Before merging, review the complete accumulated diff, fix the verified-insert evidence gap, then run the full workflow on the intended merge candidate when Actions minutes are available. Review the CSP against the deployed dashboard and confirm HTTPS termination before using HTTP Basic authentication.
