"""Checkout flow for the demo shop."""

from calculator import apply_discount, calculate_total
from formatting import format_price


def checkout(prices: list[float], discount_percent: float = 0) -> float:
    """Return the order total in dollars, rounded to cents."""
    subtotal = calculate_total(prices)
    return round(apply_discount(subtotal, discount_percent), 2)


def receipt(prices: list[float], discount_percent: float = 0) -> str:
    """Return a one-line, human-readable receipt for the order."""
    return f"Total: {format_price(checkout(prices, discount_percent))}"
