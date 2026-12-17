import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from audit.record_outcome import record
from database.storage import initialize


@pytest.mark.parametrize("home_goals,away_goals", [(True, 1), (1, False), (1.5, 2)])
def test_record_rejects_non_integer_scores(tmp_path, home_goals, away_goals):
    path = str(tmp_path / "outcome.db")
    initialize(path)
    kickoff = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(path) as db:
        db.execute(
            """INSERT INTO fixtures VALUES
               ('fx-1','League','Home','Away',?,'Official',
                'https://official.example/fx-1','2019-12-31T12:00:00Z','verified')""",
            (kickoff,),
        )

    with pytest.raises(ValueError, match="goals must be integers"):
        record(path, "fx-1", home_goals, away_goals,
               "Official result", "https://official.example/result")
