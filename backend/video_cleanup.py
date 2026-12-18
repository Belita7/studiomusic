"""Daily cleanup for expired StudioMusic Video AI files.

Run as a Render Cron Job from the backend directory:
    python video_cleanup.py
Schedule it once per day. Failed object deletions remain eligible for the next run.
"""
from __future__ import annotations

import json
import logging

from database import ensure_video_ai_schema, get_connection
from video_storage import delete_object

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("studiomusic.video_cleanup")


def cleanup_expired_projects() -> dict:
    ensure_video_ai_schema()
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT id, image_object_keys, audio_object_key, output_object_key
               FROM video_projects
               WHERE expires_at <= NOW()
                 AND files_deleted_at IS NULL
                 AND status NOT IN ('queued', 'processing')
               ORDER BY expires_at ASC
               LIMIT 500"""
        ).fetchall()

    cleaned = 0
    failed = 0
    for row in rows:
        project = dict(row)
        keys = project.get("image_object_keys") or []
        if isinstance(keys, str):
            try:
                keys = json.loads(keys)
            except (TypeError, ValueError):
                keys = []
        keys = list(keys) + [project.get("audio_object_key"), project.get("output_object_key")]
        try:
            for key in dict.fromkeys(key for key in keys if key):
                delete_object(key)
            with get_connection() as conn:
                conn.execute(
                    """UPDATE video_projects
                       SET image_object_keys = '[]'::jsonb,
                           audio_object_key = NULL,
                           output_object_key = NULL,
                           files_deleted_at = NOW(),
                           updated_at = NOW()
                       WHERE id = ? AND files_deleted_at IS NULL""",
                    (project["id"],),
                )
                conn.commit()
            cleaned += 1
        except Exception:
            failed += 1
            logger.exception("Não foi possível limpar o projecto de vídeo %s", project["id"])

    result = {"checked": len(rows), "cleaned": cleaned, "failed": failed}
    logger.info("Limpeza Video AI: %s", result)
    return result


if __name__ == "__main__":
    cleanup_expired_projects()
