# Architecture

## Layout
- src/shop/pricing.py holds price maths (discounts, tax).
- src/shop/orders.py holds order statistics.
- Modules are pure functions with no I/O, so they are easy to test.

## Conventions
- Percentages are passed as whole numbers from 0 to 100 (20 means 20%).
- Tax rates are passed as fractions (0.18 means 18%).
