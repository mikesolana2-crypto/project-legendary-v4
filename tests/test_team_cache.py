from datetime import datetime, timezone
import pytest
from providers.team_cache import cached_team_statistics


class Client:
    def __init__(self):
        self.calls = 0

    def team_statistics(self, *args):
        self.calls += 1
        return {"response": {"team": args[2]}}


def test_cache_reuses_only_matching_cutoff(tmp_path):
    client = Client()
    db = str(tmp_path / "cache.db")
    clock = lambda: datetime(2026, 12, 17, tzinfo=timezone.utc)
    first = cached_team_statistics(db, client, 1, 2026, 4, "2026-12-15", clock)
    second = cached_team_statistics(db, client, 1, 2026, 4, "2026-12-15", clock)
    third = cached_team_statistics(db, client, 1, 2026, 4, "2026-12-16", clock)
    assert first[0] == second[0]
    assert first[2] is False and second[2] is True and third[2] is False
    assert client.calls == 2


def test_rejects_current_day(tmp_path):
    with pytest.raises(ValueError, match="cutoff_must_be_before_today"):
        cached_team_statistics(str(tmp_path / "cache.db"), Client(), 1, 2026, 4,
                               "2026-12-17", lambda: datetime(2026, 12, 17, tzinfo=timezone.utc))
