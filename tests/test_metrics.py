import pytest
from audit.metrics import brier_score, binary_brier, log_loss


def test_multiclass_brier():
    assert brier_score([0.7, 0.2, 0.1], 0) == pytest.approx((0.3**2 + 0.2**2 + 0.1**2) / 3)


def test_log_loss():
    assert log_loss([0.7, 0.2, 0.1], 0) == pytest.approx(-__import__("math").log(0.7))


def test_binary_brier():
    assert binary_brier(0.8, True) == pytest.approx(0.04)


def test_reject_bad_probability_sum():
    with pytest.raises(ValueError):
        brier_score([0.6, 0.6], 0)


@pytest.mark.parametrize("value", [True, False, "0.5", float("nan"), float("inf"), -0.1, 1.1])
def test_metrics_reject_malformed_probability_values(value):
    with pytest.raises(ValueError):
        brier_score([value, 0.5], 0)


@pytest.mark.parametrize("index", [True, False, 1.5, "0", -1, 2])
def test_metrics_reject_invalid_outcome_indices(index):
    with pytest.raises(ValueError):
        brier_score([0.5, 0.5], index)


@pytest.mark.parametrize("epsilon", [True, 0, -1, 1, float("nan"), float("inf")])
def test_log_loss_rejects_invalid_epsilon(epsilon):
    with pytest.raises(ValueError):
        log_loss([0.5, 0.5], 0, epsilon=epsilon)


@pytest.mark.parametrize("actual", [1, 0, "yes", None])
def test_binary_brier_requires_boolean_outcome(actual):
    with pytest.raises(ValueError):
        binary_brier(0.5, actual)
