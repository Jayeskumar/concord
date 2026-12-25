"""The payments ledger: entries keyed by id."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import datetime, timezone

from ledgerlite.money import Money


@dataclass
class Entry:
    id: str
    kind: str
    account: str
    amount: Money
    created_at: datetime
    status: str = "captured"
    reverses: str | None = None
    memo: str = ""


class Ledger:
    def __init__(self) -> None:
        self._entries: dict[str, Entry] = {}
        self._ids = itertools.count(1)

    def _next_id(self, prefix: str) -> str:
        return f"{prefix}_{next(self._ids):06d}"

    def record_payment(self, account: str, amount: Money, memo: str = "") -> Entry:
        if not amount.is_positive():
            raise ValueError("a payment amount must be positive")
        entry = Entry(
            id=self._next_id("pay"),
            kind="payment",
            account=account,
            amount=amount,
            created_at=datetime.now(timezone.utc),
            memo=memo,
        )
        self._entries[entry.id] = entry
        return entry

    def get(self, entry_id: str) -> Entry | None:
        return self._entries.get(entry_id)

    def entries(self, account: str | None = None) -> list[Entry]:
        return [e for e in self._entries.values() if account is None or e.account == account]

    def balance(self, account: str, currency: str) -> Money:
        total = Money.zero(currency)
        for e in self.entries(account):
            if e.amount.currency == currency:
                total = total + e.amount
        return total
