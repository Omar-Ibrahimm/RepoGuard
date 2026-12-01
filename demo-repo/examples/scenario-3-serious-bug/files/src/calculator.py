"""Price calculations for the demo shop."""


def calculate_total(items: list[float], tax_rate: float) -> float:
    """Return the sum of the item prices including tax (tax_rate is a fraction, e.g. 0.08)."""
    return sum(items) * (1 + tax_rate)


def apply_discount(total: float, percent: float) -> float:
    """Return total reduced by percent."""
    if percent < 0:
        raise ValueError("percent must not be negative")
    return total * (1 - percent / 100)
