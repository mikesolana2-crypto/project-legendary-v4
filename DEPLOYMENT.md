# Deployment checklist

## Render connection

The Render workspace is connected, but Render cannot yet read this private GitHub repository. In Render, open **Account Settings → Git Deployment Credentials**, connect GitHub, and grant access to:

`mikesolana2-crypto/project-legendary-v4`

Then retry creating the Blueprint from the repository's `render.yaml` on branch `main`.

## Resources in the Blueprint

The Blueprint defines one Docker web service in Frankfurt:

- Compute: `0.5c-512mb` (0.5 CPU, 512 MB RAM)
- Persistent disk: 1 GB mounted at `/data`
- One instance (required for this SQLite + persistent-disk design)
- Health check: `/api/health`
- Auto-deploy only after GitHub checks pass
- Daily research scheduler enabled, but it will remain inactive until `API_FOOTBALL_KEY` is added

The current Render pricing page lists the smallest paid web compute at approximately **$7/month** and persistent SSD storage at **$0.25/GB/month**. For this configuration, budget approximately **$7.25/month**, before taxes or any other usage. Confirm the live estimate in Render's Blueprint plan before approving. No service has been created or billed.

## API request budget

`API_FOOTBALL_DAILY_REQUEST_LIMIT` defaults to 100 and may be lowered to preserve headroom. The request counter and global 10-requests/minute pacing state are stored in the same persistent SQLite database at `/data/legendary.sqlite3`. Keep the persistent disk attached across restarts and redeploys; losing the database also loses the local usage history.

## Required secrets

During the first Blueprint sync, Render will ask for:

- `DASHBOARD_USERNAME`
- `DASHBOARD_PASSWORD`

After deployment, add `API_FOOTBALL_KEY` in the service's Environment settings. Do not paste it into chat or commit it to GitHub. The daily scheduler checks for this key and will not start without it.

## After deployment

1. Confirm the deploy is live and `/api/health` returns `{"status":"ok","mode":"research_only"}`.
2. Confirm the dashboard prompts for HTTP Basic authentication.
3. Confirm the service's database path is `/data/legendary.sqlite3`.
4. Add the API key and confirm the scheduler log reports that it is enabled.
5. Import fixtures, verify them against official competition/club sources, and only then allow forecasts.

The system is research-only. It has no sportsbook connection, betting account access, deposit flow, or wager execution.
