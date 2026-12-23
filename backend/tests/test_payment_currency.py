"""Regression tests for payment currency restrictions and UniFi conversion."""
import pathlib
import sys
import unittest
from decimal import Decimal

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from payment_currency import validate_plan_payment_currency, unifi_transfer_amount  # noqa: E402


class PaymentCurrencyTests(unittest.TestCase):
    def test_local_methods_accept_aoa_only(self):
        for method in ("bank_transfer", "multicaixa_express", "usdc"):
            with self.subTest(method=method):
                validate_plan_payment_currency(method, "AOA")
                with self.assertRaisesRegex(ValueError, "só está disponível"):
                    validate_plan_payment_currency(method, "USD")

    def test_unifi_accepts_aoa_and_usd(self):
        validate_plan_payment_currency("unifi_transfer", "AOA")
        validate_plan_payment_currency("unifi_transfer", "USD")

    def test_unifi_rejects_unsupported_currency(self):
        with self.assertRaisesRegex(ValueError, "só suporta"):
            validate_plan_payment_currency("unifi_transfer", "EUR")

    def test_usd_plan_is_not_converted_again(self):
        self.assertEqual(
            unifi_transfer_amount("15", "USD", "950"),
            Decimal("15.00")
        )

    def test_aoa_plan_is_converted_to_usd(self):
        self.assertEqual(
            unifi_transfer_amount("15000", "AOA", "1000"),
            Decimal("15.00")
        )

    def test_aoa_conversion_rejects_zero_rate(self):
        with self.assertRaisesRegex(ValueError, "taxa AOA/USD"):
            unifi_transfer_amount("15000", "AOA", "0")

    def test_unifi_amount_rejects_unsupported_currency(self):
        with self.assertRaisesRegex(ValueError, "só suporta"):
            unifi_transfer_amount("15000", "EUR", "1000")


if __name__ == "__main__":
    unittest.main()
