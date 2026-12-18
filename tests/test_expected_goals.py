import pytest

from engine.expected_goals import estimate_expected_goals


def stats(home_played, away_played, scored_home, conceded_home, scored_away, conceded_away):
    return {
        "fixtures": {"played": {"home": home_played, "away": away_played}},
        "goals": {
            "for": {"average": {"home": str(scored_home), "away": str(scored_away)}},
            "against": {"average": {"home": str(conceded_home), "away": str(conceded_away)}},
        },
    }


def test_estimator_uses_venue_rates_and_shrinkage():
    home = stats(10, 8, 2.0, 0.8, 1.0, 1.2)
    away = stats(7, 9, 1.1, 1.4, 1.5, 1.8)
    result = estimate_expected_goals(home, away)
    assert result["home_lambda"] == pytest.approx(((2.0 + 1.8) / 2 * 10 / 18) + 1.35 * 8 / 18)
    assert result["away_lambda"] == pytest.approx(((1.5 + 0.8) / 2 * 9 / 17) + 1.35 * 8 / 17)
    assert result["method"] == "venue_goal_average_mean_with_linear_shrinkage"


def test_estimator_rejects_missing_venue_sample():
    home = stats(0, 8, 2.0, 0.8, 1.0, 1.2)
    away = stats(7, 9, 1.1, 1.4, 1.5, 1.8)
    with pytest.raises(ValueError, match="insufficient_home_away_sample"):
        estimate_expected_goals(home, away)


def test_estimator_rejects_missing_statistics():
    with pytest.raises(ValueError):
        estimate_expected_goals({}, {})


@pytest.mark.parametrize("value", [True, False])
def test_estimator_rejects_boolean_goal_averages(value):
    home = stats(10, 8, 2.0, 0.8, 1.0, 1.2)
    away = stats(7, 9, 1.1, 1.4, 1.5, 1.8)
    home["goals"]["for"]["average"]["home"] = value
    with pytest.raises(ValueError, match="missing_or_invalid_goals_for_average_home"):
        estimate_expected_goals(home, away)


@pytest.mark.parametrize("value", [True, 1.5, "10"])
def test_estimator_rejects_non_integer_played_counts(value):
    home = stats(10, 8, 2.0, 0.8, 1.0, 1.2)
    away = stats(7, 9, 1.1, 1.4, 1.5, 1.8)
    home["fixtures"]["played"]["home"] = value
    with pytest.raises(ValueError, match="missing_or_invalid_played_home"):
        estimate_expected_goals(home, away)


@pytest.mark.parametrize("value", [True, 1.5, -1])
def test_estimator_rejects_invalid_prior_match_count(value):
    home = stats(10, 8, 2.0, 0.8, 1.0, 1.2)
    away = stats(7, 9, 1.1, 1.4, 1.5, 1.8)
    with pytest.raises(ValueError, match="prior_matches_must_be_non_negative_integer"):
        estimate_expected_goals(home, away, prior_matches=value)


@pytest.mark.parametrize("value", [True, False])
def test_estimator_rejects_boolean_prior_goal_value(value):
    home = stats(10, 8, 2.0, 0.8, 1.0, 1.2)
    away = stats(7, 9, 1.1, 1.4, 1.5, 1.8)
    with pytest.raises(ValueError, match="missing_or_invalid_prior_goals"):
        estimate_expected_goals(home, away, prior_goals=value)
