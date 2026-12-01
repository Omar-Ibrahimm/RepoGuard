"""Checkout flow for the demo shop."""

from calculator import apply_discount, calculate_total
from shipping import calc


def checkout(prices: list[float], discount_percent: float = 0, weight=1, zone=None) -> float:
    """Return the order total in dollars, rounded to cents.

    Shipping is added only when a zone is given.
    """
    subtotal = calculate_total(prices)
    total = round(apply_discount(subtotal, discount_percent), 2)
    if zone:
        total = round(total + calc(weight, zone), 2)
    return total
