"""Regression tests for duplicate pending subscription payment protection."""
import pathlib
import sys
import unittest
from unittest.mock import patch

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import database  # noqa: E402


class FakeCursor:
    def __init__(self, fetch_results):
        self.fetch_results = list(fetch_results)
        self.calls = []
        self.lastrowid = None

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        if "INSERT INTO payments" in sql:
            self.lastrowid = 901
        return self

    def fetchone(self):
        return self.fetch_results.pop(0) if self.fetch_results else None


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def cursor(self):
        return self._cursor


class DuplicatePendingPaymentTests(unittest.TestCase):
    def test_same_user_and_plan_pending_payment_is_rejected(self):
        cursor = FakeCursor([{"id": 3}, {"id": 44}])
        connection = FakeConnection(cursor)

        with patch.object(database, "get_connection", return_value=connection):
            with self.assertRaisesRegex(ValueError, "Já existe um pagamento pendente"):
                database.create_payment(
                    user_id=7,
                    plan_id=3,
                    amount=8000,
                    payment_method="bank_transfer",
                    payment_provider="manual",
                )

        pending_query, pending_params = cursor.calls[1]
        self.assertIn("user_id = ?", pending_query)
        self.assertIn("plan_id = ?", pending_query)
        self.assertIn("status = 'pending'", pending_query)
        self.assertEqual(pending_params, (7, 3))
        self.assertFalse(any("INSERT INTO payments" in sql for sql, _ in cursor.calls))

    def test_new_payment_is_created_when_no_matching_pending_payment_exists(self):
        cursor = FakeCursor([{"id": 3}, None])
        connection = FakeConnection(cursor)

        with patch.object(database, "get_connection", return_value=connection):
            payment_id = database.create_payment(
                user_id=7,
                plan_id=3,
                amount=8000,
                payment_method="bank_transfer",
                payment_provider="manual",
            )

        self.assertEqual(payment_id, 901)
        self.assertTrue(any("INSERT INTO payments" in sql for sql, _ in cursor.calls))


if __name__ == "__main__":
    unittest.main()
