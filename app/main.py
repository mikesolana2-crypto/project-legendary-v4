"""Authenticated research dashboard API with manual fixture verification and scheduler."""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field, StrictFloat, StrictInt
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from providers.verify_fixture import verify as verify_fixture_record
from providers.source_validation import valid_https_source
from audit.record_outcome import record as record_outcome_record
from engine.forecast import create_forecast
from providers.request_budget import DailyRequestBudget, RequestBudgetError

from audit.report import build_report
from audit.cross_provider import build_cross_provider_report
from database.storage import dashboard_data, initialize

DB_PATH = os.getenv("LEGENDARY_DB", "legendary.sqlite3")
OPENFOOT_STAGING_PATH = os.getenv("OPENFOOT_STAGING_DB", "openfoot-staging-full.sqlite3")
security = HTTPBasic(auto_error=False)
logger = logging.getLogger("legendary.scheduler")


def _safe_csv_cell(value):
    """Prefix spreadsheet formula-like text, including Unicode-whitespace prefixes."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _run_daily_research() -> None:
    """Scheduler callback; failures are logged without exposing secrets."""
    try:
        from jobs.daily_research import run
        result = run(DB_PATH)
        logger.info(
            "Daily research finished: forecasts_created=%s outcomes_recorded=%s",
            result.get("forecasts_created"),
            (result.get("outcome_sync") or {}).get("outcomes_recorded"),
        )
    except Exception:
        logger.exception("Daily research job failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize persistent storage at startup, never as an import side effect.
    initialize(DB_PATH)
    scheduler = None
    enabled = os.getenv("ENABLE_DAILY_RESEARCH", "false").lower() == "true"
    if enabled and os.getenv("API_FOOTBALL_KEY"):
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger

        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(
            _run_daily_research,
            CronTrigger(hour=2, minute=15, timezone="UTC"),
            id="legendary-daily-research",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
        scheduler.start()
        logger.info("Daily research scheduler enabled for 02:15 UTC.")
    elif enabled:
        logger.warning("Daily research scheduler requested but API_FOOTBALL_KEY is missing.")

    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)


app = FastAPI(
    title="Project Legendary V4",
    version="0.2.0",
    description="Research-only football forecast tracking.",
    lifespan=lifespan,
)


@app.middleware("http")
async def security_headers(request, call_next):
    """Apply baseline browser protections to success and error responses."""
    try:
        response = await call_next(request)
    except Exception:
        # Starlette's outer server-error handler would otherwise generate the
        # 500 response after this middleware has unwound, without these headers.
        logger.exception("Unhandled request error")
        response = JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "connect-src 'self'; object-src 'none'; frame-src 'none'; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
    )
    if request.url.path == "/" or request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def require_dashboard_auth(credentials: HTTPBasicCredentials | None = Depends(security)):
    expected_user = os.getenv("DASHBOARD_USERNAME")
    expected_password = os.getenv("DASHBOARD_PASSWORD")
    production = os.getenv("APP_ENV", "development").lower() == "production"
    if not expected_user or not expected_password:
        if production:
            raise HTTPException(status_code=503, detail="Dashboard authentication is not configured.")
        return True
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Dashboard credentials are required",
            headers={"WWW-Authenticate": "Basic"},
        )
    # compare_digest accepts bytes for arbitrary UTF-8 credentials; its str
    # variant rejects non-ASCII passwords and can turn valid logins into 500s.
    valid_user = secrets.compare_digest(
        credentials.username.encode("utf-8"), expected_user.encode("utf-8")
    )
    valid_password = secrets.compare_digest(
        credentials.password.encode("utf-8"), expected_password.encode("utf-8")
    )
    if not (valid_user and valid_password):
        raise HTTPException(
            status_code=401,
            detail="Invalid dashboard credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return True


class FixtureVerificationRequest(BaseModel):
    source_name: str = Field(min_length=2, max_length=200)
    source_url: str = Field(min_length=10, max_length=2048)
    notes: str = Field(default="", max_length=1000)


class OutcomeRequest(BaseModel):
    home_goals: StrictInt = Field(ge=0)
    away_goals: StrictInt = Field(ge=0)
    source_name: str = Field(min_length=2, max_length=200)
    source_url: str = Field(min_length=10, max_length=2048)


class ManualFixtureRequest(BaseModel):
    competition: str = Field(min_length=2, max_length=200)
    home_team: str = Field(min_length=2, max_length=200)
    away_team: str = Field(min_length=2, max_length=200)
    kickoff_utc: str = Field(min_length=20, max_length=40)
    source_name: str = Field(min_length=2, max_length=200)
    source_url: str = Field(min_length=10, max_length=2048)
    notes: str = Field(min_length=10, max_length=1000)


class ManualForecastRequest(BaseModel):
    home_lambda: StrictFloat | StrictInt = Field(ge=0, le=10, allow_inf_nan=False)
    away_lambda: StrictFloat | StrictInt = Field(ge=0, le=10, allow_inf_nan=False)
    source_name: str = Field(min_length=2, max_length=200)
    source_url: str = Field(min_length=10, max_length=2048)
    notes: str = Field(min_length=10, max_length=1000)


@app.post("/api/fixtures/{fixture_id}/verify", dependencies=[Depends(require_dashboard_auth)])
def verify_fixture_endpoint(fixture_id: str, request: FixtureVerificationRequest):
    try:
        evidence = verify_fixture_record(
            DB_PATH, fixture_id, request.source_name, request.source_url, request.notes
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "fixture_id": fixture_id,
        "verification_status": "verified",
        "verification": evidence,
    }


@app.post("/api/fixtures/manual", dependencies=[Depends(require_dashboard_auth)])
def create_manual_fixture_endpoint(request: ManualFixtureRequest):
    if not all(value.strip() for value in (
        request.competition, request.home_team, request.away_team,
        request.source_name, request.notes,
    )) or len(request.notes.strip()) < 10:
        raise HTTPException(status_code=400, detail="Fixture names, source and verification notes are required.")
    if request.home_team.strip().casefold() == request.away_team.strip().casefold():
        raise HTTPException(status_code=400, detail="Home and away teams must be different.")
    try:
        kickoff = datetime.fromisoformat(request.kickoff_utc.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="kickoff_utc must be an ISO-8601 timestamp.") from exc
    if kickoff.tzinfo is None or kickoff.utcoffset() is None:
        raise HTTPException(status_code=400, detail="kickoff_utc must include a timezone.")
    now = datetime.now(timezone.utc)
    if kickoff <= now:
        raise HTTPException(status_code=400, detail="Manual fixtures must be scheduled in the future.")
    source_url = request.source_url
    if not valid_https_source(request.source_name, source_url):
        raise HTTPException(status_code=400, detail="An official source name and valid HTTPS URL are required.")

    fixture_id = "manual-" + uuid.uuid4().hex
    kickoff_text = kickoff.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    retrieved = now.isoformat().replace("+00:00", "Z")
    try:
        with sqlite3.connect(DB_PATH) as db:
            # Serialize duplicate detection and insertion. A deferred read followed
            # by a write lets simultaneous requests both observe no matching row.
            db.execute("BEGIN IMMEDIATE")
            candidates = db.execute(
                """SELECT id, kickoff_utc FROM fixtures
                   WHERE lower(trim(competition))=lower(trim(?))
                     AND lower(trim(home_team))=lower(trim(?))
                     AND lower(trim(away_team))=lower(trim(?))""",
                (request.competition.strip(), request.home_team.strip(),
                 request.away_team.strip()),
            ).fetchall()
            for existing_id, existing_kickoff in candidates:
                try:
                    existing_time = datetime.fromisoformat(
                        existing_kickoff.replace("Z", "+00:00")
                    )
                except (AttributeError, TypeError, ValueError):
                    continue
                if existing_time.tzinfo is not None and existing_time.astimezone(timezone.utc) == kickoff:
                    raise HTTPException(status_code=409, detail="This fixture is already recorded.")
            db.execute(
                """INSERT INTO fixtures
                   (id, competition, home_team, away_team, kickoff_utc,
                    source_name, source_url, retrieved_at_utc, verification_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unverified')""",
                (fixture_id, request.competition.strip(), request.home_team.strip(),
                 request.away_team.strip(), kickoff_text, request.source_name.strip(),
                 source_url, retrieved),
            )
        evidence = verify_fixture_record(
            DB_PATH, fixture_id, request.source_name, source_url, request.notes
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "fixture_id": fixture_id,
        "verification_status": "verified",
        "verification": evidence,
    }


@app.post("/api/fixtures/{fixture_id}/forecast/manual", dependencies=[Depends(require_dashboard_auth)])
def create_manual_forecast_endpoint(fixture_id: str, request: ManualForecastRequest):
    if not request.source_name.strip() or len(request.notes.strip()) < 10:
        raise HTTPException(status_code=400, detail="A source name and meaningful method notes are required.")
    captured = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    snapshot = {
        "input_method": "manual_user_supplied_expected_goals",
        "notes": request.notes.strip(),
        "home_lambda": float(request.home_lambda),
        "away_lambda": float(request.away_lambda),
        "source_name": request.source_name.strip(),
        "source_url": request.source_url,
        "disclaimer": "Expected-goal rates were entered manually; they were not fetched or calculated by a provider.",
    }
    try:
        result = create_forecast(
            database_path=DB_PATH,
            fixture_id=fixture_id,
            snapshot_payload=snapshot,
            source_name=request.source_name,
            source_url=request.source_url,
            captured_at_utc=captured,
            home_lambda=float(request.home_lambda),
            away_lambda=float(request.away_lambda),
            model_version="manual-input-independent-poisson-adaptive-tail-0.2.0",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "fixture_id": fixture_id,
        "prediction_id": result["prediction_id"],
        "created_at_utc": result["created_at_utc"],
        "probabilities": result["probabilities"],
        "input_method": "manual_user_supplied_expected_goals",
    }


@app.post("/api/fixtures/{fixture_id}/outcome", dependencies=[Depends(require_dashboard_auth)])
def record_outcome_endpoint(fixture_id: str, request: OutcomeRequest):
    try:
        record_outcome_record(
            DB_PATH,
            fixture_id,
            request.home_goals,
            request.away_goals,
            request.source_name,
            request.source_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="An outcome is already recorded for this fixture.",
        ) from exc
    return {
        "fixture_id": fixture_id,
        "outcome": {
            "home_goals": request.home_goals,
            "away_goals": request.away_goals,
            "source_name": request.source_name.strip(),
            "source_url": request.source_url,
        },
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "research_only"}


@app.get("/api/dashboard", dependencies=[Depends(require_dashboard_auth)])
def dashboard():
    data = dashboard_data(DB_PATH)
    for prediction in data["predictions"]:
        raw_probabilities = prediction.pop("probabilities_json", None)
        try:
            parsed_probabilities = json.loads(raw_probabilities)
        except (TypeError, ValueError):
            parsed_probabilities = None
        # A single damaged legacy row must not take the entire dashboard offline.
        # Invalid data is withheld; it is never replaced with invented probabilities.
        if not isinstance(parsed_probabilities, dict):
            prediction["probabilities"] = {}
            prediction["probabilities_valid"] = False
        else:
            prediction["probabilities"] = parsed_probabilities
            prediction["probabilities_valid"] = True
    return data


@app.get("/api/audit", dependencies=[Depends(require_dashboard_auth)])
def audit():
    return build_report(DB_PATH)


@app.get("/api/provider-usage", dependencies=[Depends(require_dashboard_auth)])
def provider_usage():
    try:
        limit = int(os.getenv("API_FOOTBALL_DAILY_REQUEST_LIMIT", "100"))
        return DailyRequestBudget(DB_PATH, limit).usage()
    except (ValueError, RequestBudgetError) as exc:
        raise HTTPException(status_code=503, detail="Provider request usage is unavailable.") from exc


@app.get("/api/cross-provider", dependencies=[Depends(require_dashboard_auth)])
def cross_provider():
    return build_cross_provider_report(DB_PATH, OPENFOOT_STAGING_PATH)


@app.get("/api/export/forecasts.csv", dependencies=[Depends(require_dashboard_auth)])
def export_forecasts_csv():
    with sqlite3.connect(DB_PATH) as db:
        rows = db.execute(
            """SELECT p.id, f.id, f.competition, f.home_team, f.away_team,
                      f.kickoff_utc, p.created_at_utc, p.model_version,
                      p.home_lambda, p.away_lambda, p.probabilities_json,
                      ds.source_name, ds.source_url, ds.captured_at_utc,
                      ds.payload_json, o.home_goals, o.away_goals,
                      o.recorded_at_utc, o.source_name, o.source_url
               FROM predictions p
               JOIN fixtures f ON f.id=p.fixture_id
               LEFT JOIN data_snapshots ds ON ds.id=p.snapshot_id
               LEFT JOIN outcomes o ON o.fixture_id=f.id
               ORDER BY p.created_at_utc DESC"""
        ).fetchall()

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([
        "prediction_id", "fixture_id", "competition", "home_team", "away_team",
        "kickoff_utc", "forecast_created_at_utc", "model_version",
        "home_expected_goals", "away_expected_goals",
        "home_win_probability", "draw_probability", "away_win_probability",
        "over_2_5_probability", "under_2_5_probability",
        "btts_yes_probability", "btts_no_probability",
        "snapshot_source_name", "snapshot_source_url", "snapshot_captured_at_utc",
        "input_method", "outcome_home_goals", "outcome_away_goals",
        "outcome_recorded_at_utc", "outcome_source_name", "outcome_source_url",
    ])
    probability_keys = (
        "home_win", "draw", "away_win", "over_2_5", "under_2_5", "btts_yes", "btts_no"
    )
    for row in rows:
        try:
            probabilities = json.loads(row[10]) if row[10] else {}
        except (TypeError, ValueError):
            probabilities = {}
        try:
            snapshot = json.loads(row[14]) if row[14] else {}
        except (TypeError, ValueError):
            snapshot = {}
        input_method = (
            snapshot.get("input_method")
            if isinstance(snapshot, dict) and isinstance(snapshot.get("input_method"), str)
            else ("api_provider_statistics" if isinstance(snapshot, dict) and snapshot.get("provider") else "unspecified")
        )
        base = list(row[:10])
        probability_values = [
            probabilities.get(key) if isinstance(probabilities, dict) else None
            for key in probability_keys
        ]
        evidence = [row[11], row[12], row[13], input_method]
        outcome = list(row[15:20])
        writer.writerow([_safe_csv_cell(value) for value in base + probability_values + evidence + outcome])

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="legendary-forecasts.csv"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(require_dashboard_auth)])
def home():
    return Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
