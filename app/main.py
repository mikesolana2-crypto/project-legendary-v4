"""Read-only dashboard API. It does not place or recommend wagers."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from database.storage import dashboard_data, initialize
from audit.report import build_report

DB_PATH = os.getenv("LEGENDARY_DB", "legendary.sqlite3")
initialize(DB_PATH)
app = FastAPI(title="Project Legendary V4", version="0.1.0",
              description="Research-only football forecast tracking.")


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "research_only"}


@app.get("/api/dashboard")
def dashboard():
    data = dashboard_data(DB_PATH)
    for prediction in data["predictions"]:
        prediction["probabilities"] = json.loads(prediction.pop("probabilities_json"))
    return data


@app.get("/api/audit")
def audit():
    return build_report(DB_PATH)


@app.get("/", response_class=HTMLResponse)
def home():
    return Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
