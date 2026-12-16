from data.verification import verify_fixture_record

GOOD = {
    "id": "demo-001", "competition": "Example League",
    "home_team": "Alpha FC", "away_team": "Beta FC",
    "kickoff_utc": "2027-01-01T15:00:00Z",
    "source_name": "Example official source",
    "source_url": "https://example.com/fixture/demo-001",
    "retrieved_at_utc": "2026-12-16T19:00:00Z",
    "verification_status": "verified",
}


def test_valid_fixture_record():
    assert verify_fixture_record(GOOD) == (True, [])


def test_unverified_fixture_is_rejected():
    row = {**GOOD, "verification_status": "unverified"}
    valid, errors = verify_fixture_record(row)
    assert not valid
    assert "fixture_not_marked_verified" in errors


def test_same_team_is_rejected():
    row = {**GOOD, "away_team": "Alpha FC"}
    valid, errors = verify_fixture_record(row)
    assert not valid
    assert "same_home_and_away_team" in errors
