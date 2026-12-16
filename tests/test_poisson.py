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
