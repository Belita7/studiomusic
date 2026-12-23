"""Paddle webhook signature and payload regression tests."""
import hashlib
import hmac
import json
import pathlib
import sys
import unittest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from paddle_webhooks import (  # noqa: E402
    PaddleWebhookError,
    parse_paddle_event,
    verify_paddle_signature,
)


class PaddleWebhookTests(unittest.TestCase):
    def setUp(self):
        self.secret = "pdl_ntfset_test_secret"
        self.now = 1_800_000_000
        self.raw = b'{"event_id":"evt_test_123","event_type":"transaction.completed","data":{}}'
        digest = hmac.new(
            self.secret.encode(),
            str(self.now).encode() + b":" + self.raw,
            hashlib.sha256,
        ).hexdigest()
        self.header = f"ts={self.now};h1={digest}"

    def test_valid_signature_is_accepted(self):
        self.assertTrue(verify_paddle_signature(
            self.raw, self.header, self.secret, now=self.now
        ))

    def test_modified_body_is_rejected(self):
        self.assertFalse(verify_paddle_signature(
            self.raw + b" ", self.header, self.secret, now=self.now
        ))

    def test_wrong_secret_is_rejected(self):
        self.assertFalse(verify_paddle_signature(
            self.raw, self.header, "wrong", now=self.now
        ))

    def test_expired_signature_is_rejected(self):
        self.assertFalse(verify_paddle_signature(
            self.raw, self.header, self.secret, now=self.now + 6
        ))

    def test_missing_signature_is_rejected(self):
        self.assertFalse(verify_paddle_signature(
            self.raw, "", self.secret, now=self.now
        ))

    def test_multiple_h1_values_allow_secret_rotation(self):
        self.assertTrue(verify_paddle_signature(
            self.raw,
            f"ts={self.now};h1=invalid;{self.header.split(';')[1]}",
            self.secret,
            now=self.now,
        ))

    def test_valid_event_is_parsed(self):
        event = parse_paddle_event(self.raw)
        self.assertEqual(event["event_id"], "evt_test_123")
        self.assertEqual(event["event_type"], "transaction.completed")

    def test_invalid_event_is_rejected(self):
        with self.assertRaises(PaddleWebhookError):
            parse_paddle_event(b'{"event_type":"transaction.completed"}')


if __name__ == "__main__":
    unittest.main()
