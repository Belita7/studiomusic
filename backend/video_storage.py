"""Private Cloudflare R2 storage adapter for StudioMusic.AI Video AI.

Supports both the legacy R2_* environment names already used by StudioMusic
and the newer CLOUDFLARE_R2_* aliases. Never logs or returns credentials.
"""
from __future__ import annotations

import mimetypes
import os
import re
from pathlib import Path
from typing import BinaryIO

try:
    import boto3
    from botocore.config import Config
except ImportError:  # pragma: no cover - reported as a configuration error
    boto3 = None
    Config = None


class VideoStorageError(RuntimeError):
    """Raised when private object storage is unavailable or an operation fails."""


def _env(*names: str) -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def _settings() -> dict[str, str]:
    account_id = _env("CLOUDFLARE_R2_ACCOUNT_ID", "R2_ACCOUNT_ID")
    access_key = _env("CLOUDFLARE_R2_ACCESS_KEY_ID", "R2_ACCESS_KEY_ID")
    secret_key = _env("CLOUDFLARE_R2_SECRET_ACCESS_KEY", "R2_SECRET_ACCESS_KEY")
    bucket = _env("CLOUDFLARE_R2_BUCKET", "R2_BUCKET_NAME")
    endpoint = _env("R2_ENDPOINT") or (
        f"https://{account_id}.r2.cloudflarestorage.com" if account_id else ""
    )
    missing = [
        label for label, value in (
            ("account ID/endpoint", account_id or endpoint),
            ("access key", access_key),
            ("secret key", secret_key),
            ("bucket", bucket),
        ) if not value
    ]
    if missing:
        raise VideoStorageError(
            "Cloudflare R2 não está configurado. Faltam: " + ", ".join(missing)
        )
    if not endpoint.startswith("https://"):
        raise VideoStorageError("O endpoint R2 deve usar HTTPS.")
    return {
        "endpoint": endpoint,
        "access_key": access_key,
        "secret_key": secret_key,
        "bucket": bucket,
    }


def is_configured() -> bool:
    try:
        _settings()
        return boto3 is not None
    except VideoStorageError:
        return False


def _client():
    if boto3 is None:
        raise VideoStorageError("A dependência boto3 não está instalada.")
    cfg = _settings()
    return boto3.client(
        "s3",
        endpoint_url=cfg["endpoint"],
        aws_access_key_id=cfg["access_key"],
        aws_secret_access_key=cfg["secret_key"],
        region_name="auto",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    ), cfg["bucket"]


def _validate_key(key: str) -> str:
    key = key.strip().lstrip("/")
    if not key or len(key) > 900 or "\\" in key:
        raise VideoStorageError("Caminho de armazenamento inválido.")
    parts = key.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise VideoStorageError("Caminho de armazenamento inválido.")
    if not re.fullmatch(r"[A-Za-z0-9._@/+ -]+", key):
        raise VideoStorageError("O caminho contém caracteres não permitidos.")
    return key


def upload_file(
    file_path: str | Path,
    object_key: str,
    content_type: str | None = None,
) -> str:
    """Upload a local file to a private bucket; returns its object key."""
    path = Path(file_path)
    if not path.is_file():
        raise VideoStorageError("O ficheiro a enviar não existe.")
    key = _validate_key(object_key)
    client, bucket = _client()
    media_type = content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    try:
        client.upload_file(
            str(path), bucket, key,
            ExtraArgs={"ContentType": media_type},
        )
    except Exception as exc:
        raise VideoStorageError("Não foi possível guardar o ficheiro no Cloudflare R2.") from exc
    return key


def upload_stream(
    stream: BinaryIO,
    object_key: str,
    content_type: str = "application/octet-stream",
) -> str:
    """Upload a binary stream to a private bucket."""
    key = _validate_key(object_key)
    client, bucket = _client()
    try:
        client.upload_fileobj(stream, bucket, key, ExtraArgs={"ContentType": content_type})
    except Exception as exc:
        raise VideoStorageError("Não foi possível guardar o ficheiro no Cloudflare R2.") from exc
    return key


def create_download_url(object_key: str, expires_in: int = 900) -> str:
    """Create a short-lived signed URL (15 minutes by default)."""
    if not 60 <= expires_in <= 3600:
        raise VideoStorageError("A validade do link deve estar entre 1 e 60 minutos.")
    key = _validate_key(object_key)
    client, bucket = _client()
    try:
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=expires_in,
        )
    except Exception as exc:
        raise VideoStorageError("Não foi possível criar o link temporário de download.") from exc


def delete_object(object_key: str) -> None:
    """Delete one object from the private bucket."""
    key = _validate_key(object_key)
    client, bucket = _client()
    try:
        client.delete_object(Bucket=bucket, Key=key)
    except Exception as exc:
        raise VideoStorageError("Não foi possível eliminar o ficheiro do Cloudflare R2.") from exc


def check_connection() -> bool:
    """Verify credentials and bucket access without exposing provider details."""
    client, bucket = _client()
    try:
        client.head_bucket(Bucket=bucket)
        return True
    except Exception as exc:
        raise VideoStorageError(
            "Não foi possível confirmar o acesso ao bucket Cloudflare R2. "
            "Verifique as permissões da chave e o nome do bucket."
        ) from exc


def download_file(object_key: str, destination: str | Path) -> Path:
    """Download a private R2 object to a caller-owned temporary path."""
    key = _validate_key(object_key)
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    client, bucket = _client()
    try:
        client.download_file(bucket, key, str(path))
    except Exception as exc:
        raise VideoStorageError("Não foi possível obter um ficheiro do Cloudflare R2.") from exc
    if not path.is_file() or path.stat().st_size == 0:
        raise VideoStorageError("O ficheiro guardado no Cloudflare R2 está vazio ou indisponível.")
    return path
