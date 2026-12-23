import unittest
from unittest.mock import patch, Mock
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from paddle_fx import (
    parse_standard_bank_usd_rate,
    amount_usd_for_plan,
    _next_period_end,
    update_subscription_for_next_period,
    fetch_standard_bank_usd_rate,
)


class PaddleFxTests(unittest.TestCase):
    def _payload(self, date_time=None, bid="936.809", offer="964.445", extra_rows=None):
        moment = date_time or (datetime.now(ZoneInfo("Africa/Luanda")) - timedelta(minutes=2))
        rows = [
            {
                "currency": "USD",
                "bid": bid,
                "offer": offer,
                "date": moment.strftime("%Y-%m-%d"),
                "time": moment.strftime("%H:%M:%S"),
                "currName": "Dollar US",
            }
        ]
        return rows + (extra_rows or [])

    def test_fetch_reads_official_json_feed_directly(self):
        payload = self._payload()
        response = Mock()
        response.json.return_value = payload
        response.raise_for_status.return_value = None
        session = Mock()
        session.get.return_value = response
        feed_url = "https://www.standardbank.co.ao/file_source/Market-Data-Files/FXRates/AngolaFXRates.json"

        with patch("paddle_fx.STANDARD_BANK_URL", feed_url):
            quote = fetch_standard_bank_usd_rate(session=session)

        session.get.assert_called_once_with(
            feed_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; StudioMusic.AI/1.0; FX rate reader)", "Accept": "application/json"},
            timeout=(8, 20),
        )
        self.assertEqual(quote["rate_aoa"], Decimal("964.445"))
        self.assertEqual(quote["source_url"], feed_url)

    def test_fetch_rejects_invalid_json_response(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.side_effect = ValueError("invalid json")
        session = Mock()
        session.get.return_value = response
        with patch("paddle_fx.STANDARD_BANK_URL", "https://www.standardbank.co.ao/file_source/Market-Data-Files/FXRates/AngolaFXRates.json"):
            with self.assertRaisesRegex(ValueError, "JSON válido"):
                fetch_standard_bank_usd_rate(session=session)
        session.get.assert_called_once()

    def test_parse_standard_bank_sell_offer_and_timestamp(self):
        quote = parse_standard_bank_usd_rate(self._payload())
        self.assertEqual(quote["rate_aoa"], Decimal("964.445"))
        self.assertEqual(quote["bid_aoa"], Decimal("936.809"))
        self.assertEqual(quote["offer_aoa"], Decimal("964.445"))
        self.assertEqual(quote["currency"], "USD")
        self.assertEqual(quote["date_basis"], "standard_bank_timestamp")
        self.assertEqual(quote["source_published_date"], quote["rate_date"])
        self.assertIn("standardbank.co.ao", quote["source_url"])

    def test_reject_missing_or_invalid_usd_values(self):
        with self.assertRaises(ValueError):
            parse_standard_bank_usd_rate([{"currency": "USD", "date": "2026-12-23", "time": "05:40:02"}])

    def test_reject_ambiguous_usd_rows(self):
        extra = {
            "currency": "USD", "bid": "936.809", "offer": "964.445",
            "date": "2026-12-23", "time": "05:40:02",
        }
        with self.assertRaises(ValueError):
            parse_standard_bank_usd_rate(self._payload(extra_rows=[extra]))

    def test_reject_stale_bank_quote(self):
        old = datetime.now(ZoneInfo("Africa/Luanda")) - timedelta(days=4)
        with self.assertRaises(ValueError):
            parse_standard_bank_usd_rate(self._payload(date_time=old))

    def test_monthly_period_end_clamps_short_months(self):
        start = datetime(2027, 1, 31, 10, 0, 0)
        end = _next_period_end(start, {"interval": "month", "frequency": 1})
        self.assertEqual(end, datetime(2027, 2, 28, 10, 0, 0))

    def test_active_discount_skips_automatic_repricing(self):
        subscription = {"provider_subscription_id": "sub_discount"}
        plan = {"id": 1, "code": "starter", "price": Decimal("5000")}
        rate = {"rate_aoa": Decimal("972.511"), "rate_date": "2026-12-23"}
        live = {
            "status": "active",
            "discount": {"id": "dsc_test"},
            "next_billed_at": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
            "items": [{
                "quantity": 1,
                "price": {
                    "product_id": "pro_test",
                    "billing_cycle": {"interval": "month", "frequency": 1},
                },
            }],
        }
        with patch("paddle_fx.fetch_paddle_subscription", return_value=live):
            with patch("paddle_fx._paddle_request") as paddle:
                result = update_subscription_for_next_period(
                    subscription, plan, rate, lambda: None
                )
        self.assertTrue(result["skipped"])
        self.assertIn("desconto", result["reason"])
        paddle.assert_not_called()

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

    def test_aoa_to_usd_rounding_uses_sell_offer(self):
        self.assertEqual(amount_usd_for_plan(Decimal("5000"), Decimal("964.445")), Decimal("5.18"))
        self.assertEqual(amount_usd_for_plan(Decimal("8000"), Decimal("964.445")), Decimal("8.29"))
        self.assertEqual(amount_usd_for_plan(Decimal("15000"), Decimal("964.445")), Decimal("15.55"))


if __name__ == "__main__":
    unittest.main()
