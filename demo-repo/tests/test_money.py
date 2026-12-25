import unittest

from ledgerlite.money import CurrencyMismatch, InvalidAmount, Money


class MoneyTest(unittest.TestCase):
    def test_parse_uses_integer_minor_units(self) -> None:
        self.assertEqual(Money.parse("12.50", "INR"), Money(1250, "INR"))
        self.assertEqual(Money.parse("7", "JPY"), Money(7, "JPY"))

    def test_parse_rejects_too_many_decimals(self) -> None:
        with self.assertRaises(InvalidAmount):
            Money.parse("0.005", "INR")

    def test_parse_rejects_garbage_and_non_strings(self) -> None:
        for bad in ("abc", "NaN", "Infinity", ""):
            with self.assertRaises(InvalidAmount):
                Money.parse(bad, "INR")
        with self.assertRaises(InvalidAmount):
            Money.parse(12.5, "INR")  # type: ignore[arg-type]

    def test_arithmetic_is_exact(self) -> None:
        total = Money.parse("0.10", "USD") + Money.parse("0.20", "USD")
        self.assertEqual(total, Money.parse("0.30", "USD"))
        self.assertEqual((total - Money(40, "USD")).to_str(), "-0.10")

    def test_mixing_currencies_is_an_error(self) -> None:
        with self.assertRaises(CurrencyMismatch):
            _ = Money(1, "INR") + Money(1, "USD")

    def test_to_str(self) -> None:
        self.assertEqual(Money(5, "INR").to_str(), "0.05")
        self.assertEqual(Money(-1999, "USD").to_str(), "-19.99")
        self.assertEqual(Money(300, "JPY").to_str(), "300")


if __name__ == "__main__":
    unittest.main()
