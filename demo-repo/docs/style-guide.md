# Python style guide

## General

- Type hints are required on every public function.
- Prefer small frozen dataclasses for value objects.
- Use `datetime.now(timezone.utc)`; never the naive `datetime.utcnow()`.
- Do not catch bare `Exception` in library code.

## Testing

- Tests use the standard library `unittest`; do not add third-party test dependencies.
- Test names should describe behaviour, for example `test_refund_larger_than_payment_is_rejected`.
