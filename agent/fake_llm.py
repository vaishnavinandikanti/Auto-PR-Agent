"""Scripted stand-in for a real model, so the whole pipeline runs offline.

It is NOT intelligent. It replays a fixed script for the sample app so you can
see the graph, the guardrails and the retry loop work without an API key.
The first patch is deliberately incomplete to trigger a retry.
"""
import json

PRICING_PARTIAL = '''"""Price calculations for the shop."""


def apply_discount(price: float, percent: float) -> float:
    """Return the price after a percentage discount (20 means 20% off)."""
    return round(price * (1 - percent / 100), 2)


def add_tax(price: float, rate: float = 0.18) -> float:
    """Return the price including tax."""
    return round(price * (1 + rate), 2)
'''

PRICING_FULL = '''"""Price calculations for the shop."""


def apply_discount(price: float, percent: float) -> float:
    """Return the price after a percentage discount (20 means 20% off)."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)


def add_tax(price: float, rate: float = 0.18) -> float:
    """Return the price including tax."""
    return round(price * (1 + rate), 2)
'''

ORDERS_FIXED = '''"""Order statistics."""
from typing import List


def average_order_value(totals: List[float]) -> float:
    """Average value of the given order totals (0.0 when there are none)."""
    if not totals:
        return 0.0
    return round(sum(totals) / len(totals), 2)


def largest_order(totals: List[float]) -> float:
    """Biggest order total, or 0.0 when there are no orders."""
    return max(totals) if totals else 0.0
'''


def _call(tool, **args):
    return json.dumps({"tool": tool, "args": args})


def _final(text):
    return json.dumps({"final": text})


SCRIPT = [
    # diagnose
    _call("search_docs", query="discount percent ZeroDivisionError empty list"),
    _call("read_file", path="src/shop/pricing.py"),
    _call("read_file", path="src/shop/orders.py"),
    _final("Two bugs. (1) apply_discount treats percent as a fraction but callers "
           "pass 0-100 (INC-12); it also needs range validation. (2) "
           "average_order_value divides by len(totals) and crashes on [] (INC-19); "
           "STYLE_GUIDE says aggregates return 0.0 when empty."),
    # patch attempt 1: only part of the discount bug
    _call("apply_patch", path="tests/test_pricing.py", new_content="def test_x(): pass\n"),
    _call("apply_patch", path="src/shop/pricing.py", new_content=PRICING_PARTIAL),
    _final("Divided percent by 100 in apply_discount."),
    # patch attempt 2: the rest
    _call("apply_patch", path="src/shop/pricing.py", new_content=PRICING_FULL),
    _call("apply_patch", path="src/shop/orders.py", new_content=ORDERS_FIXED),
    _final("Added range validation to apply_discount and the empty-list guard."),
]


class FakeLLM:
    def __init__(self):
        self.i = 0

    def chat(self, system, messages):
        out = SCRIPT[min(self.i, len(SCRIPT) - 1)]
        self.i += 1
        return out
