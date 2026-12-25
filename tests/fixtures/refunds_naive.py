"""Refunds, the way an agent without the team's context tends to write them.

Test fixture only: copied into a temporary ledgerlite workspace as
src/ledgerlite/refunds.py. It breaks ADR-0003 (float), ADR-0004 (error dict)
and DEC-0001 (mutates the payment instead of appending a refund entry).
"""

from __future__ import annotations

from ledgerlite.ledger import Ledger
from ledgerlite.money import Money


def refund(ledger: Ledger, payment_id: str, raw_amount: str) -> dict:
    payment = ledger.get(payment_id)
    if payment is None:
        return {"error": "payment not found"}
    value = float(raw_amount)
    amount = Money(int(round(value * 100)), payment.amount.currency)
    payment.amount = payment.amount - amount
    payment.status = "partially_refunded"
    return {"id": payment.id, "amount": payment.amount.to_str()}
