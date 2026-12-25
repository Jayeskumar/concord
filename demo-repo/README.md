# ledgerlite

A tiny payments ledger, written for the Concord demo: small enough to read in five
minutes, real enough that coding agents can get it wrong.

- Python 3.11, standard library only. Code in `src/ledgerlite/`, tests in `tests/`.
- Run the tests: `python -m unittest discover -s tests -t .`
- Architecture decisions: `docs/adr/`. API rules: `docs/api-conventions.md`.
  Python style: `docs/style-guide.md`.

## What it does

`PaymentsAPI.handle(Request)` routes framework-free HTTP-style requests:

| Method | Path | Result |
|---|---|---|
| POST | `/payments` | record a captured payment (`{"account": "acct_1", "amount": "12.50", "currency": "INR"}`) |
| GET | `/payments/{payment_id}` | read one payment |

Refunds are not implemented yet. That is the feature the demo agents build.
