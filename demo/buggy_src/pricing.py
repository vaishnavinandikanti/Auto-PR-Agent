"""Price calculations for the shop."""


def apply_discount(price: float, percent: float) -> float:
    """Return the price after a percentage discount (20 means 20% off)."""
    return round(price * (1 - percent), 2)


def add_tax(price: float, rate: float = 0.18) -> float:
    """Return the price including tax."""
    return round(price * (1 + rate), 2)
