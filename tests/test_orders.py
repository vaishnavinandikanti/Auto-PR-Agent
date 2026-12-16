from shop.orders import average_order_value, largest_order


def test_average_order_value():
    assert average_order_value([10, 20, 30]) == 20.0


def test_average_of_no_orders_is_zero():
    assert average_order_value([]) == 0.0


def test_largest_order():
    assert largest_order([5, 50, 7]) == 50
    assert largest_order([]) == 0.0
