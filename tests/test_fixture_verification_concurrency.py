from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import sqlite3
from threading import Barrier

from database.storage import initialize
from providers.verify_fixture import verify


def test_concurrent_verification_requests_record_one_evidence_item(tmp_path):
    database = str(tmp_path / "concurrent-verification.sqlite3")
    initialize(database)
    kickoff = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(database) as db:
        db.execute(
            """INSERT INTO fixtures
               (id, competition, home_team, away_team, kickoff_utc, source_name,
                source_url, retrieved_at_utc, verification_status)
               VALUES ('fx', 'League', 'Home', 'Away', ?, 'Provider',
                       'https://provider.example/fx', '2026-12-20T12:00:00Z',
                       'unverified')""",
            (kickoff,),
        )

    start = Barrier(2)

    def submit():
        start.wait()
        try:
            verify(
                database,
                "fx",
                "Official League",
                "https://league.example/fixtures/fx",
                "Confirmed teams and kickoff against the official fixture listing.",
            )
            return "verified"
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))

    assert results.count("verified") == 1
    assert results.count("fixture_already_verified") == 1
    with sqlite3.connect(database) as db:
        assert db.execute(
            "SELECT verification_status FROM fixtures WHERE id='fx'"
        ).fetchone()[0] == "verified"
        assert db.execute(
            "SELECT COUNT(*) FROM fixture_verifications WHERE fixture_id='fx'"
        ).fetchone()[0] == 1
