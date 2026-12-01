"""Price calculations for the demo shop."""


def calculate_total(items: list[float]) -> float:
    """Return the sum of the item prices."""
    return sum(items)


def apply_discount(total: float, percent: float) -> float:
    """Return total reduced by percent (0-100)."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return total * (1 - percent / 100)
