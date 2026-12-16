import pytest

from shop.pricing import add_tax, apply_discount


def test_discount_twenty_percent():
    assert apply_discount(200, 20) == 160.0


def test_discount_zero_percent_changes_nothing():
    assert apply_discount(99.99, 0) == 99.99


def test_discount_rejects_out_of_range_percent():
    with pytest.raises(ValueError):
        apply_discount(100, 150)


def test_add_tax_default_rate():
    assert add_tax(100) == 118.0
