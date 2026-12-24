import math
import pytest

from engine.poisson import match_probabilities, poisson_pmf, score_matrix


def test_poisson_zero_rate():
    assert poisson_pmf(0, 0) == 1
    assert poisson_pmf(1, 0) == 0


def test_poisson_known_value():
    assert poisson_pmf(0, 1) == pytest.approx(math.exp(-1))


def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        poisson_pmf(-1, 1)
    with pytest.raises(ValueError):
        poisson_pmf(1, -0.1)
    with pytest.raises(ValueError):
        score_matrix(1, 1, 0)


def test_score_matrix_sums_to_one():
    matrix = score_matrix(1.45, 0.95)
    assert sum(map(sum, matrix)) == pytest.approx(1.0)


def test_probabilities_are_bounded_and_complementary():
    result = match_probabilities(1.45, 0.95)
    for key in ("home_win", "draw", "away_win", "over_2_5", "under_2_5", "btts_yes", "btts_no"):
        assert 0 <= result[key] <= 1
    assert result["home_win"] + result["draw"] + result["away_win"] == pytest.approx(1.0)
    assert result["over_2_5"] + result["under_2_5"] == pytest.approx(1.0)
    assert result["btts_yes"] + result["btts_no"] == pytest.approx(1.0)


def test_equal_rates_are_symmetric():
    result = match_probabilities(1.2, 1.2)
    assert result["home_win"] == pytest.approx(result["away_win"])


def test_top_scorelines_are_sorted_and_match_normalized_score_matrix():
    from engine.poisson import top_scorelines

    result = top_scorelines(1.45, 0.95, limit=5)
    assert len(result) == 5
    probabilities = [item["probability"] for item in result]
    assert probabilities == sorted(probabilities, reverse=True)
    assert result[0]["home_goals"] == 1
    assert result[0]["away_goals"] == 0
    assert all(0 <= value <= 1 for value in probabilities)


@pytest.mark.parametrize("limit", [0, 26, True, 1.5])
def test_top_scorelines_rejects_invalid_limit(limit):
    from engine.poisson import top_scorelines

    with pytest.raises(ValueError, match="limit"):
        top_scorelines(1.2, 0.8, limit=limit)


@pytest.mark.parametrize("rate", [0.0, 1.5, 5.0, 10.0])
def test_adaptive_cutoff_keeps_poisson_tail_small(rate):
    from engine.poisson import _adaptive_max_goals, poisson_pmf
    cutoff = _adaptive_max_goals(rate)
    tail = 1.0 - sum(poisson_pmf(i, rate) for i in range(cutoff + 1))
    assert tail <= 1e-10


def test_default_model_expands_cutoff_for_high_expected_goals():
    result = match_probabilities(9.5, 8.0)
    assert result["max_goals"] > 12
    assert result["method"] == "independent_poisson_adaptive_tail"
    assert result["tail_tolerance"] == 1e-12
    assert result["per_team_tail_tolerance"] == 5e-13
    assert result["home_win"] + result["draw"] + result["away_win"] == pytest.approx(1.0)


def test_explicit_truncation_remains_available_for_reproducibility():
    result = match_probabilities(1.45, 0.95, max_goals=12)
    assert result["max_goals"] == 12
    assert result["method"] == "independent_poisson_explicit_truncation"


@pytest.mark.parametrize("rate", [True, -1, float("nan"), float("inf"), 101, "1.2"])
def test_invalid_poisson_rates_are_rejected(rate):
    with pytest.raises(ValueError):
        poisson_pmf(0, rate)


def test_boolean_goal_count_is_rejected():
    with pytest.raises(ValueError):
        poisson_pmf(True, 1.0)


def test_explicit_score_matrix_cutoff_has_a_safe_upper_bound():
    with pytest.raises(ValueError, match="between 1 and 256"):
        score_matrix(1.2, 0.8, 257)
