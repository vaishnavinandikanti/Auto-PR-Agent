"""Order statistics."""
from typing import List


def average_order_value(totals: List[float]) -> float:
    """Average value of the given order totals."""
    return round(sum(totals) / len(totals), 2)


def largest_order(totals: List[float]) -> float:
    """Biggest order total, or 0.0 when there are no orders."""
    return max(totals) if totals else 0.0
