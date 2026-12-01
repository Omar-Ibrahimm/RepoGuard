"""Checkout flow for the demo shop."""

from calculator import apply_discount, calculate_total


def checkout(prices: list[float], discount_percent: float = 0) -> float:
    """Return the order total in dollars, rounded to cents."""
    subtotal = calculate_total(prices)
    return round(apply_discount(subtotal, discount_percent), 2)
