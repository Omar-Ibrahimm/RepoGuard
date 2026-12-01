import pytest

from checkout import checkout


def test_checkout_sums_prices():
    assert checkout([10.0, 5.5]) == 15.5


def test_checkout_applies_discount():
    assert checkout([100.0], discount_percent=10) == 90.0


@pytest.mark.parametrize("percent", [-1, 101])
def test_checkout_rejects_invalid_discount(percent):
    with pytest.raises(ValueError):
        checkout([10.0], discount_percent=percent)
