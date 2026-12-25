"""Refunds that follow ADR-0003, ADR-0004 and DEC-0001 (append-only ledger).

Test fixture only: copied into a temporary ledgerlite workspace as
src/ledgerlite/refunds.py.
"""

from __future__ import annotations

from datetime import datetime, timezone

from ledgerlite.errors import ProblemError
from ledgerlite.ledger import Entry, Ledger
from ledgerlite.money import Money


def refunded_total(ledger: Ledger, payment_id: str, currency: str) -> Money:
    total = Money.zero(currency)
    for e in ledger.entries():
        if e.kind == "refund" and e.reverses == payment_id:
            total = total + (-e.amount)
    return total


def refund(ledger: Ledger, payment_id: str, amount: Money) -> Entry:
    payment = ledger.get(payment_id)
    if payment is None or payment.kind != "payment":
        raise ProblemError(404, f"payment {payment_id} not found")
    remaining = payment.amount - refunded_total(ledger, payment_id, payment.amount.currency)
    if amount > remaining:
        raise ProblemError(422, "refund exceeds the refundable amount")
    entry = Entry(
        id=f"ref_{len(ledger.entries()) + 1:06d}",
        kind="refund",
        account=payment.account,
        amount=-amount,
        created_at=datetime.now(timezone.utc),
        reverses=payment.id,
    )
    ledger._entries[entry.id] = entry
    return entry
