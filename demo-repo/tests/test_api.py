import unittest

from ledgerlite.api import PaymentsAPI, Request
from ledgerlite.errors import PROBLEM_CONTENT_TYPE


class PaymentsAPITest(unittest.TestCase):
    def setUp(self) -> None:
        self.api = PaymentsAPI()

    def pay(self, amount: str = "12.50") -> dict:
        resp = self.api.handle(
            Request("POST", "/payments", body={"account": "acct_1", "amount": amount})
        )
        self.assertEqual(resp.status, 201, resp.body)
        return resp.body

    def test_create_payment_returns_201_with_location(self) -> None:
        resp = self.api.handle(
            Request("POST", "/payments", body={"account": "acct_1", "amount": "12.50"})
        )
        self.assertEqual(resp.status, 201)
        self.assertEqual(resp.body["amount"], "12.50")
        self.assertEqual(resp.body["currency"], "INR")
        self.assertEqual(resp.headers["Location"], f"/payments/{resp.body['id']}")

    def test_get_payment(self) -> None:
        payment = self.pay()
        resp = self.api.handle(Request("GET", f"/payments/{payment['id']}"))
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.body["id"], payment["id"])

    def test_unknown_payment_is_problem_404(self) -> None:
        resp = self.api.handle(Request("GET", "/payments/pay_999999"))
        self.assertEqual(resp.status, 404)
        self.assertEqual(resp.headers["Content-Type"], PROBLEM_CONTENT_TYPE)
        self.assertEqual(resp.body["status"], 404)
        self.assertIn("detail", resp.body)

    def test_numeric_amount_is_rejected_with_422(self) -> None:
        resp = self.api.handle(
            Request("POST", "/payments", body={"account": "acct_1", "amount": 12.5})
        )
        self.assertEqual(resp.status, 422)
        self.assertEqual(resp.body["errors"][0]["field"], "amount")

    def test_non_positive_amount_is_rejected(self) -> None:
        resp = self.api.handle(
            Request("POST", "/payments", body={"account": "acct_1", "amount": "0.00"})
        )
        self.assertEqual(resp.status, 422)


if __name__ == "__main__":
    unittest.main()
