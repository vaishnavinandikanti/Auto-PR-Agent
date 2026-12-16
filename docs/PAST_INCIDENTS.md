# Past incidents

## INC-12 Discounts applied 100x too large
A caller passed percent=20 to apply_discount, but the code treated it as a
fraction, so prices went negative. Root cause: percent was used without dividing
by 100. Fix: divide by 100 and reject values outside 0 to 100 with ValueError.

## INC-19 Dashboard crashed on a new store
average_order_value divided by len(totals) and crashed with ZeroDivisionError
for a store with no orders yet. Fix: return 0.0 when the list is empty.
