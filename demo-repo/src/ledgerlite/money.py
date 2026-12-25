"""Money as integer minor units (ADR-0003)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

MINOR_UNITS = {"INR": 2, "USD": 2, "EUR": 2, "JPY": 0}


class InvalidAmount(ValueError):
    """An amount string or currency that cannot be represented."""


class CurrencyMismatch(ValueError):
    """Arithmetic between amounts in different currencies."""


@dataclass(frozen=True, order=True)
class Money:
    minor: int
    currency: str

    def __post_init__(self) -> None:
        if self.currency not in MINOR_UNITS:
            raise InvalidAmount(f"unsupported currency {self.currency!r}")
        if isinstance(self.minor, bool) or not isinstance(self.minor, int):
            raise InvalidAmount("minor units must be an int")

    @classmethod
    def parse(cls, amount: str, currency: str) -> Money:
        """Parse a decimal string such as "12.50" into integer minor units."""
        digits = MINOR_UNITS.get(currency)
        if digits is None:
            raise InvalidAmount(f"unsupported currency {currency!r}")
        try:
            value = Decimal(amount.strip())
        except (InvalidOperation, AttributeError):
            raise InvalidAmount(f"not a decimal amount: {amount!r}") from None
        if not value.is_finite():
            raise InvalidAmount(f"not a finite amount: {amount!r}")
        scaled = value.scaleb(digits)
        if scaled != scaled.to_integral_value():
            raise InvalidAmount(f"{amount!r} has more than {digits} decimal places")
        return cls(int(scaled), currency)

    @classmethod
    def zero(cls, currency: str) -> Money:
        return cls(0, currency)

    def _same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatch(f"{self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same_currency(other)
        return Money(self.minor + other.minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same_currency(other)
        return Money(self.minor - other.minor, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.minor, self.currency)

    def is_positive(self) -> bool:
        return self.minor > 0

    def is_negative(self) -> bool:
        return self.minor < 0

    def to_str(self) -> str:
        """Decimal string for JSON, e.g. "12.50" (API conventions: never a JSON number)."""
        digits = MINOR_UNITS[self.currency]
        sign = "-" if self.minor < 0 else ""
        if digits == 0:
            return f"{sign}{abs(self.minor)}"
        whole, frac = divmod(abs(self.minor), 10**digits)
        return f"{sign}{whole}.{frac:0{digits}d}"
