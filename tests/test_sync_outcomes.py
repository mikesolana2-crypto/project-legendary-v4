import sqlite3
from datetime import datetime, timedelta, timezone

from audit.sync_outcomes import sync
from database.storage import initialize


def test_sync_records_only_completed_scores(tmp_path):
    path = str(tmp_path / "outcomes.db")
    initialize(path)
    kickoff = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO fixtures VALUES
            ('apifootball-77','League','Home','Away',?,
             'Official','https://official.example/f','2019-12-31T12:00:00Z','verified')""", (kickoff,))
        db.execute("""INSERT INTO provider_fixture_metadata
            VALUES ('apifootball-77', 39, 2020, 10, 20)""")

    class FakeClient:
        def fixture_by_id(self, fixture_id):
            assert fixture_id == 77
            return {"response": [{
                "fixture": {"status": {"short": "FT"}},
                "goals": {"home": 2, "away": 1},
            }]}

    result = sync(path, FakeClient())
    assert result == {"checked": 1, "outcomes_recorded": 1, "still_pending": 0}
    with sqlite3.connect(path) as db:
        score = db.execute(
            "SELECT home_goals, away_goals FROM outcomes WHERE fixture_id='apifootball-77'"
        ).fetchone()
    assert score == (2, 1)
