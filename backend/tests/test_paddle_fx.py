import unittest
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
from datetime import date, timedelta
from decimal import Decimal

from paddle_fx import parse_bna_usd_rate, amount_usd_for_plan, _next_period_end, update_subscription_for_next_period
from datetime import datetime


class PaddleFxTests(unittest.TestCase):
    def test_parse_official_usd_row_and_rate_date(self):
        today = date(2026, 12, 23)
        html = """
        <html><body>
          <p>Taxas de câmbio - Data: 23/12/2026</p>
          <table><tr><th>Moeda</th><th>Compra</th><th>Venda</th></tr>
          <tr><td>USD</td><td>912,000</td><td>913,000</td></tr></table>
        </body></html>
        """
        quote = parse_bna_usd_rate(html, today=today)
        self.assertEqual(quote["rate_aoa"], Decimal("913.000"))
        self.assertEqual(quote["rate_date"], "2026-12-23")
        self.assertEqual(quote["source_published_date"], "2026-12-23")
        self.assertEqual(quote["date_basis"], "observed_in_angola")

    def test_current_bna_reference_rate_table_with_single_usd_value(self):
        html = """
        <h2>Taxa de Câmbio</h2>
        <table><tr><td>USD</td><td>913,000</td></tr></table>
        """
        quote = parse_bna_usd_rate(html, today=date(2026, 12, 23))
        self.assertEqual(quote["rate_aoa"], Decimal("913.000"))
        self.assertEqual(quote["rate_date"], "2026-12-23")

    def test_missing_bna_publication_date_uses_observation_date(self):
        html = """
        <table><tr><th>Moeda</th><th>Compra</th><th>Venda</th></tr>
        <tr><td>USD</td><td>912,000</td><td>913,000</td></tr></table>
        """
        quote = parse_bna_usd_rate(html, today=date(2026, 12, 23))
        self.assertEqual(quote["rate_date"], "2026-12-23")
        self.assertIsNone(quote["source_published_date"])
        self.assertEqual(quote["date_basis"], "observed_in_angola")

    def test_source_publication_date_is_recorded_but_does_not_replace_observation_date(self):
        html = """
        <p>Data: 21/12/2026</p>
        <table><tr><th>Moeda</th><th>Compra</th><th>Venda</th></tr>
        <tr><td>USD</td><td>912,000</td><td>913,000</td></tr></table>
        """
        quote = parse_bna_usd_rate(html, today=date(2026, 12, 23))
        self.assertEqual(quote["rate_date"], "2026-12-23")
        self.assertEqual(quote["source_published_date"], "2026-12-21")

    def test_reject_ambiguous_usd_rows(self):
        html = """
        <p>Data: 23/12/2026</p>
        <table>
          <tr><td>USD</td><td>912,000</td></tr>
          <tr><td>USD</td><td>913,000</td></tr>
        </table>
        """
        with self.assertRaises(ValueError):
            parse_bna_usd_rate(html, today=date(2026, 12, 23))

    def test_monthly_period_end_clamps_short_months(self):
        start = datetime(2027, 1, 31, 10, 0, 0)
        end = _next_period_end(start, {"interval": "month", "frequency": 1})
        self.assertEqual(end, datetime(2027, 2, 28, 10, 0, 0))

    def test_multiple_paddle_items_are_refused_without_patch(self):
        due = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        subscription = {"provider_subscription_id": "sub_test", "next_billing_at": due}
        plan = {"id": 1, "code": "starter", "price": Decimal("5000")}
        live = {"status": "active", "next_billed_at": due, "items": [
            {"quantity": 1, "price": {"product_id": "pro_test", "billing_cycle": {"interval": "month", "frequency": 1}}},
            {"quantity": 1, "price": {"product_id": "pro_addon", "billing_cycle": {"interval": "month", "frequency": 1}}},
        ]}
        with patch("paddle_fx._paddle_request", return_value=live) as paddle:
            with self.assertRaises(ValueError):
                update_subscription_for_next_period(subscription, plan,
                    {"rate_aoa": Decimal("913"), "rate_date": "2026-12-23"}, lambda: None)
        paddle.assert_called_once_with("GET", "/subscriptions/sub_test")

    def test_aoa_to_usd_rounding(self):
        self.assertEqual(
            amount_usd_for_plan(Decimal("5000"), Decimal("913.000")),
            Decimal("5.48"),
        )
        self.assertEqual(
            amount_usd_for_plan(Decimal("8000"), Decimal("913.000")),
            Decimal("8.76"),
        )
        self.assertEqual(
            amount_usd_for_plan(Decimal("15000"), Decimal("913.000")),
            Decimal("16.43"),
        )


if __name__ == "__main__":
    unittest.main()
