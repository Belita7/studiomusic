"""Portal de artistas Africa Music com armazenamento de áudio no Cloudflare R2."""
import os
import io
import uuid
import logging
import hashlib
import time
import requests
from datetime import datetime
from pathlib import Path
from typing import Optional

import jwt
import boto3
from botocore.config import Config
from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from database import get_connection, get_user_by_id

logger = logging.getLogger("studiomusic.artist_portal")
router = APIRouter(tags=["Africa Music - Artistas"])

MAX_TRACK_BYTES = 20 * 1024 * 1024
FREE_TRACK_LIMIT = 3
ALLOWED_AUDIO_TYPES = {
    "audio/mpeg", "audio/mp3", "audio/mp4", "audio/aac",
    "audio/wav", "audio/x-wav", "audio/ogg", "audio/flac",
    "audio/webm"
}
ALLOWED_EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac", ".webm"}

class ArtistProfileUpdate(BaseModel):
    artist_name: str = Field(min_length=2, max_length=100)
    bio: str = Field(default="", max_length=1500)
    avatar_url: Optional[str] = Field(default=None, max_length=1000)
    cover_url: Optional[str] = Field(default=None, max_length=1000)

def _r2_client():
    account = os.getenv("R2_ACCOUNT_ID", "").strip()
    access = os.getenv("R2_ACCESS_KEY_ID", "").strip()
    secret = os.getenv("R2_SECRET_ACCESS_KEY", "").strip()
    endpoint = os.getenv("R2_ENDPOINT", "").strip()
    if not all((account, access, secret, endpoint)):
        raise HTTPException(status_code=503, detail="O armazenamento R2 não está totalmente configurado.")
    expected = f"https://{account}.r2.cloudflarestorage.com"
    if endpoint.rstrip("/") != expected:
        raise HTTPException(status_code=503, detail="R2_ENDPOINT não corresponde ao R2_ACCOUNT_ID configurado.")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access,
        aws_secret_access_key=secret,
        region_name="auto",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"})
    )

def _bucket():
    value = os.getenv("R2_BUCKET_NAME", "").strip()
    if not value:
        raise HTTPException(status_code=503, detail="R2_BUCKET_NAME não está configurado.")
    return value

def _current_artist(authorization: Optional[str] = Header(default=None, alias="Authorization")):
    """Reutiliza a autenticação central do StudioMusic.AI para validar a sessão."""
    # Importação local: main.py regista este router depois de definir get_current_user.
    # Assim evitamos duplicar a leitura/validação do JWT e mantemos a mesma chave,
    # algoritmo, tratamento de expiração e verificação de conta activa.
    from main import get_current_user
    return get_current_user(authorization)

def init_artist_portal_schema():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS artist_profiles (
                user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                artist_name TEXT NOT NULL,
                bio TEXT NOT NULL DEFAULT '',
                avatar_url TEXT,
                cover_url TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS artist_albums (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                album_title TEXT NOT NULL,
                cover_url TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, album_title)
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_artist_albums_owner ON artist_albums(user_id, album_title)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS artist_tracks (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                genre TEXT NOT NULL DEFAULT 'Outros',
                album_title TEXT,
                cover_url TEXT,
                object_key TEXT NOT NULL UNIQUE,
                mime_type TEXT NOT NULL,
                file_size BIGINT NOT NULL,
                download_policy TEXT NOT NULL DEFAULT 'free' CHECK (download_policy IN ('free','paid')),
                download_price NUMERIC(12,2),
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
                play_count BIGINT NOT NULL DEFAULT 0,
                download_count BIGINT NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("ALTER TABLE artist_tracks ADD COLUMN IF NOT EXISTS cover_url TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_artist_tracks_public ON artist_tracks(status, created_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_artist_tracks_owner ON artist_tracks(user_id, created_at DESC)")

@router.get("/api/artist/me")
def artist_dashboard(user=Depends(_current_artist)):
    with get_connection() as conn:
        profile = conn.execute("SELECT * FROM artist_profiles WHERE user_id = ?", (user["id"],)).fetchone()
        tracks = conn.execute("""
            SELECT id, title, genre, album_title, cover_url, file_size, download_policy,
                   download_price, status, play_count, download_count, created_at
            FROM artist_tracks WHERE user_id = ? ORDER BY created_at DESC, id DESC
        """, (user["id"],)).fetchall()
        albums = conn.execute("""
            SELECT id, album_title, cover_url FROM artist_albums
            WHERE user_id = ? ORDER BY updated_at DESC, id DESC
        """, (user["id"],)).fetchall()
        followers = conn.execute(
            "SELECT COUNT(*) AS total FROM user_follows WHERE following_id = ?",
            (user["id"],)
        ).fetchone()
    approved_tracks = [row for row in tracks if row["status"] == "approved"]
    stats = {
        "tracks_total": len(tracks),
        "tracks_approved": len(approved_tracks),
        "tracks_pending": sum(1 for row in tracks if row["status"] == "pending"),
        "tracks_rejected": sum(1 for row in tracks if row["status"] == "rejected"),
        "plays_total": sum(int(row["play_count"] or 0) for row in approved_tracks),
        "downloads_total": sum(int(row["download_count"] or 0) for row in approved_tracks),
        "followers_total": int(followers["total"] or 0)
    }
    return {
        "success": True,
        "profile": dict(profile) if profile else None,
        "albums": [dict(row) for row in albums],
        "tracks": [dict(row) for row in tracks],
        "stats": stats,
        "limits": {"plan": "free", "tracks_max": FREE_TRACK_LIMIT, "track_size_max_mb": 20,
                   "tracks_used": len(tracks)}
    }

@router.post("/api/artist/profile-image")
async def upload_artist_profile_image(
    image: UploadFile = File(...),
    kind: str = Form(...),
    user=Depends(_current_artist)
):
    """Recebe foto/capa do perfil e guarda a imagem no Cloudinary."""
    if kind not in {"avatar", "cover", "album-cover"}:
        raise HTTPException(status_code=422, detail="Tipo de imagem inválido.")
    filename = Path(image.filename or "").name
    extension = Path(filename).suffix.lower()
    image_type = (image.content_type or "").split(";", 1)[0].lower()
    allowed = {
        ".jpg": ("image/jpeg", bytes.fromhex("FFD8FF")),
        ".jpeg": ("image/jpeg", bytes.fromhex("FFD8FF")),
        ".png": ("image/png", bytes.fromhex("89504E470D0A1A0A")),
        ".webp": ("image/webp", None),
    }
    if extension not in allowed or image_type != allowed[extension][0]:
        raise HTTPException(status_code=415, detail="A imagem deve ser JPG, PNG ou WebP.")
    data = await image.read(4 * 1024 * 1024 + 1)
    if not data or len(data) > 4 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="A imagem deve ter no máximo 4 MB.")
    signature = allowed[extension][1]
    if signature and not data.startswith(signature):
        raise HTTPException(status_code=400, detail="O conteúdo da imagem não corresponde ao formato indicado.")
    if extension == ".webp" and not (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        raise HTTPException(status_code=400, detail="O conteúdo da imagem WebP é inválido.")
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    api_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
    api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()
    if not all((cloud_name, api_key, api_secret)):
        raise HTTPException(status_code=503, detail="O serviço Cloudinary não está configurado no servidor.")
    timestamp = int(time.time())
    folder = "studiomusic/africa-music/covers" if kind == "album-cover" else f"studiomusic/africa-music/artists/{kind}"
    signature = hashlib.sha1(f"folder={folder}&timestamp={timestamp}{api_secret}".encode("utf-8")).hexdigest()
    try:
        response = requests.post(
            f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload",
            data={"api_key": api_key, "timestamp": timestamp, "folder": folder, "signature": signature},
            files={"file": (filename, data, image_type)},
            timeout=45
        )
        result = response.json()
    except Exception:
        logger.exception("Falha no upload da imagem de perfil para Cloudinary.")
        raise HTTPException(status_code=502, detail="Não foi possível enviar a imagem para Cloudinary.")
    if response.status_code not in (200, 201) or not str(result.get("secure_url", "")).startswith("https://"):
        logger.error("Cloudinary rejeitou imagem de perfil: HTTP %s", response.status_code)
        raise HTTPException(status_code=502, detail="O serviço de imagens não aceitou a imagem.")
    return {"success": True, "kind": kind, "secure_url": result["secure_url"]}


@router.put("/api/artist/profile")
def update_artist_profile(data: ArtistProfileUpdate, user=Depends(_current_artist)):
    now = datetime.utcnow().isoformat()
    artist_name = data.artist_name.strip()
    if not artist_name:
        raise HTTPException(status_code=422, detail="O nome artístico é obrigatório.")
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO artist_profiles (user_id, artist_name, bio, avatar_url, cover_url, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET
                artist_name = EXCLUDED.artist_name,
                bio = EXCLUDED.bio,
                avatar_url = EXCLUDED.avatar_url,
                cover_url = EXCLUDED.cover_url,
                updated_at = EXCLUDED.updated_at
        """, (user["id"], artist_name, data.bio.strip(), data.avatar_url, data.cover_url, now, now))
    return {"success": True, "message": "Perfil de artista guardado."}

@router.post("/api/artist/tracks")
async def upload_artist_track(
    title: str = Form(..., min_length=1, max_length=120),
    genre: str = Form(default="Outros", max_length=40),
    album_title: Optional[str] = Form(default=None, max_length=120),
    download_policy: str = Form(default="free"),
    download_price: Optional[float] = Form(default=None, gt=0),
    audio: UploadFile = File(...),
    cover_image: Optional[UploadFile] = File(default=None),
    cover_url: Optional[str] = Form(default=None, max_length=1000),
    user=Depends(_current_artist)
):
    title = title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="O título da música é obrigatório.")
    if download_policy not in {"free", "paid"}:
        raise HTTPException(status_code=422, detail="Política de download inválida.")
    if download_policy == "paid":
        if download_price is None or download_price <= 0:
            raise HTTPException(status_code=422, detail="Indica um preço válido para o download pago.")
        # Checkout e cobrança de downloads ainda não estão ativos.
        raise HTTPException(status_code=501, detail="Downloads pagos serão ativados quando o sistema de pagamentos do Africa Music estiver integrado. Por enquanto, publica com download gratuito.")
    filename = Path(audio.filename or "").name
    extension = Path(filename).suffix.lower()
    mime = (audio.content_type or "").lower()
    if extension not in ALLOWED_EXTENSIONS or (mime and mime not in ALLOWED_AUDIO_TYPES and not mime.startswith("application/octet-stream")):
        raise HTTPException(status_code=415, detail="Formato de áudio não suportado. Usa MP3, M4A, AAC, WAV, OGG ou FLAC.")
    data = await audio.read(MAX_TRACK_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="O ficheiro está vazio.")
    if len(data) > MAX_TRACK_BYTES:
        raise HTTPException(status_code=413, detail="O limite é 20 MB por música no plano gratuito.")
    cover_url = (cover_url or "").strip() or None
    if cover_url and not cover_url.startswith("https://res.cloudinary.com/"):
        raise HTTPException(status_code=422, detail="O endereço da capa não é válido.")
    if cover_image and cover_image.filename:
        image_type = (cover_image.content_type or "").split(";", 1)[0].lower()
        image_ext = Path(cover_image.filename).suffix.lower()
        allowed_images = {".jpg", ".jpeg", ".png", ".webp"}
        if image_ext not in allowed_images or image_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise HTTPException(status_code=415, detail="A capa deve ser JPG, PNG ou WebP.")
        image_data = await cover_image.read(4 * 1024 * 1024 + 1)
        if not image_data or len(image_data) > 4 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="A capa deve ter no máximo 4 MB.")
        signatures = {
            ".jpg": image_data.startswith(bytes.fromhex("FFD8FF")),
            ".jpeg": image_data.startswith(bytes.fromhex("FFD8FF")),
            ".png": image_data.startswith(bytes.fromhex("89504E470D0A1A0A")),
            ".webp": len(image_data) >= 12 and image_data[:4] == b"RIFF" and image_data[8:12] == b"WEBP"
        }
        if not signatures.get(image_ext, False):
            raise HTTPException(status_code=400, detail="O conteúdo da imagem não corresponde ao formato indicado.")
        cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
        api_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
        api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()
        if not all((cloud_name, api_key, api_secret)):
            raise HTTPException(status_code=503, detail="O serviço Cloudinary não está configurado.")
        timestamp = int(time.time())
        folder = "studiomusic/africa-music/covers"
        signature = hashlib.sha1(f"folder={folder}&timestamp={timestamp}{api_secret}".encode("utf-8")).hexdigest()
        try:
            response = requests.post(
                f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload",
                data={"api_key": api_key, "timestamp": timestamp, "folder": folder, "signature": signature},
                files={"file": (Path(cover_image.filename).name, image_data, image_type)},
                timeout=45
            )
            result = response.json()
        except Exception:
            logger.exception("Falha no upload da capa para Cloudinary.")
            raise HTTPException(status_code=502, detail="Não foi possível enviar a capa para Cloudinary.")
        if response.status_code not in (200, 201) or not str(result.get("secure_url", "")).startswith("https://"):
            logger.error("Cloudinary rejeitou a capa: HTTP %s", response.status_code)
            raise HTTPException(status_code=502, detail="O serviço de imagens não aceitou a capa.")
        cover_url = result["secure_url"]

    now = datetime.utcnow().isoformat()
    album_name = album_title.strip() if album_title and album_title.strip() else title
    with get_connection() as conn:
        album = conn.execute(
            "SELECT id, cover_url FROM artist_albums WHERE user_id = ? AND album_title = ?",
            (user["id"], album_name)
        ).fetchone()
        if album:
            if cover_url:
                conn.execute(
                    "UPDATE artist_albums SET cover_url = ?, updated_at = ? WHERE id = ?",
                    (cover_url, now, album["id"])
                )
            else:
                cover_url = album["cover_url"]
        else:
            conn.execute(
                "INSERT INTO artist_albums (user_id, album_title, cover_url, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (user["id"], album_name, cover_url, now, now)
            )
        count = conn.execute("SELECT COUNT(*) AS total FROM artist_tracks WHERE user_id = ?", (user["id"],)).fetchone()
        if int(count["total"] or 0) >= FREE_TRACK_LIMIT:
            raise HTTPException(status_code=403, detail="O plano gratuito permite até 3 músicas. Consulta os planos de artista para publicar mais.")
    key = f"artists/{int(user['id'])}/{uuid.uuid4().hex}{extension}"
    client = _r2_client()
    try:
        client.put_object(
            Bucket=_bucket(), Key=key, Body=data,
            ContentType=mime or "application/octet-stream",
            Metadata={"owner-id": str(user["id"]), "original-name": filename[:180]}
        )
    except Exception:
        logger.exception("Falha ao enviar áudio para Cloudflare R2.")
        raise HTTPException(status_code=502, detail="Não foi possível guardar o áudio no Cloudflare R2. Verifica as credenciais e permissões do bucket.")
    try:
        with get_connection() as conn:
            conn.execute("""
                INSERT INTO artist_tracks
                    (user_id, title, genre, album_title, cover_url, object_key, mime_type, file_size,
                     download_policy, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'free', 'pending', ?, ?)
            """, (user["id"], title, genre.strip() or "Outros",
                  album_name, cover_url, key,
                  mime or "application/octet-stream", len(data), now, now))
    except Exception:
        try:
            client.delete_object(Bucket=_bucket(), Key=key)
        except Exception:
            logger.exception("Não foi possível limpar o objeto R2 após falha ao gravar metadados.")
        raise
    return {"success": True, "message": "Música enviada e aguarda aprovação da equipa Africa Music."}


@router.get("/api/admin/artist-tracks")
def admin_artist_tracks(status: str = "pending", user=Depends(_current_artist)):
    """Fila administrativa de moderação das publicações externas do Africa Music."""
    if not bool(user.get("is_admin", 0)):
        raise HTTPException(status_code=403, detail="Apenas o administrador pode consultar as publicações.")
    allowed = {"pending", "approved", "rejected", "all"}
    if status not in allowed:
        raise HTTPException(status_code=422, detail="Filtro de estado inválido.")
    where = "" if status == "all" else "WHERE t.status = ?"
    params = () if status == "all" else (status,)
    with get_connection() as conn:
        rows = conn.execute(f"""
            SELECT t.id, t.user_id, t.title, t.genre, t.album_title, t.cover_url,
                   t.file_size, t.download_policy, t.download_price, t.status,
                   t.play_count, t.download_count, t.created_at, t.updated_at,
                   COALESCE(p.artist_name, u.name, u.email, 'Artista') AS artist_name,
                   p.avatar_url
            FROM artist_tracks t
            LEFT JOIN artist_profiles p ON p.user_id = t.user_id
            LEFT JOIN users u ON u.id = t.user_id
            {where}
            ORDER BY CASE t.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                     t.created_at DESC, t.id DESC
            LIMIT 500
        """, params).fetchall()
    tracks = [dict(row) for row in rows]
    with get_connection() as conn:
        totals = conn.execute(
            "SELECT status, COUNT(*) AS total FROM artist_tracks GROUP BY status"
        ).fetchall()
    counts = {"pending": 0, "approved": 0, "rejected": 0}
    for item in totals:
        counts[item["status"]] = int(item["total"] or 0)
    return {"success": True, "tracks": tracks, "counts": counts}


@router.get("/api/admin/artist-tracks/{track_id}/preview")
def admin_artist_track_preview(track_id: int, user=Depends(_current_artist)):
    """Pré-escuta administrativa, incluindo faixas ainda pendentes."""
    if not bool(user.get("is_admin", 0)):
        raise HTTPException(status_code=403, detail="Apenas o administrador pode ouvir esta publicação.")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT object_key, mime_type FROM artist_tracks WHERE id = ?",
            (track_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Publicação não encontrada.")
    try:
        obj = _r2_client().get_object(Bucket=_bucket(), Key=row["object_key"])
        return StreamingResponse(
            obj["Body"],
            media_type=row["mime_type"],
            headers={"Content-Disposition": "inline", "Cache-Control": "no-store"}
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Falha ao carregar pré-escuta da publicação %s.", track_id)
        raise HTTPException(status_code=502, detail="Não foi possível carregar a pré-escuta.")


@router.patch("/api/admin/artist-tracks/{track_id}/moderation")
def moderate_artist_track(track_id: int, status: str = Form(...), user=Depends(_current_artist)):
    if not bool(user.get("is_admin", 0)):
        raise HTTPException(status_code=403, detail="Apenas o administrador pode moderar publicações.")
    if status not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="Estado de moderação inválido.")
    now = datetime.utcnow().isoformat()
    with get_connection() as conn:
        track = conn.execute(
            "SELECT user_id, title, status FROM artist_tracks WHERE id = ?",
            (track_id,)
        ).fetchone()
        if not track:
            raise HTTPException(status_code=404, detail="Publicação não encontrada.")
        conn.execute(
            "UPDATE artist_tracks SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, track_id)
        )
        if track["status"] != status:
            title = "Música aprovada" if status == "approved" else "Música não aprovada"
            message = (
                f'A tua música "{track["title"]}" foi aprovada e já pode aparecer no Africa Music.'
                if status == "approved" else
                f'A tua música "{track["title"]}" não foi aprovada. Revê a publicação e contacta o suporte se precisares de ajuda.'
            )
            conn.execute(
                """INSERT INTO user_notifications (user_id, admin_id, title, message, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (track["user_id"], user["id"], title, message, now)
            )
    return {"success": True, "status": status}

@router.get("/api/music-hub/artist-tracks")
def public_artist_tracks(limit: int = 300):
    limit = max(1, min(int(limit), 500))
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT t.id, t.user_id, t.title, t.genre, t.album_title, t.cover_url AS album_cover_url,
                   t.download_policy, t.download_price, t.play_count, t.download_count, t.created_at,
                   COALESCE(p.artist_name, u.name, u.email, 'Artista independente') AS artist_name,
                   p.bio, p.avatar_url, p.cover_url AS artist_cover_url
            FROM artist_tracks t
            LEFT JOIN artist_profiles p ON p.user_id = t.user_id
            LEFT JOIN users u ON u.id = t.user_id
            WHERE t.status = 'approved'
            ORDER BY t.created_at DESC, t.id DESC
            LIMIT ?
        """, (limit,)).fetchall()
    return {"success": True, "tracks": [dict(row) for row in rows]}

def _artist_audio_response(track_id: int, as_download: bool = False):
    with get_connection() as conn:
        row = conn.execute("""
            SELECT id, object_key, mime_type, title, download_policy
            FROM artist_tracks WHERE id = ? AND status = 'approved'
        """, (track_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Música não encontrada.")
        if as_download and row["download_policy"] != "free":
            raise HTTPException(status_code=403, detail="Esta música não está disponível para download gratuito.")
        conn.execute("UPDATE artist_tracks SET " + ("download_count" if as_download else "play_count") + " = " + ("download_count" if as_download else "play_count") + " + 1 WHERE id = ?", (track_id,))
    try:
        obj = _r2_client().get_object(Bucket=_bucket(), Key=row["object_key"])
        body = obj["Body"]
    except Exception:
        logger.exception("Falha ao ler áudio do Cloudflare R2.")
        raise HTTPException(status_code=502, detail="Não foi possível obter o áudio.")
    safe_title = "".join(c for c in row["title"] if c.isalnum() or c in " -_").strip()[:100] or "musica"
    headers = {
        "Content-Disposition": ("attachment" if as_download else "inline") + f'; filename="{safe_title}.mp3"',
        "Cache-Control": "public, max-age=120"
    }
    return StreamingResponse(body, media_type=row["mime_type"], headers=headers)

@router.get("/api/music-hub/artist-audio/{track_id}")
def stream_artist_audio(track_id: int):
    return _artist_audio_response(track_id, False)

@router.get("/api/music-hub/artist-download/{track_id}")
def download_artist_audio(track_id: int):
    return _artist_audio_response(track_id, True)


@router.get("/api/music-hub/artists")
def public_artist_directory():
    """Lista artistas com pelo menos uma música aprovada."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT p.user_id, p.artist_name, p.bio, p.avatar_url, p.cover_url,
                   COUNT(t.id) AS tracks_count,
                   COALESCE(SUM(t.play_count), 0) AS plays_count,
                   COALESCE(SUM(t.download_count), 0) AS downloads_count,
                   (SELECT COUNT(*) FROM user_follows f WHERE f.following_id = p.user_id) AS followers_count
            FROM artist_profiles p
            INNER JOIN artist_tracks t ON t.user_id = p.user_id AND t.status = 'approved'
            GROUP BY p.user_id, p.artist_name, p.bio, p.avatar_url, p.cover_url
            ORDER BY p.artist_name
        """).fetchall()
    return {"success": True, "artists": [dict(row) for row in rows]}


@router.get("/api/music-hub/artists/{artist_id}")
def public_artist_profile(artist_id: int):
    """Perfil público e catálogo aprovado de um artista."""
    with get_connection() as conn:
        profile = conn.execute("""
            SELECT p.user_id, p.artist_name, p.bio, p.avatar_url, p.cover_url,
                   (SELECT COUNT(*) FROM user_follows f WHERE f.following_id = p.user_id) AS followers_count
            FROM artist_profiles p
            WHERE p.user_id = ?
        """, (artist_id,)).fetchone()
        if not profile:
            raise HTTPException(status_code=404, detail="Artista não encontrado.")
        tracks = conn.execute("""
            SELECT id, title, genre, album_title, cover_url AS album_cover_url,
                   download_policy, play_count, download_count, created_at
            FROM artist_tracks
            WHERE user_id = ? AND status = 'approved'
            ORDER BY created_at DESC, id DESC
        """, (artist_id,)).fetchall()
    return {
        "success": True,
        "profile": dict(profile),
        "tracks": [{
            **dict(track),
            "audio_url": f"/api/music-hub/artist-audio/{track['id']}",
            "download_url": f"/api/music-hub/artist-download/{track['id']}",
            "download_allowed": track["download_policy"] == "free"
        } for track in tracks],
        "stats": {
            "tracks_count": len(tracks),
            "plays_count": sum(int(t["play_count"] or 0) for t in tracks),
            "downloads_count": sum(int(t["download_count"] or 0) for t in tracks)
        }
    }


@router.post("/api/music-hub/artists/{artist_id}/follow")
def follow_public_artist(artist_id: int, user=Depends(_current_artist)):
    if int(user["id"]) == int(artist_id):
        raise HTTPException(status_code=400, detail="Não podes seguir o teu próprio perfil.")
    with get_connection() as conn:
        exists = conn.execute("SELECT user_id FROM artist_profiles WHERE user_id = ?", (artist_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Artista não encontrado.")
        inserted = conn.execute(
            "INSERT INTO user_follows (follower_id, following_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
            (user["id"], artist_id)
        )
        if inserted.rowcount == 1:
            follower = get_user_by_id(int(user["id"]))
            follower_name = (follower or {}).get("username") or (follower or {}).get("name") or "Um utilizador"
            now = datetime.utcnow().isoformat()
            conn.execute(
                """INSERT INTO user_notifications (user_id, admin_id, title, message, created_at)
                   VALUES (?, NULL, ?, ?, ?)""",
                (artist_id, "Novo seguidor", f"{follower_name} começou a seguir o teu perfil no Africa Music.", now)
            )
        count = conn.execute("SELECT COUNT(*) AS total FROM user_follows WHERE following_id = ?", (artist_id,)).fetchone()
    return {"success": True, "following": True, "followers_count": int(count["total"] or 0)}


@router.delete("/api/music-hub/artists/{artist_id}/follow")
def unfollow_public_artist(artist_id: int, user=Depends(_current_artist)):
    with get_connection() as conn:
        conn.execute("DELETE FROM user_follows WHERE follower_id = ? AND following_id = ?", (user["id"], artist_id))
        count = conn.execute("SELECT COUNT(*) AS total FROM user_follows WHERE following_id = ?", (artist_id,)).fetchone()
    return {"success": True, "following": False, "followers_count": int(count["total"] or 0)}
