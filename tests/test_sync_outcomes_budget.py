import pytest

from audit.sync_outcomes import sync


def test_sync_outcomes_zero_budget_makes_no_provider_calls(tmp_path):
    class NeverCallClient:
        def fixture_by_id(self, fixture_id):
            pytest.fail("A zero request budget must not call the provider")

    result = sync(str(tmp_path / "empty.db"), NeverCallClient(), max_checks=0)
    assert result == {
        "checked": 0,
        "outcomes_recorded": 0,
        "still_pending": 0,
        "identity_mismatches": 0,
        "budget_exhausted": False,
    }


@pytest.mark.parametrize("limit", [-1, 41, True, 1.5])
def test_sync_outcomes_rejects_invalid_check_budget(tmp_path, limit):
    with pytest.raises(ValueError, match="max_checks"):
        sync(str(tmp_path / "invalid.db"), client=object(), max_checks=limit)
