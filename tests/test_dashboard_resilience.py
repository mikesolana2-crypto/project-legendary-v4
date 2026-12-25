import sqlite3

import pytest
from fastapi import HTTPException

from app import main
from database.storage import initialize


def test_manual_fixture_duplicate_check_ignores_text_case(tmp_path, monkeypatch):
    path = str(tmp_path / "manual-fixtures.db")
    initialize(path)
    monkeypatch.setattr(main, "DB_PATH", path)
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures VALUES
               ('existing','Premier League','Arsenal','Chelsea',
                '2099-01-02T15:00:00Z','Official',
                'https://league.example/match','2098-12-31T00:00:00Z','unverified')"""
        )

    request = main.ManualFixtureRequest(
        competition=" premier league ",
        home_team="ARSENAL",
        away_team="chelsea",
        kickoff_utc="2099-01-02T15:00:00Z",
        source_name="Official League",
        source_url="https://league.example/match",
        notes="Checked against the official fixture listing.",
    )

    with pytest.raises(HTTPException) as error:
        main.create_manual_fixture_endpoint(request)

    assert error.value.status_code == 409
    assert "already recorded" in error.value.detail


def test_dashboard_optional_panels_do_not_gate_core_dashboard():
    from pathlib import Path

    html = (Path(__file__).resolve().parents[1] / "app" / "dashboard.html").read_text(
        encoding="utf-8"
    )
    assert "Promise.allSettled([" in html
    assert 'dashboardResult.status!=="fulfilled"' in html
    assert 'auditResult.status!=="fulfilled"' in html
    assert 'Cross-provider comparison is temporarily unavailable.' in html
    assert 'Usage endpoint temporarily unavailable' in html
