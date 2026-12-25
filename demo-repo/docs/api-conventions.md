# API conventions

## Resources

- Paths are plural nouns: `/payments`, `/payments/{payment_id}/refunds`.
- Handlers must take a `Request` and return a `Response`; never return a bare dict from a handler.
- Creating a resource must return 201 with the resource in the body and a `Location` header.

## Errors

- Every error response must be problem+json built with `errors.problem()` or `ProblemError` (ADR-0004).
- Use 404 for unknown resources and 422 for validation or business-rule failures; never 400 for a well-formed request.

## Money

- Amounts in JSON must be decimal strings with a `currency` field (`{"amount": "12.50", "currency": "INR"}`), never JSON numbers.

## Tests

- Every new handler must have tests for the success path and at least one error path.
