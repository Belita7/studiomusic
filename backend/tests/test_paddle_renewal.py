"""Regression tests for Paddle recurring-payment persistence."""
import pathlib
import sys
import unittest
from decimal import Decimal
from unittest.mock import patch

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import database  # noqa: E402


class FakeCursor:
    def __init__(self, existing_renewal=None):
        self.existing_renewal = existing_renewal
        self.row = None
        self.rowcount = -1
        self.lastrowid = None
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        normalized = " ".join(sql.split()).lower()
        if "inner join subscriptions" in normalized and "from payments" in normalized:
            self.row = {
                "id": 7,
                "user_id": 21,
                "plan_id": 3,
                "subscription_id": 44,
                "provider_subscription_id": "sub_123",
            }
        elif "select id, subscription_id" in normalized:
            self.row = self.existing_renewal
        elif "insert into payments" in normalized:
            self.lastrowid = 88
            self.rowcount = 1
            self.row = None
        elif "update subscriptions" in normalized:
            self.rowcount = 1
            self.row = None
        else:
            self.row = None
        return self

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class PaddleRenewalTests(unittest.TestCase):
    def test_renewal_creates_one_payment_and_updates_existing_subscription(self):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        with patch.object(database, "get_connection", return_value=connection), \
             patch.object(database, "activate_payment_credits") as activate:
            result = database.record_paddle_renewal(
                7, "txn_renewal", "sub_123", "ctm_123",
                Decimal("5.48"), "2026-12-23T00:00:00Z",
                "2027-01-23T00:00:00Z",
            )

        self.assertEqual(result["payment_id"], 88)
        self.assertEqual(result["subscription_id"], 44)
        self.assertFalse(result["duplicate"])
        insert_calls = [call for call in cursor.calls if "INSERT INTO payments" in call[0]]
        update_calls = [call for call in cursor.calls if "UPDATE subscriptions" in call[0]]
        self.assertEqual(len(insert_calls), 1)
        self.assertEqual(len(update_calls), 1)
        self.assertEqual(insert_calls[0][1][4], "txn_renewal")
        activate.assert_called_once()

    def test_existing_transaction_is_idempotent(self):
        cursor = FakeCursor(existing_renewal={"id": 88, "subscription_id": 44})
        connection = FakeConnection(cursor)
        with patch.object(database, "get_connection", return_value=connection), \
             patch.object(database, "activate_payment_credits") as activate:
            result = database.record_paddle_renewal(
                7, "txn_renewal", "sub_123", "ctm_123",
                Decimal("5.48"), "2026-12-23T00:00:00Z",
                "2027-01-23T00:00:00Z",
            )

        self.assertTrue(result["duplicate"])
        self.assertEqual(result["payment_id"], 88)
        self.assertFalse(any("INSERT INTO payments" in call[0] for call in cursor.calls))
        activate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
