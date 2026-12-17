from datetime import datetime, timezone
import sqlite3

import pytest

from database.storage import initialize
from providers.local_form import local_form_report


def test_local_form_excludes_late_recorded_results(tmp_path):
    path = str(tmp_path / "test.db")
    initialize(path)
    with sqlite3.connect(path) as db:
        for fid, day, home, away in [
            ("target", "20", 1, 2), ("old", "10", 1, 3),
            ("late", "11", 4, 2)]:
            db.execute("INSERT INTO fixtures VALUES (?,?,?,?,?,?,?,?,?)",
                (fid, "League", str(home), str(away), f"2026-12-{day}T12:00:00Z",
                 "test", "https://example.com", "2026-12-01T00:00:00Z", "unverified"))
            db.execute("INSERT INTO provider_fixture_metadata VALUES (?,?,?,?,?)",
                       (fid, 39, 2026, home, away))
        db.execute("INSERT INTO outcomes VALUES (?,?,?,?,?,?)",
                   ("old", "2026-12-10T16:00:00Z", 2, 1, "test", "https://example.com"))
        db.execute("INSERT INTO outcomes VALUES (?,?,?,?,?,?)",
                   ("late", "2026-12-19T16:00:00Z", 1, 2, "test", "https://example.com"))
    cutoff = datetime(2026, 12, 18, tzinfo=timezone.utc)
    report = local_form_report(path, "target", cutoff)
    assert report["home"]["wins"] == 1
    assert report["away"]["matches"] == 0
    with pytest.raises(ValueError):
        local_form_report(path, "target", datetime(2026, 12, 21, tzinfo=timezone.utc))
    with pytest.raises(ValueError):
        local_form_report(path, "target", datetime(2026, 12, 18))
