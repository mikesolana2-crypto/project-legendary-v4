"""Authenticated research dashboard API with manual fixture verification and scheduler."""
from __future__ import annotations

import json
import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, StrictInt
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from providers.verify_fixture import verify as verify_fixture_record
from audit.record_outcome import record as record_outcome_record
from providers.request_budget import DailyRequestBudget, RequestBudgetError

from audit.report import build_report
from audit.cross_provider import build_cross_provider_report
from database.storage import dashboard_data, initialize

DB_PATH = os.getenv("LEGENDARY_DB", "legendary.sqlite3")
OPENFOOT_STAGING_PATH = os.getenv("OPENFOOT_STAGING_DB", "openfoot-staging-full.sqlite3")
security = HTTPBasic()
logger = logging.getLogger("legendary.scheduler")
initialize(DB_PATH)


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


def require_dashboard_auth(credentials: HTTPBasicCredentials = Depends(security)):
    expected_user = os.getenv("DASHBOARD_USERNAME")
    expected_password = os.getenv("DASHBOARD_PASSWORD")
    production = os.getenv("APP_ENV", "development").lower() == "production"
    if not expected_user or not expected_password:
        if production:
            raise HTTPException(status_code=503, detail="Dashboard authentication is not configured.")
        return True
    valid_user = secrets.compare_digest(credentials.username, expected_user)
    valid_password = secrets.compare_digest(credentials.password, expected_password)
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
        prediction["probabilities"] = json.loads(prediction.pop("probabilities_json"))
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


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(require_dashboard_auth)])
def home():
    return Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
