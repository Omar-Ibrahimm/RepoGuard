"""Checkout flow."""

from calculator import calculate_total


def checkout(prices: list[float]) -> float:
    """Return the order total using calculate_total."""
    line_totals = [price for price in prices if price > 0]
    return round(calculate_total(line_totals), 2)
