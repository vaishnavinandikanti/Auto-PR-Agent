# Style guide

## Errors and edge cases
- Functions that aggregate a collection (average, max, sum) return 0.0 for an
  empty collection. They never raise ZeroDivisionError.
- Validate inputs at the top of a function and raise ValueError with a clear message.

## Formatting
- Money values are rounded to 2 decimals with round(x, 2).
- Type hints on every public function. Docstring on every public function.
- Lines are at most 88 characters (ruff enforces this).

## Tests
- Tests are the specification. Fix the code, never the tests.
