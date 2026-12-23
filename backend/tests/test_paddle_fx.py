import unittest
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from paddle_fx import (
    parse_standard_bank_usd_rate,
    amount_usd_for_plan,
    _next_period_end,
    update_subscription_for_next_period,
)


class PaddleFxTests(unittest.TestCase):
    def _bank_html(self, timestamp=None, buy="936.809", sell="964.445", extra_rows=""):
        timestamp = timestamp or datetime.now(ZoneInfo("Africa/Luanda")).strftime("%Y-%m-%d (%H:%M:%S)")
        return f"""
        <html><body><table>
          <tr><td>Dollar US</td><td>{buy}</td><td>USD/AOA</td>
              <td>{timestamp}</td><td>{buy}</td><td>{sell}</td></tr>
          {extra_rows}
        </table></body></html>
        """

    def test_parse_standard_bank_usd_sell_rate_and_timestamp(self):
        quote = parse_standard_bank_usd_rate(self._bank_html())
        self.assertEqual(quote["rate_aoa"], Decimal("964.445"))
        self.assertEqual(quote["currency"], "USD")
        self.assertEqual(quote["date_basis"], "standard_bank_timestamp")
        self.assertEqual(quote["source_published_date"], quote["rate_date"])
        self.assertIn("standardbank.co.ao", quote["source_url"])

    def test_parse_personal_banking_sell_widget_format(self):
        html = """
        <html><body>
        <div>USD/AOA</div><div>964.445</div>
        <div>2026-12-23 (05:40:02)</div>
        </body></html>
        """
        quote = parse_standard_bank_usd_rate(html)
        self.assertEqual(quote["rate_aoa"], Decimal("964.445"))
        self.assertEqual(quote["rate_date"], "2026-12-23")

    def test_reject_missing_buy_or_sell_values(self):
        with self.assertRaises(ValueError):
            parse_standard_bank_usd_rate(self._bank_html(buy="", sell=""))

    def test_reject_ambiguous_usd_rows(self):
        extra = "<tr><td>Dollar US</td><td>936.809</td><td>USD/AOA</td><td>2026-12-22 (05:40:02)</td><td>936.809</td><td>964.445</td></tr>"
        with self.assertRaises(ValueError):
            parse_standard_bank_usd_rate(self._bank_html(extra_rows=extra))

    def test_reject_stale_bank_quote(self):
        old = (datetime.now(ZoneInfo("Africa/Luanda")) - timedelta(days=4)).strftime("%Y-%m-%d (%H:%M:%S)")
        with self.assertRaises(ValueError):
            parse_standard_bank_usd_rate(self._bank_html(timestamp=old))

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
                update_subscription_for_next_period(
                    subscription, plan,
                    {"rate_aoa": Decimal("964.445"), "rate_date": "2026-12-23"},
                    lambda: None,
                )
        paddle.assert_called_once_with("GET", "/subscriptions/sub_test")

    def test_aoa_to_usd_rounding_uses_sell_rate(self):
        self.assertEqual(amount_usd_for_plan(Decimal("5000"), Decimal("964.445")), Decimal("5.18"))
        self.assertEqual(amount_usd_for_plan(Decimal("8000"), Decimal("964.445")), Decimal("8.29"))
        self.assertEqual(amount_usd_for_plan(Decimal("15000"), Decimal("964.445")), Decimal("15.55"))


if __name__ == "__main__":
    unittest.main()
