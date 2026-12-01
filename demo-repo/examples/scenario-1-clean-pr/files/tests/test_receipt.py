from checkout import receipt
from formatting import format_price


def test_format_price_adds_symbol_and_two_decimals():
    assert format_price(5) == "$5.00"


def test_format_price_uses_thousands_separator():
    assert format_price(1234.5) == "$1,234.50"


def test_receipt_shows_discounted_total():
    assert receipt([100.0, 100.0], discount_percent=25) == "Total: $150.00"
