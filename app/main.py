"""Read-only dashboard API. It does not place or recommend wagers."""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from audit.report import build_report
from database.storage import dashboard_data, initialize

DB_PATH = os.getenv("LEGENDARY_DB", "legendary.sqlite3")
security = HTTPBasic()
initialize(DB_PATH)
app = FastAPI(title="Project Legendary V4", version="0.1.0",
              description="Research-only football forecast tracking.")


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


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(require_dashboard_auth)])
def home():
    return Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
