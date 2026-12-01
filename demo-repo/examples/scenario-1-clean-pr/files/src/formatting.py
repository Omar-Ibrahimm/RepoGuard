"""Helpers for displaying money."""


def format_price(amount: float) -> str:
    """Format an amount as dollars with two decimals, e.g. 1234.5 -> '$1,234.50'."""
    return f"${amount:,.2f}"
