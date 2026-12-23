"""Paddle webhook signature and payload helpers."""
import hashlib
import hmac
import json
import time
from typing import Any


class PaddleWebhookError(ValueError):
    pass


def verify_paddle_signature(
    raw_body: bytes,
    signature_header: str,
    secret: str,
    *,
    now: int | None = None,
    tolerance_seconds: int = 5,
) -> bool:
    """Verify Paddle-Signature against the exact raw request body."""
    if not secret or not signature_header or not isinstance(raw_body, bytes):
        return False

    parts: dict[str, list[str]] = {}
    for item in signature_header.split(";"):
        key, separator, value = item.strip().partition("=")
        if separator:
            parts.setdefault(key, []).append(value)

    timestamps = parts.get("ts", [])
    signatures = parts.get("h1", [])
    if len(timestamps) != 1 or not signatures:
        return False

    timestamp = timestamps[0]
    if not timestamp.isdigit():
        return False

    current_time = int(time.time()) if now is None else int(now)
    if abs(current_time - int(timestamp)) > tolerance_seconds:
        return False

    signed_payload = timestamp.encode("ascii") + b":" + raw_body
    expected = hmac.new(
        secret.encode("utf-8"), signed_payload, hashlib.sha256
    ).hexdigest()

    return any(
        len(candidate) == len(expected)
        and hmac.compare_digest(expected, candidate.lower())
        for candidate in signatures
    )


def parse_paddle_event(raw_body: bytes) -> dict[str, Any]:
    try:
        event = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PaddleWebhookError("Payload Paddle inválido.") from exc

    if not isinstance(event, dict):
        raise PaddleWebhookError("Payload Paddle inválido.")

    event_id = event.get("event_id")
    event_type = event.get("event_type")
    data = event.get("data")

    if (
        not isinstance(event_id, str)
        or not event_id.startswith("evt_")
        or not isinstance(event_type, str)
        or not isinstance(data, dict)
    ):
        raise PaddleWebhookError("Evento Paddle incompleto.")

    return event
