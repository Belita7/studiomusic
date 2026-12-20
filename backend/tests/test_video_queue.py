"""Focused tests for the durable PostgreSQL video queue helpers."""
import json
import unittest
from datetime import date
from unittest.mock import patch

import video_api


class _Cursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class _Connection:
    def __init__(self, claimed_row=None):
        self.claimed_row = claimed_row
        self.statements = []
        self.committed = False
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self.statements.append(" ".join(sql.split()))
        self.calls += 1
        # First statement recovers stale processing leases; second claims a job.
        return _Cursor(self.claimed_row if self.calls == 2 else None)

    def commit(self):
        self.committed = True


class VideoQueueTests(unittest.TestCase):
    def test_claim_recovers_stale_jobs_and_uses_skip_locked(self):
        row = {
            "id": 42, "user_id": 7, "status": "processing",
            "image_object_keys": ["users/7/video/42/images/a.jpg"],
            "audio_object_key": "users/7/video/42/audio/song.mp3",
            "resolution": "720p", "style": "cinematic",
            "duration_seconds": 27, "quota_charged": True,
            "usage_month": date(2026, 12, 1),
        }
        connection = _Connection(row)
        with patch.object(video_api, "get_connection", return_value=connection):
            claimed = video_api._claim_next_video_job()

        self.assertEqual(claimed["id"], 42)
        self.assertTrue(connection.committed)
        self.assertIn("status = 'processing'", connection.statements[0])
        self.assertIn("INTERVAL '30 minutes'", connection.statements[0])
        self.assertIn("FOR UPDATE SKIP LOCKED", connection.statements[1])
        self.assertIn("RETURNING project.*", connection.statements[1])

    def test_claim_returns_none_when_queue_is_empty(self):
        connection = _Connection(None)
        with patch.object(video_api, "get_connection", return_value=connection):
            claimed = video_api._claim_next_video_job()
        self.assertIsNone(claimed)
        self.assertTrue(connection.committed)

    def test_job_arguments_restore_persisted_quota_metadata(self):
        job = {
            "id": 42, "user_id": 7,
            "image_object_keys": json.dumps(["one.jpg", "two.webp"]),
            "audio_object_key": "song.mp3",
            "resolution": "1080p", "style": "depth3d",
            "duration_seconds": 61, "quota_charged": True,
            "usage_month": date(2026, 11, 1),
        }
        args = video_api._job_arguments(job)
        self.assertEqual(args, (
            42, 7, ["one.jpg", "two.webp"], [], {},
            "song.mp3", "1080p", "depth3d", 61, True,
            "2026-11-01", {},
        ))

    def test_admin_job_keeps_quota_uncharged_and_has_month_fallback(self):
        job = {
            "id": 9, "user_id": 1, "image_object_keys": [],
            "audio_object_key": "song.mp3", "resolution": "720p",
            "style": "cinematic", "duration_seconds": 20,
            "quota_charged": False, "usage_month": None,
        }
        args = video_api._job_arguments(job)
        self.assertFalse(args[9])
        self.assertRegex(args[10], r"^\d{4}-\d{2}-\d{2}$")


if __name__ == "__main__":
    unittest.main()
