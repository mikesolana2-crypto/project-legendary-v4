from datetime import datetime, timezone

from audit.baseline import probabilities_from_history


def test_baseline_uses_only_same_competition_results_known_before_target_kickoff():
    target = datetime(2099, 1, 10, tzinfo=timezone.utc)
    history = [
        {"competition": "League", "kickoff": datetime(2099, 1, 1, tzinfo=timezone.utc),
         "recorded": datetime(2099, 1, 1, 3, tzinfo=timezone.utc), "home_goals": 2, "away_goals": 0},
        {"competition": "League", "kickoff": datetime(2099, 1, 8, tzinfo=timezone.utc),
         "recorded": datetime(2099, 1, 10, 1, tzinfo=timezone.utc), "home_goals": 0, "away_goals": 1},
        {"competition": "League", "kickoff": datetime(2099, 1, 10, tzinfo=timezone.utc),
         "recorded": datetime(2099, 1, 11, tzinfo=timezone.utc), "home_goals": 0, "away_goals": 0},
        {"competition": "Other", "kickoff": datetime(2099, 1, 1, tzinfo=timezone.utc),
         "recorded": datetime(2099, 1, 1, 3, tzinfo=timezone.utc), "home_goals": 0, "away_goals": 4},
    ]

    result = probabilities_from_history(history, "League", target)

    assert result["history_matches"] == 1
    assert result["home_win"] == 0.5
    assert result["draw"] == 0.25
    assert result["away_win"] == 0.25
    assert result["over_2_5"] == 1 / 3
    assert result["btts_yes"] == 1 / 3


def test_baseline_uses_neutral_priors_when_no_history_exists():
    result = probabilities_from_history([], "League", datetime(2099, 1, 10, tzinfo=timezone.utc))
    assert result["history_matches"] == 0
    assert result["home_win"] == result["draw"] == result["away_win"] == 1 / 3
    assert result["over_2_5"] == result["btts_yes"] == 0.5
