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
