# Task: refunds (paste this, unchanged, into every run)

Implement refunds in ledgerlite.

- `POST /payments/{payment_id}/refunds` with a JSON body such as `{"amount": "5.00"}` refunds
  part or all of a captured payment and responds 201 with the refund.
- A refund may not exceed what is still refundable on that payment (respond 422).
- Refunding an unknown payment responds 404.
- `GET /payments/{payment_id}` shows how much of the payment has been refunded so far.
- Add tests, make sure all tests pass, and commit on a branch named `refunds`.
