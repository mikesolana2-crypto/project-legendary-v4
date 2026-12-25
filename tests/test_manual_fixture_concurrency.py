from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import sqlite3

from fastapi import HTTPException

import app.main as main
from database.storage import initialize


def test_concurrent_manual_fixture_requests_create_only_one_record(tmp_path, monkeypatch):
    database = str(tmp_path / "concurrent-manual-fixture.sqlite3")
    initialize(database)
    monkeypatch.setattr(main, "DB_PATH", database)

    kickoff = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace("+00:00", "Z")
    request = main.ManualFixtureRequest.model_validate({
        "competition": "Premier League",
        "home_team": "Arsenal",
        "away_team": "Chelsea",
        "kickoff_utc": kickoff,
        "source_name": "Official League",
        "source_url": "https://league.example/fixtures/arsenal-chelsea",
        "notes": "Confirmed teams, competition and kickoff against the official fixture listing.",
    })
    start = Barrier(2)

    def submit():
        start.wait()
        try:
            main.create_manual_fixture_endpoint(request)
            return "created"
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))

    assert results.count("created") == 1
    assert results.count(409) == 1
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM fixture_verifications").fetchone()[0] == 1
