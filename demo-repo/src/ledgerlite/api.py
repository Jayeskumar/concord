"""Framework-free HTTP-style handlers: a Request in, a Response out."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ledgerlite.errors import PROBLEM_CONTENT_TYPE, ProblemError
from ledgerlite.ledger import Entry, Ledger
from ledgerlite.money import InvalidAmount, Money


@dataclass
class Request:
    method: str
    path: str
    headers: dict[str, str] = field(default_factory=dict)
    body: Any = None


@dataclass
class Response:
    status: int
    body: Any
    headers: dict[str, str] = field(default_factory=dict)

    def json(self) -> str:
        return json.dumps(self.body, sort_keys=True)


def ok(status: int, body: Any, **headers: str) -> Response:
    return Response(status, body, {"Content-Type": "application/json", **headers})


def problem_response(exc: ProblemError) -> Response:
    return Response(exc.status, exc.body, {"Content-Type": PROBLEM_CONTENT_TYPE})


def entry_to_json(entry: Entry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "kind": entry.kind,
        "account": entry.account,
        "amount": entry.amount.to_str(),
        "currency": entry.amount.currency,
        "status": entry.status,
        "reverses": entry.reverses,
        "created_at": entry.created_at.isoformat(),
    }


def parse_money(body: dict[str, Any]) -> Money:
    amount = body.get("amount")
    currency = body.get("currency", "INR")
    if not isinstance(amount, str):
        raise ProblemError(
            422,
            'amount must be a decimal string such as "12.50"',
            errors=[{"field": "amount", "reason": "must be a decimal string"}],
        )
    try:
        return Money.parse(amount, str(currency))
    except InvalidAmount as exc:
        reason = str(exc)
        raise ProblemError(422, reason, errors=[{"field": "amount", "reason": reason}]) from None


class PaymentsAPI:
    def __init__(self, ledger: Ledger | None = None) -> None:
        self.ledger = ledger or Ledger()

    def handle(self, request: Request) -> Response:
        try:
            parts = [p for p in request.path.split("/") if p]
            if request.method == "POST" and parts == ["payments"]:
                return self.create_payment(request)
            if request.method == "GET" and len(parts) == 2 and parts[0] == "payments":
                return self.get_payment(parts[1])
            raise ProblemError(404, f"no route for {request.method} {request.path}")
        except ProblemError as exc:
            return problem_response(exc)

    def create_payment(self, request: Request) -> Response:
        body = request.body if isinstance(request.body, dict) else {}
        account = body.get("account")
        if not isinstance(account, str) or not account:
            raise ProblemError(
                422, "account is required", errors=[{"field": "account", "reason": "required"}]
            )
        amount = parse_money(body)
        if not amount.is_positive():
            raise ProblemError(
                422, "amount must be positive", errors=[{"field": "amount", "reason": "<= 0"}]
            )
        entry = self.ledger.record_payment(account, amount, memo=str(body.get("memo", "")))
        return ok(201, entry_to_json(entry), Location=f"/payments/{entry.id}")

    def get_payment(self, payment_id: str) -> Response:
        entry = self.ledger.get(payment_id)
        if entry is None or entry.kind != "payment":
            raise ProblemError(404, f"payment {payment_id} not found")
        return ok(200, entry_to_json(entry))
