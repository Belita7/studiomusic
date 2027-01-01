# ============================================================
# StudioMusic.AI
# main.py
#
# Backend principal
#
# Compatível com:
# - database.py PostgreSQL (psycopg2)
# - app.js atual
# - JWT
# - Usuários
# - Músicas privadas
# - Músicas públicas
# - Favoritos
# - Histórico
# - Comunidade futura
# - Admin futuro
# - Stable Audio 2.5
# ============================================================

from fastapi import (
    FastAPI,
    BackgroundTasks,
    HTTPException,
    Depends,
    Header,
    Query,
    UploadFile,
    File,
    Form,
    Request
)

from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from huggingface_hub import InferenceClient
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Any
from functools import lru_cache
from decimal import Decimal
from urllib.parse import urlparse, urljoin, unquote, urlencode
import ipaddress
import socket

import os
import re
import uuid
import hashlib
import hmac
import logging
import secrets
import asyncio
import json
import io

import requests
from mutagen import File as MutagenFile
import jwt
import time

logger = logging.getLogger("studiomusic")

def send_user_email_notification(
    user_id: int,
    notification_type: str,
    subject: str,
    text_content: str,
    event_key: str
):
    """Send a transactional user email through Brevo, with per-user preferences and idempotent logging."""
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    sender_email = os.getenv("BREVO_FROM_EMAIL", "").strip()
    if not api_key or not sender_email:
        logger.warning("Email não enviado: BREVO_API_KEY ou BREVO_FROM_EMAIL não configurado.")
        return

    allowed_types = {"music_completed", "support_replies", "account_updates", "marketing"}
    if notification_type not in allowed_types:
        logger.warning("Tipo de email desconhecido: %s", notification_type)
        return

    try:
        user = get_user_by_id(int(user_id))
        if not user or not user.get("email"):
            return

        with get_connection() as connection:
            prefs = connection.execute(
                "SELECT * FROM user_email_preferences WHERE user_id = ?",
                (int(user_id),)
            ).fetchone()
            enabled = True
            if prefs:
                enabled = bool(prefs[notification_type])
            elif notification_type == "marketing":
                enabled = False
            if not enabled:
                return

            cursor = connection.execute("""
                INSERT INTO email_notification_log
                    (event_key, user_id, notification_type, subject, status, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?)
                ON CONFLICT (event_key) DO NOTHING
            """, (event_key, int(user_id), notification_type, subject[:250], datetime.utcnow().isoformat()))
            if cursor.rowcount == 0:
                previous = connection.execute(
                    "SELECT status FROM email_notification_log WHERE event_key = ?",
                    (event_key,)
                ).fetchone()
                if not previous or previous["status"] in ("sent", "pending"):
                    return
                connection.execute("""
                    UPDATE email_notification_log
                    SET status='pending', error_message=NULL, updated_at=?
                    WHERE event_key=?
                """, (datetime.utcnow().isoformat(), event_key))
            connection.commit()

        payload = {
            "sender": {
                "name": os.getenv("BREVO_FROM_NAME", "StudioMusic.AI").strip() or "StudioMusic.AI",
                "email": sender_email
            },
            "to": [{"email": user["email"], "name": user.get("name") or ""}],
            "subject": subject,
            "textContent": text_content,
            "htmlContent": (
                "<div style='font-family:Arial,sans-serif;max-width:600px;margin:auto;color:#202124'>"
                "<h2 style='color:#6d4aff'>StudioMusic.AI</h2>"
                "<p>" + text_content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>") + "</p>"
                "<p><a href='https://studiomusic.stream'>Abrir StudioMusic.AI</a></p></div>"
            )
        }
        response = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            json=payload,
            headers={"accept": "application/json", "api-key": api_key, "content-type": "application/json"},
            timeout=20
        )
        response.raise_for_status()
        result = response.json() if response.content else {}
        message_id = result.get("messageId")
        with get_connection() as connection:
            connection.execute("""
                UPDATE email_notification_log
                SET status='sent', provider_message_id=?, error_message=NULL, updated_at=?
                WHERE event_key=?
            """, (str(message_id or ""), datetime.utcnow().isoformat(), event_key))
            connection.commit()
        logger.info("Email transacional enviado via Brevo: tipo=%s user_id=%s", notification_type, user_id)
    except Exception as exc:
        logger.exception("Falha ao enviar email transacional (%s) para user_id=%s.", notification_type, user_id)
        try:
            with get_connection() as connection:
                connection.execute("""
                    UPDATE email_notification_log
                    SET status='failed', error_message=?, updated_at=?
                    WHERE event_key=?
                """, (str(exc)[:1000], datetime.utcnow().isoformat(), event_key))
                connection.commit()
        except Exception:
            logger.exception("Não foi possível registar a falha do email.")

# ============================================================
# 1.DATABASE
# ============================================================

from database import (
    ensure_video_ai_schema,
    init_database,
    add_cover_column,
    add_public_column,
    create_indexes,
    initialize_default_plans,
    migrate_international_billing,
    get_connection,
    create_user,
    create_google_user,
    get_user_by_google_sub,
    link_google_identity,
    get_user_by_id,
    get_user_by_email,
    get_all_users,
    update_user_active,
    ensure_bitpay_webhook_table,
    update_user_profile,
    update_user_photo,
    update_user_password,

    create_song,
    get_song,
    get_songs,
    get_public_songs,
    get_public_song,
    update_song,
    delete_song,
    set_song_public,

    add_favorite,
    remove_favorite,
    is_favorite,
    get_favorites,

    add_history,
    remove_history,
    get_history,
    clear_history,
    
        # PLANOS
    get_all_plans,
    get_plan_by_id,
    get_plan_by_code,

    # SUBSCRIÇÕES
    create_subscription,
    get_user_subscription,
    get_user_subscriptions,

    # PAGAMENTOS
    create_payment,
    get_payment_by_id,
    get_user_payments,
    get_all_payments,
    update_payment_status,
    confirm_payment_and_activate_subscription,
    record_paddle_renewal,
    activate_payment_credits,
    consume_user_credit,
    restore_user_credit,
    get_user_credit_balance,
    ensure_signup_song_credit,
    get_user_credit_summary,
    get_or_create_referral_code,
    get_referral_summary,
    get_credit_lot_source,
    qualify_referral_for_paid_subscription,
    update_payment_proof,
    get_user_profile_stats,
    get_statistics,
    
    # COMUNIDADE
    get_user_community_songs,
    get_user_community_stats,
    community_like_count, 
    community_has_like, 
    community_set_like,
    community_follow_count, 
    community_is_following, 
    community_set_follow,
    register_community_view,
    get_community_song_views,
    get_user_community_views
)

from sales_agent import init_sales_agent_schema, build_sales_agent_router, purge_expired_legal_reviews
from paddle_webhooks import PaddleWebhookError, parse_paddle_event, verify_paddle_signature
from paddle_fx import ensure_paddle_fx_schema
# ============================================================
#2.CONFIGURAÇÃO
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(
    BASE_DIR / ".env"
)

FRONTEND_DIR = BASE_DIR.parent / "frontend"

MUSIC_DIR = BASE_DIR / "music"
COVERS_DIR = Path(os.getenv("COVERS_DIR", str(BASE_DIR / "covers"))).expanduser()
AVATARS_DIR = BASE_DIR / "avatars"


MUSIC_DIR.mkdir(
    parents=True,
    exist_ok=True
)

COVERS_DIR.mkdir(
    parents=True,
    exist_ok=True
)

AVATARS_DIR.mkdir(
    parents=True,
    exist_ok=True
)
# ============================================================
# COMPROVATIVOS DE PAGAMENTO
# ============================================================

PAYMENT_PROOFS_DIR = (
    Path(__file__).resolve().parent
    / "payment_proofs"
)

PAYMENT_PROOFS_DIR.mkdir(
    parents=True,
    exist_ok=True
)

MAX_PAYMENT_PROOF_SIZE = 5 * 1024 * 1024

ALLOWED_PAYMENT_PROOF_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "application/pdf": ".pdf"
}


# ============================================================
# 3.GERAÇÃO AUTOMÁTICA DE CAPAS — HUGGING FACE
# ============================================================

def generate_music_cover(title: str, music_prompt: str):
    """
    Gera uma capa quadrada e guarda a imagem localmente.
    Devolve o endereço público da capa ou None se não estiver
    configurado o Hugging Face.
    """

    hf_token = os.getenv("HF_TOKEN")
    model = os.getenv(
        "HF_IMAGE_MODEL",
        "black-forest-labs/FLUX.1-schnell"
    )

    if not hf_token:
        print("HF_TOKEN não configurado. A música será mantida sem capa.")
        return None

    visual_prompt = f"""
    Create a professional square album cover for a music streaming app.
    Music title: {title}.
    Music style and description: {music_prompt}.
    Create striking, polished album artwork inspired by the musical mood.
    High quality, visually clear, balanced composition, square format.
    No letters, no text, no watermark, no logos.
    """

    client = InferenceClient(api_key=hf_token)

    image = client.text_to_image(
        visual_prompt,
        model=model
    )

    filename = f"{uuid.uuid4().hex}.png"
    image_path = COVERS_DIR / filename
    image.save(image_path, format="PNG")

    public_base = os.getenv("BACKEND_PUBLIC_URL", "https://studiomusic.onrender.com").rstrip("/")
    return f"{public_base}/covers/{filename}"



def ensure_song_cover(song: dict):
    """Generate a missing album cover once a song has completed."""
    if not song or song.get("status") != "completed" or song.get("cover_url"):
        return song

    if not os.getenv("HF_TOKEN"):
        logger.warning(
            "HF_TOKEN não configurado; não foi possível gerar capa para a música %s.",
            song.get("id")
        )
        return song

    try:
        generation_data = json.loads(song.get("generation_json") or "{}")
        if not isinstance(generation_data, dict):
            generation_data = {}
    except (TypeError, ValueError):
        generation_data = {}

    # Retry after 10 minutes if the image provider had a temporary failure.
    last_attempt = float(generation_data.get("cover_generation_attempted_at") or 0)
    if last_attempt and time.time() - last_attempt < 600:
        return song

    generation_data["cover_generation_attempted_at"] = time.time()
    update_song(
        song_id=int(song["id"]),
        generation_json=json.dumps(generation_data)
    )

    title = str(song.get("title") or "StudioMusic.AI")
    prompt = str(song.get("prompt") or song.get("style") or "African music")
    try:
        cover_url = generate_music_cover(title, prompt)
    except Exception:
        logger.exception("Falha ao gerar capa para a música %s.", song.get("id"))
        return get_song(int(song["id"]))

    if cover_url:
        update_song(
            song_id=int(song["id"]),
            cover_url=cover_url,
            generation_json=json.dumps(generation_data)
        )
    return get_song(int(song["id"]))

# ============================================================
# 4.VARIÁVEIS DE AMBIENTE
# ============================================================

BITPAY_ENV = os.getenv(
    "BITPAY_ENV",
    "sandbox"
).strip().lower()

BITPAY_SK = os.getenv(
    "BITPAY_SK",
    ""
).strip()

BITPAY_WEBHOOK_SECRET = os.getenv(
    "BITPAY_WEBHOOK_SECRET",
    ""
).strip()

BITPAY_API_BASE = os.getenv(
    "BITPAY_API_BASE",
    "https://api-sandbox.bitpay.ao/v1"
).strip().rstrip("/")

if BITPAY_ENV not in {"sandbox", "production"}:
    raise RuntimeError(
        "BITPAY_ENV deve ser sandbox ou production."
    )

PADDLE_ENV = os.getenv(
    "PADDLE_ENV",
    "sandbox"
).strip().lower()

PADDLE_CLIENT_TOKEN = os.getenv(
    "PADDLE_CLIENT_TOKEN",
    ""
).strip()

PADDLE_API_KEY = os.getenv(
    "PADDLE_API_KEY",
    ""
).strip()

PADDLE_WEBHOOK_SECRET = os.getenv(
    "PADDLE_WEBHOOK_SECRET",
    ""
).strip()

PADDLE_BASIC_PRICE_ID = os.getenv(
    "PADDLE_BASIC_PRICE_ID",
    ""
).strip()

PADDLE_STARTER_PRICE_ID = os.getenv(
    "PADDLE_STARTER_PRICE_ID",
    ""
).strip()

PADDLE_PREMIUM_PRICE_ID = os.getenv(
    "PADDLE_PREMIUM_PRICE_ID",
    ""
).strip()

PADDLE_PRICE_IDS = {
    "starter": PADDLE_STARTER_PRICE_ID,
    "basic": PADDLE_BASIC_PRICE_ID,
    "premium": PADDLE_PREMIUM_PRICE_ID
}

PADDLE_API_BASE = (
    "https://sandbox-api.paddle.com"
    if PADDLE_ENV == "sandbox"
    else "https://api.paddle.com"
)

# Public receiving details for manual P2P payments (configured in Render).
# Never place Visa card numbers, CVV or expiry dates here.
P2P_UNIFI_DETAILS = os.getenv("P2P_UNIFI_DETAILS", "").strip()
P2P_BANK_DETAILS = os.getenv("P2P_BANK_DETAILS", "").strip()
P2P_MULTICAIXA_DETAILS = os.getenv("P2P_MULTICAIXA_DETAILS", "").strip()
try:
    P2P_USD_AOA_RATE = Decimal(os.getenv("P2P_USD_AOA_RATE", "0").strip() or "0")
except Exception:
    P2P_USD_AOA_RATE = Decimal("0")
P2P_USDC_NETWORK = os.getenv("P2P_USDC_NETWORK", "").strip()
P2P_USDC_WALLET_ADDRESS = os.getenv("P2P_USDC_WALLET_ADDRESS", "").strip()
try:
    P2P_USDC_AOA_RATE = Decimal(os.getenv("P2P_USDC_AOA_RATE", "0").strip() or "0")
except Exception:
    P2P_USDC_AOA_RATE = Decimal("0")

# Mureka is the only active music-generation provider.
MUREKA_API_KEY = os.getenv("MUREKA_API_KEY", "").strip()
MUREKA_BASE_URL = os.getenv("MUREKA_BASE_URL", "https://api.mureka.ai").strip().rstrip("/")
MUREKA_MODEL = os.getenv("MUREKA_MODEL", "mureka-7.6").strip()
MUSIC_PROVIDER_MODE = os.getenv("MUSIC_PROVIDER_MODE", "mureka").strip().lower()
if MUSIC_PROVIDER_MODE not in {"mureka", "mock"}:
    raise RuntimeError("MUSIC_PROVIDER_MODE deve ser 'mureka' ou 'mock'.")
MUSIC_MOCK_MODE = MUSIC_PROVIDER_MODE == "mock"
# Test mode: strictly limited to an allowlisted account configured in Render.
MUREKA_TEST_MODE = os.getenv("MUREKA_TEST_MODE", "false").strip().lower() in {"1", "true", "yes", "on"}
MUREKA_TEST_EMAILS = {email.strip().lower() for email in os.getenv("MUREKA_TEST_EMAILS", "").split(",") if email.strip()}
MUREKA_TEST_MAX_GENERATIONS = max(1, min(20, int(os.getenv("MUREKA_TEST_MAX_GENERATIONS", "3"))))
ADMIN_BOOTSTRAP_EMAIL = os.getenv("ADMIN_BOOTSTRAP_EMAIL", "").strip().lower()
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REDIRECT_URI = os.getenv(
    "GOOGLE_REDIRECT_URI",
    "https://studiomusic.onrender.com/auth/google/callback"
).strip()
GOOGLE_FRONTEND_URL = os.getenv(
    "GOOGLE_FRONTEND_URL",
    "https://studiomusic-r63.pages.dev"
).strip().rstrip("/")
ADMIN_BOOTSTRAP_TOKEN = os.getenv("ADMIN_BOOTSTRAP_TOKEN", "").strip()
PUBLIC_API_BASE_URL = os.getenv("PUBLIC_API_BASE_URL", "").strip().rstrip("/")
SOURCE_AUDIO_DIR = BASE_DIR / "source_audio"
SOURCE_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
MAX_SOURCE_AUDIO_BYTES = int(os.getenv("MAX_SOURCE_AUDIO_MB", "30")) * 1024 * 1024


APP_ENV = os.getenv(
    "APP_ENV",
    "development"
).strip().lower()

JWT_SECRET_KEY = os.getenv(
    "JWT_SECRET_KEY",
    ""
).strip()

if not JWT_SECRET_KEY:
    if APP_ENV == "production":
        raise RuntimeError(
            "ERRO DE SEGURANÇA: "
            "JWT_SECRET_KEY não configurada."
        )

    JWT_SECRET_KEY = secrets.token_urlsafe(64)

    logger.warning(
        "JWT_SECRET_KEY temporária criada. "
        "Configure uma chave permanente antes da produção."
    )

JWT_ALGORITHM = "HS256"

JWT_EXPIRE_DAYS = int(
    os.getenv(
        "JWT_EXPIRE_DAYS",
        "7"
    )
)

APP_NAME = "StudioMusic.AI"

MAX_PROMPT_LENGTH = 1024
MAX_AUDIO_DURATION = 600
MAX_REFERENCE_AUDIO_DURATION = 30

# ============================================================
# FASTAPI
# ============================================================

app = FastAPI(
    title="StudioMusic.AI",
    version="3.0",
    description="API do StudioMusic.AI"
)
app.mount("/source-audio", StaticFiles(directory=str(SOURCE_AUDIO_DIR)), name="source-audio")
app.mount(
    "/covers",
    StaticFiles(directory=str(COVERS_DIR)),
    name="covers"
)

app.mount("/avatars",
    StaticFiles(directory=str(AVATARS_DIR)),
    name="avatars"
)
# ============================================================
# CORS — CONFIGURAÇÃO
# ============================================================

# Política CORS centralizada e testável sem importar toda a aplicação.
from cors_config import FRONTEND_ORIGIN, build_cors_allowed_origins

CORS_ALLOWED_ORIGINS = build_cors_allowed_origins(
    app_env=APP_ENV,
    allowed_origins=os.getenv("CORS_ALLOWED_ORIGINS", ""),
    preview_origins=os.getenv("CORS_PREVIEW_ORIGINS", ""),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================
# 5.MODELOS
# ============================================================

TERMS_VERSION = "2026-12-29"
PRIVACY_VERSION = "2026-12-29"


class RegisterRequest(BaseModel):

    referral_code: Optional[str] = Field(default=None, max_length=32)
    terms_accepted: bool = False

    name: str = Field(
        min_length=2,
        max_length=100
    )

    email: str = Field(
        min_length=3,
        max_length=255
    )

    password: str = Field(
        min_length=6,
        max_length=200
    )


class LoginRequest(BaseModel):

    email: str

    password: str


class AdminBootstrapRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=200)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(
        min_length=1,
        max_length=200
    )

    new_password: str = Field(
        min_length=6,
        max_length=200
    )


class UpdateProfileRequest(BaseModel):
    name: str = Field(
        min_length=2,
        max_length=100
    )
    email: str = Field(
        min_length=3,
        max_length=255
    )
    sobremim: str = Field(
        default="",
        max_length=1000
    )
    # Opcional para manter compatibilidade com versões antigas do frontend.
    telefone: Optional[str] = Field(
        default=None,
        max_length=20
    )
    

class GenerateMusicRequest(BaseModel):
    # mode: generate | cover | extend | add_vocals
    mode: str = "generate"
    prompt: Optional[str] = Field(default=None, max_length=5000)
    lyrics: Optional[str] = Field(default=None, max_length=5000)
    style: Optional[str] = Field(default=None, max_length=1000)
    title: Optional[str] = Field(default=None, max_length=100)
    source_url: Optional[str] = None
    source_reference_id: Optional[str] = Field(default=None, max_length=200)
    vocal_id: Optional[str] = Field(default=None, max_length=200)
    continue_at: Optional[float] = Field(default=None, gt=0)
    duration: Optional[int] = Field(default=180, ge=1, le=600)
    instrumental: bool = False
    vocal_gender: Optional[str] = None
    model: str = "mureka-7.6"
    audio_weight: Optional[float] = Field(default=None, ge=0, le=1)
    style_weight: Optional[float] = Field(default=None, ge=0, le=1)
    weirdness: Optional[float] = Field(default=None, ge=0, le=1)


class MusicHubAnalyticsEvent(BaseModel):
    visitor_id: str = Field(min_length=16, max_length=80, pattern="^[A-Za-z0-9._-]+$")
    event_type: str = Field(pattern="^(page_view|play_start)$")
    source: str = Field(default="hub", pattern="^(hub|app)$")
    page: str = Field(default="/music-hub.html", max_length=180)
    song_id: Optional[int] = Field(default=None, gt=0)


class PublishRequest(BaseModel):

    is_public: bool = True


class AdminActiveRequest(BaseModel):

    is_active: bool


class SupportTicketCreate(BaseModel):
    subject: str = Field(min_length=4, max_length=140)
    category: str = Field(pattern="^(technical|generation|payments|account|other)$")
    description: str = Field(min_length=10, max_length=4000)


class SupportMessageCreate(BaseModel):
    message: str = Field(min_length=1, max_length=4000)

class EmailNotificationPreferencesUpdate(BaseModel):
    music_completed: Optional[bool] = None
    support_replies: Optional[bool] = None
    marketing: Optional[bool] = None


class AdminNotificationCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    message: str = Field(min_length=3, max_length=4000)
    user_id: Optional[int] = Field(default=None, gt=0)
    send_email: bool = False


class SupportStatusUpdate(BaseModel):
    status: str = Field(pattern="^(open|in_progress|waiting_user|resolved|closed)$")
    priority: Optional[str] = Field(default=None, pattern="^(low|normal|high|urgent)$")


# ============================================================
# MODELOS — PLANOS E PAGAMENTOS
# ============================================================
class PaddleCheckoutRequest(BaseModel):
    plan_id: int = Field(gt=0)

class BitPayCheckoutRequest(BaseModel):

    plan_id: int = Field(gt=0)

    payment_method: str = Field(
        pattern="^(multicaixa_express|multicaixa_reference)$"
    )

    mobile: Optional[str] = Field(
        default=None,
        max_length=20
    )
class CreatePaymentRequest(BaseModel):
    plan_id: int = Field(gt=0)
    payment_method: str = Field(
        min_length=2,
        max_length=50
    )
    transaction_reference: Optional[str] = Field(
        default=None,
        max_length=200
    )


class ReviewPaymentRequest(BaseModel):
    status: str = Field(
        pattern="^(confirmed|rejected)$"
    )
    admin_note: Optional[str] = Field(
        default=None,
        max_length=1000
    )


# ============================================================
# 6.PASSWORD
# ============================================================

PBKDF2_ITERATIONS = 310_000


def hash_password(password: str) -> str:

    salt = secrets.token_bytes(16)

    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS
    )

    return (
        "pbkdf2_sha256$"
        f"{PBKDF2_ITERATIONS}$"
        f"{salt.hex()}$"
        f"{derived.hex()}"
    )


def verify_password(
    password: str,
    stored_hash: str
) -> bool:

    if not stored_hash:
        return False

    # --------------------------------------------------------
    # Nosso formato:
    #
    # pbkdf2_sha256$iterations$salt$hash
    # --------------------------------------------------------

    if stored_hash.startswith(
        "pbkdf2_sha256$"
    ):

        try:

            parts = stored_hash.split("$")

            if len(parts) != 4:
                return False

            iterations = int(parts[1])

            salt = bytes.fromhex(
                parts[2]
            )

            expected = bytes.fromhex(
                parts[3]
            )

            derived = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                salt,
                iterations
            )

            return secrets.compare_digest(
                derived,
                expected
            )

        except Exception:

            return False

    # --------------------------------------------------------
    # Compatibilidade com formato Passlib:
    #
    # $pbkdf2-sha256$29000$salt$hash
    # --------------------------------------------------------

    if stored_hash.startswith(
        "$pbkdf2-sha256$"
    ):

        try:

            parts = stored_hash.split("$")

            if len(parts) != 4:
                return False

            iterations = int(parts[2])

            salt_text = parts[3]

            # O formato Passlib utiliza
            # base64 URL-safe sem necessariamente
            # possuir "=" no final.

            import base64

            hash_part = parts[4] if len(parts) > 4 else None

            if hash_part is None:
                return False

            salt_bytes = salt_text.encode(
                "utf-8"
            )

            derived = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                salt_bytes,
                iterations
            )

            derived_b64 = base64.b64encode(
                derived
            ).decode(
                "ascii"
            ).rstrip("=")

            return secrets.compare_digest(
                derived_b64,
                hash_part
            )

        except Exception:

            return False

    return False


# ============================================================
# 7.JWT
# ============================================================

def create_access_token(
    user: dict
) -> str:

    now = datetime.utcnow()

    payload = {

        "sub": str(
            user["id"]
        ),

        "user_id": user["id"],

        "email": user["email"],

        "name": user["name"],

        "is_admin": bool(
            user.get(
                "is_admin",
                0
            )
        ),

        "iat": now,

        "exp": now + timedelta(
            days=JWT_EXPIRE_DAYS
        )    }

    return jwt.encode(
        payload,
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM
    )


def decode_token(
    token: str
) -> dict:

    try:

        return jwt.decode(
            token,
            JWT_SECRET_KEY,
            algorithms=[
                JWT_ALGORITHM
            ]
        )

    except jwt.ExpiredSignatureError:

        raise HTTPException(
            status_code=401,
            detail="Token expirado."
        )

    except jwt.InvalidTokenError:

        raise HTTPException(
            status_code=401,
            detail="Token inválido."
        )


# ============================================================
# 8.AUTENTICAÇÃO
# ============================================================

def extract_bearer_token(
    authorization: Optional[str]
):

    if not authorization:
        return None

    if not authorization.lower().startswith(
        "bearer "
    ):
        return None

    return authorization[7:].strip()


def get_current_user(
    authorization: Optional[str] = Header(
        default=None,
        alias="Authorization"
    )
):

    token = extract_bearer_token(
        authorization
    )

    if not token:

        raise HTTPException(
            status_code=401,
            detail="Autenticação necessária."
        )

    payload = decode_token(
        token
    )

    user_id = payload.get(
        "user_id"
    )

    if user_id is None:

        user_id = payload.get(
            "sub"
        )

    try:

        user_id = int(
            user_id
        )

    except Exception:

        raise HTTPException(
            status_code=401,
            detail="Token inválido."
        )

    user = get_user_by_id(
        user_id
    )

    if not user:

        raise HTTPException(
            status_code=401,
            detail="Utilizador não encontrado."
        )

    if not user.get(
        "is_active",
        1
    ):

        raise HTTPException(
            status_code=403,
            detail="Utilizador desativado."
        )

    return user

# ======================================================
# VERIFICAR A PERMISSÃO ADMINISTRATIVA
def require_admin(
    user=Depends(
        get_current_user
    )
):

    if not bool(
        user.get(
            "is_admin",
            0
        )
    ):

        raise HTTPException(
            status_code=403,
            detail="Acesso restrito ao administrador."
        )

    return user


app.include_router(build_sales_agent_router(get_connection, get_current_user, require_admin))


# ============================================================
# NOTIFICAÇÕES — MENSAGENS DO ADMINISTRADOR
# ============================================================

@app.post("/api/admin/notifications")
def admin_send_notification(
    data: AdminNotificationCreate,
    background_tasks: BackgroundTasks,
    admin=Depends(require_admin)
):
    title = data.title.strip()
    message = data.message.strip()
    if not title or not message:
        raise HTTPException(status_code=400, detail="O título e a mensagem são obrigatórios.")

    now = datetime.utcnow().isoformat()
    with get_connection() as connection:
        if data.user_id is None:
            recipients = connection.execute(
                "SELECT id FROM users WHERE is_active = 1 ORDER BY id"
            ).fetchall()
            connection.execute(
                """INSERT INTO user_notifications (user_id, admin_id, title, message, created_at)
                   SELECT id, ?, ?, ?, ?
                   FROM users
                   WHERE is_active = 1""",
                (admin["id"], title, message, now)
            )
        else:
            recipient = connection.execute(
                "SELECT id FROM users WHERE id = ? AND is_active = 1",
                (data.user_id,)
            ).fetchone()
            if not recipient:
                raise HTTPException(status_code=404, detail="Utilizador não encontrado ou inactivo.")
            recipients = [recipient]
            connection.execute(
                """INSERT INTO user_notifications (user_id, admin_id, title, message, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (data.user_id, admin["id"], title, message, now)
            )

    sent_count = len(recipients)
    email_queued = 0
    if data.send_email:
        for recipient in recipients:
            recipient_id = int(recipient["id"])
            background_tasks.add_task(
                send_user_email_notification,
                recipient_id,
                "account_updates",
                title,
                message,
                f"admin-notification-{now}-{recipient_id}"
            )
            email_queued += 1

    email_note = (
        f" O envio por email foi colocado na fila para {email_queued} utilizador(es), "
        "sujeito às preferências individuais."
        if data.send_email else " O envio por email não foi seleccionado."
    )
    return {
        "success": True,
        "sent_count": sent_count,
        "email_queued": email_queued,
        "message": f"Notificação publicada no sino de {sent_count} utilizador(es).{email_note}"
    }


@app.get("/api/notifications")
def get_my_notifications(user=Depends(get_current_user)):
    with get_connection() as connection:
        rows = connection.execute(
            """SELECT id, title, message, created_at, read_at
               FROM user_notifications
               WHERE user_id = ?
               ORDER BY created_at DESC, id DESC
               LIMIT 50""",
            (user["id"],)
        ).fetchall()
        unread = connection.execute(
            "SELECT COUNT(*) AS total FROM user_notifications WHERE user_id = ? AND read_at IS NULL",
            (user["id"],)
        ).fetchone()
    return {
        "notifications": [dict(row) for row in rows],
        "unread_count": int(unread["total"] if unread else 0)
    }


@app.patch("/api/notifications/read-all")
def mark_all_notifications_read(user=Depends(get_current_user)):
    now = datetime.utcnow().isoformat()
    with get_connection() as connection:
        result = connection.execute(
            """UPDATE user_notifications SET read_at = ?
               WHERE user_id = ? AND read_at IS NULL""",
            (now, user["id"])
        )
    return {"success": True, "updated_count": result.rowcount}


@app.patch("/api/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, user=Depends(get_current_user)):
    now = datetime.utcnow().isoformat()
    with get_connection() as connection:
        result = connection.execute(
            """UPDATE user_notifications SET read_at = ?
               WHERE id = ? AND user_id = ? AND read_at IS NULL""",
            (now, notification_id, user["id"])
        )
    return {"success": True, "updated": result.rowcount > 0}

@app.delete("/api/notifications/{notification_id}")
def delete_my_notification(notification_id: int, user=Depends(get_current_user)):
    with get_connection() as connection:
        result = connection.execute(
            "DELETE FROM user_notifications WHERE id = ? AND user_id = ?",
            (notification_id, user["id"])
        )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Notificação não encontrada.")
    return {"success": True, "deleted": True}


# ============================================================
# SUPORTE — TICKETS E CONVERSAS
# ============================================================

SUPPORT_CATEGORIES = {
    "technical": "Problema técnico",
    "generation": "Geração de música",
    "payments": "Pagamentos",
    "account": "Conta e acesso",
    "other": "Outro assunto"
}


def support_ticket_payload(ticket, messages=None):
    result = dict(ticket)
    result["ticket_number"] = str(result.get("ticket_number") or "")
    result["messages"] = [dict(item) for item in (messages or [])]
    return result


@app.post("/api/support/tickets")
def support_create_ticket(data: SupportTicketCreate, user=Depends(get_current_user)):
    now = datetime.utcnow().isoformat()
    ticket_number = f"ST-{datetime.utcnow().strftime('%y%m%d')}-{secrets.token_hex(3).upper()}"
    with get_connection() as connection:
        cursor = connection.execute(
            """INSERT INTO support_tickets
               (ticket_number, user_id, subject, category, description, status, priority, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'open', 'normal', ?, ?)""",
            (ticket_number, user["id"], data.subject.strip(), data.category,
             data.description.strip(), now, now)
        )
        ticket_id = cursor.lastrowid
        connection.execute(
            """INSERT INTO support_messages (ticket_id, sender_id, message, created_at)
               VALUES (?, ?, ?, ?)""",
            (ticket_id, user["id"], data.description.strip(), now)
        )
        connection.commit()
    return {"success": True, "ticket_id": ticket_id, "ticket_number": ticket_number}


@app.get("/api/support/tickets")
def support_list_tickets(user=Depends(get_current_user)):
    with get_connection() as connection:
        if bool(user.get("is_admin", 0)):
            rows = connection.execute(
                """SELECT t.*, u.name AS user_name, u.email AS user_email,
                          (SELECT COUNT(*) FROM support_messages m WHERE m.ticket_id=t.id) AS message_count,
                          (SELECT COUNT(*) FROM support_messages m WHERE m.ticket_id=t.id AND m.sender_id<>? AND m.is_read=FALSE) AS unread_count
                   FROM support_tickets t JOIN users u ON u.id=t.user_id
                   ORDER BY CASE WHEN t.status IN ('open','in_progress','waiting_user') THEN 0 ELSE 1 END,
                            CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,
                            t.updated_at DESC""",
                (user["id"],)
            ).fetchall()
        else:
            rows = connection.execute(
                """SELECT t.*,
                          (SELECT COUNT(*) FROM support_messages m WHERE m.ticket_id=t.id) AS message_count,
                          (SELECT COUNT(*) FROM support_messages m WHERE m.ticket_id=t.id AND m.sender_id<>? AND m.is_read=FALSE) AS unread_count
                   FROM support_tickets t WHERE t.user_id=? ORDER BY t.updated_at DESC""",
                (user["id"], user["id"])
            ).fetchall()
    return {"success": True, "tickets": [dict(row) for row in rows]}


@app.get("/api/support/tickets/{ticket_id}")
def support_get_ticket(ticket_id: int, user=Depends(get_current_user)):
    with get_connection() as connection:
        ticket = connection.execute(
            """SELECT t.*, u.name AS user_name, u.email AS user_email
               FROM support_tickets t JOIN users u ON u.id=t.user_id WHERE t.id=?""",
            (ticket_id,)
        ).fetchone()
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket não encontrado.")
        if not bool(user.get("is_admin", 0)) and int(ticket["user_id"]) != int(user["id"]):
            raise HTTPException(status_code=404, detail="Ticket não encontrado.")
        connection.execute(
            "UPDATE support_messages SET is_read=TRUE WHERE ticket_id=? AND sender_id<>?",
            (ticket_id, user["id"])
        )
        messages = connection.execute(
            """SELECT m.id, m.ticket_id, m.sender_id, m.message, m.created_at,
                      u.name AS sender_name, u.is_admin AS sender_is_admin
               FROM support_messages m JOIN users u ON u.id=m.sender_id
               WHERE m.ticket_id=? ORDER BY m.created_at ASC, m.id ASC""",
            (ticket_id,)
        ).fetchall()
    return {"success": True, "ticket": dict(ticket), "messages": [dict(row) for row in messages]}


@app.post("/api/support/tickets/{ticket_id}/messages")
def support_send_message(ticket_id: int, data: SupportMessageCreate, background_tasks: BackgroundTasks, user=Depends(get_current_user)):
    now = datetime.utcnow().isoformat()
    notification = None
    with get_connection() as connection:
        ticket = connection.execute(
            """SELECT t.*, u.email AS user_email, u.name AS user_name
               FROM support_tickets t JOIN users u ON u.id=t.user_id WHERE t.id=?""",
            (ticket_id,)
        ).fetchone()
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket não encontrado.")
        is_admin = bool(user.get("is_admin", 0))
        if not is_admin and int(ticket["user_id"]) != int(user["id"]):
            raise HTTPException(status_code=404, detail="Ticket não encontrado.")
        if ticket["status"] == "closed":
            raise HTTPException(status_code=409, detail="Este ticket está fechado. Solicita à equipa que o reabra.")
        cursor = connection.execute(
            "INSERT INTO support_messages (ticket_id, sender_id, message, created_at) VALUES (?, ?, ?, ?)",
            (ticket_id, user["id"], data.message.strip(), now)
        )
        message_id = cursor.lastrowid
        new_status = "waiting_user" if is_admin else "open"
        connection.execute(
            "UPDATE support_tickets SET status=?, updated_at=? WHERE id=?",
            (new_status, now, ticket_id)
        )
        connection.commit()
        if is_admin and ticket.get("user_email"):
            notification = (
                int(ticket["user_id"]),
                f"Há uma nova resposta da equipa ao teu pedido {ticket['ticket_number']} "
                f"({ticket['subject']}).\n\n{data.message.strip()}\n\n"
                "Entra no StudioMusic.AI e abre a área Suporte para responder."
            )
    if notification:
        background_tasks.add_task(
            send_user_email_notification,
            notification[0],
            "support_replies",
            f"Nova resposta do suporte — {ticket['ticket_number']}",
            notification[1],
            f"support-reply-{ticket_id}-{message_id}"
        )
    return {"success": True, "message": "Mensagem enviada."}


@app.get("/api/notifications/email-preferences")
def get_email_notification_preferences(user=Depends(get_current_user)):
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO user_email_preferences (user_id, updated_at)
            VALUES (?, ?)
            ON CONFLICT (user_id) DO NOTHING
        """, (int(user["id"]), datetime.utcnow().isoformat()))
        row = connection.execute(
            "SELECT music_completed, support_replies, account_updates, marketing FROM user_email_preferences WHERE user_id=?",
            (int(user["id"]),)
        ).fetchone()
        connection.commit()
    return {"success": True, "preferences": {
        "music_completed": bool(row["music_completed"]),
        "support_replies": bool(row["support_replies"]),
        "account_updates": bool(row["account_updates"]),
        "marketing": bool(row["marketing"])
    }}


@app.patch("/api/notifications/email-preferences")
def update_email_notification_preferences(data: EmailNotificationPreferencesUpdate, user=Depends(get_current_user)):
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Indica pelo menos uma preferência.")
    allowed = {"music_completed", "support_replies", "marketing"}
    if set(updates) - allowed:
        raise HTTPException(status_code=400, detail="Preferência não permitida.")
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO user_email_preferences (user_id, updated_at)
            VALUES (?, ?)
            ON CONFLICT (user_id) DO NOTHING
        """, (int(user["id"]), datetime.utcnow().isoformat()))
        for key, value in updates.items():
            connection.execute(
                f"UPDATE user_email_preferences SET {key}=?, updated_at=? WHERE user_id=?",
                (bool(value), datetime.utcnow().isoformat(), int(user["id"]))
            )
        row = connection.execute(
            "SELECT music_completed, support_replies, account_updates, marketing FROM user_email_preferences WHERE user_id=?",
            (int(user["id"]),)
        ).fetchone()
        connection.commit()
    return {"success": True, "preferences": {
        "music_completed": bool(row["music_completed"]),
        "support_replies": bool(row["support_replies"]),
        "account_updates": bool(row["account_updates"]),
        "marketing": bool(row["marketing"])
    }}


@app.patch("/api/admin/support/tickets/{ticket_id}")
def support_admin_update_ticket(ticket_id: int, data: SupportStatusUpdate, admin=Depends(require_admin)):
    now = datetime.utcnow().isoformat()
    with get_connection() as connection:
        ticket = connection.execute("SELECT id FROM support_tickets WHERE id=?", (ticket_id,)).fetchone()
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket não encontrado.")
        if data.priority:
            connection.execute(
                "UPDATE support_tickets SET status=?, priority=?, updated_at=? WHERE id=?",
                (data.status, data.priority, now, ticket_id)
            )
        else:
            connection.execute(
                "UPDATE support_tickets SET status=?, updated_at=? WHERE id=?",
                (data.status, now, ticket_id)
            )
        connection.commit()
    return {"success": True, "message": "Ticket actualizado."}


# ============================================================
# 9.TOKEN PARA ÁUDIO PRIVADO
# ============================================================

def create_audio_token(
    user_id: int,
    song_id: int,
    is_admin: bool = False
):
    # Timestamp Unix em segundos
    now = int(time.time())

    payload = {

        "type": "audio",

        "user_id": int(user_id),

        "song_id": int(song_id),

        "is_admin": bool(is_admin),

        "iat": now,
        # Validade de 2 horas
        "exp": now + (2 * 60 * 60)
        
        
    }

    return jwt.encode(
        payload,
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM
    )


def decode_audio_token(
    token: str
):

    try:

        payload = jwt.decode(
            token,
            JWT_SECRET_KEY,
            algorithms=[
                JWT_ALGORITHM
            ]
        )

        if payload.get(
            "type"
        ) != "audio":

            return None

        return payload

    except Exception:

        return None


# ============================================================
# 10.AUTORIZAÇÃO DE MÚSICA
# ============================================================

def user_owns_song(
    song: dict,
    user: dict
):

    return (
        song is not None
        and
        song.get(
            "user_id"
        ) is not None
        and
        int(
            song["user_id"]
        ) == int(
            user["id"]
        )
    )


def can_access_song(
    song: dict,
    user: dict
):

    if not song:
        return False

    if bool(
        user.get(
            "is_admin",
            0
        )
    ):
        return True

    if user_owns_song(
        song,
        user
    ):
        return True

    if bool(
        song.get(
            "is_public",
            0
        )
    ) and song.get(
        "status"
    ) == "completed":

        return True

    return False


def require_song_access(
    song_id: int,
    user: dict
):

    song = get_song(
        song_id
    )

    if not song:

        raise HTTPException(
            status_code=404,
            detail="Música não encontrada."
        )

    if not can_access_song(
        song,
        user
    ):

        raise HTTPException(
            status_code=403,
            detail="Não tem permissão para aceder a esta música."
        )

    return song


def require_song_owner(
    song_id: int,
    user: dict
):

    song = get_song(
        song_id
    )

    if not song:

        raise HTTPException(
            status_code=404,
            detail="Música não encontrada."
        )

    if bool(
        user.get(
            "is_admin",
            0
        )
    ):

        return song

    if not user_owns_song(
        song,
        user
    ):

        raise HTTPException(
            status_code=403,
            detail="Esta música pertence a outro utilizador."
        )

    return song


# ============================================================
# 11.SERIALIZAÇÃO DAS MÚSICAS
# ============================================================

def serialize_song(
    song: dict,
    user: Optional[dict] = None,
    include_private_access: bool = True
):

    if not song:
        return None

    result = dict(
        song
    )

    # --------------------------------------------------------
    # Conversão de campos SQLite
    # --------------------------------------------------------

    result["instrumental"] = bool(
        result.get(
            "instrumental",
            0
        )
    )

    result["is_public"] = bool(
        result.get(
            "is_public",
            0
        )
    )

    # --------------------------------------------------------
    # Proteção do áudio
    # --------------------------------------------------------

    audio_file = result.get(
        "audio_file"
    )

    if audio_file:

        filename = Path(
            str(audio_file)
        ).name

        is_public = (
            result["is_public"]
            and
            result.get(
                "status"
            ) == "completed"
        )

        owner = (
            user
            and
            user_owns_song(
                result,
                user
            )
        )
        admin = (
            user
            and
            bool(
                user.get(
                    "is_admin",
                    0
                )
            )
        )

        if is_public:

            result["audio_url"] = (
                f"/api/audio/"
                f"{result['id']}"
            )

        elif (
            include_private_access
            and
            (owner or admin)
        ):

            token = create_audio_token(
                int(
                    user["id"]
                ),
                int(
                    result["id"]
                ),
                is_admin=bool(admin)
            )

            result["audio_url"] = (
                f"/api/audio/"
                f"{result['id']}"
                f"?token={token}"
            )

        else:

            result["audio_url"] = None

    else:
        external_audio_url = result.get("audio_url")
        is_public_external = bool(result.get("is_public")) and result.get("status") == "completed"
        owner_external = bool(user and user_owns_song(result, user))
        admin_external = bool(user and user.get("is_admin", 0))
        if external_audio_url and (is_public_external or owner_external or admin_external):
            result["audio_url"] = external_audio_url
        else:
            result["audio_url"] = None

    raw_generation = result.get("generation_json")
    if raw_generation:
        try:
            generation_data = json.loads(raw_generation)
            completed = generation_data.get("result") or {}
            result["clips"] = completed.get("clips") or []
            result["generation_status"] = completed.get("status") or result.get("status")
        except (TypeError, ValueError):
            result["clips"] = []

    # --------------------------------------------------------
    # Não expor caminho físico
    # --------------------------------------------------------

    result.pop(
        "audio_file",
        None
    )

    result.pop(
        "error_message",
        None
    )

    return result


# ============================================================
# HEALTH
# ============================================================

@app.get(
    "/api/health"
)
def health():

    return {

        "status": "ok",

        "service": APP_NAME,

        "version": "3.0",

        "database": True,

        "mureka_configured": bool(MUREKA_API_KEY),
        "provider": MUSIC_PROVIDER_MODE,
        "mock_mode": MUSIC_MOCK_MODE,
        "model": MUREKA_MODEL,

        "features": {

            "auth": True,

            "music": True,

            "favorites": True,

            "history": True,

            "community": True,

            "admin": True
        }
    }


@app.get("/api/admin/video/system-check")
def admin_video_system_check(admin=Depends(require_admin)):
    """Safe diagnostics for video prerequisites and private R2 access."""
    import shutil

    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")

    # Support both the existing StudioMusic names and the newer aliases.
    r2_groups = {
        "account_or_endpoint": ("CLOUDFLARE_R2_ACCOUNT_ID", "R2_ACCOUNT_ID", "R2_ENDPOINT"),
        "access_key": ("CLOUDFLARE_R2_ACCESS_KEY_ID", "R2_ACCESS_KEY_ID"),
        "secret_key": ("CLOUDFLARE_R2_SECRET_ACCESS_KEY", "R2_SECRET_ACCESS_KEY"),
        "bucket": ("CLOUDFLARE_R2_BUCKET", "R2_BUCKET_NAME"),
    }
    r2_present = {
        label: any(bool(os.getenv(name, "").strip()) for name in names)
        for label, names in r2_groups.items()
    }

    r2_connection = {"tested": False, "available": False}
    if all(r2_present.values()):
        try:
            from video_storage import check_connection
            r2_connection = {"tested": True, "available": bool(check_connection())}
        except Exception:
            # Do not expose provider errors, credentials, endpoint, or bucket details.
            r2_connection = {"tested": True, "available": False}

    return {
        "success": True,
        "ffmpeg": {"available": bool(ffmpeg)},
        "ffprobe": {"available": bool(ffprobe)},
        "r2": {
            "configured": all(r2_present.values()),
            "variables_present": r2_present,
            "connection_tested": r2_connection["tested"],
            "connection_available": r2_connection["available"],
            "public_url_configured": bool(
                os.getenv("CLOUDFLARE_R2_PUBLIC_URL", "").strip()
                or os.getenv("R2_PUBLIC_URL", "").strip()
            ),
        },
        "video_engine_ready": bool(
            ffmpeg and ffprobe and all(r2_present.values())
            and r2_connection["available"]
        ),
        "note": "O diagnóstico confirma os pré-requisitos do Video AI; as rotas de criação, carregamento, geração e download estão registadas nesta versão."
    }


# ============================================================
# CONFIG
# ============================================================

@app.get(
    "/api/config"
)
def api_config():

    return {

        "success": True,

        "model": MUREKA_MODEL,

        "provider": MUSIC_PROVIDER_MODE,
        "mock_mode": MUSIC_MOCK_MODE,
        "mureka_configured": bool(MUREKA_API_KEY),

        "max_prompt_length":
            MAX_PROMPT_LENGTH,

        "max_duration":
            MAX_AUDIO_DURATION,

        "community":
            True,

        "admin":
            True
    }


# ============================================================
# ADMIN — BOOTSTRAP ÚNICO DO PRIMEIRO ADMINISTRADOR
# ============================================================

@app.post("/api/admin/bootstrap")
def bootstrap_first_admin(
    data: AdminBootstrapRequest,
    bootstrap_token: Optional[str] = Header(default=None, alias="X-Admin-Bootstrap-Token")
):
    """Cria o primeiro administrador com token e email previamente definidos no Render."""
    if not ADMIN_BOOTSTRAP_EMAIL or len(ADMIN_BOOTSTRAP_TOKEN) < 32:
        raise HTTPException(status_code=503, detail="Bootstrap administrativo não configurado no servidor.")
    if not bootstrap_token or not secrets.compare_digest(bootstrap_token, ADMIN_BOOTSTRAP_TOKEN):
        raise HTTPException(status_code=403, detail="Token de bootstrap inválido.")
    with get_connection() as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT COUNT(*) AS admin_count FROM users WHERE is_admin = 1")
        row = cursor.fetchone()
        admin_count = int(row["admin_count"] if isinstance(row, dict) else row[0])
    if admin_count:
        raise HTTPException(status_code=409, detail="O administrador inicial já existe. Bootstrap encerrado.")
    email = data.email.strip().lower()
    if not secrets.compare_digest(email, ADMIN_BOOTSTRAP_EMAIL):
        raise HTTPException(status_code=403, detail="Email não corresponde ao ADMIN_BOOTSTRAP_EMAIL configurado.")
    user = get_user_by_email(email)
    if user:
        if not verify_password(data.password, user.get("password_hash", "")):
            raise HTTPException(status_code=401, detail="A conta já existe. Usa a palavra-passe dessa conta para a promover a administrador.")
        with get_connection() as connection:
            cursor = connection.cursor()
            cursor.execute("UPDATE users SET is_admin = 1, is_active = 1 WHERE id = ?", (user["id"],))
            connection.commit()
        user = get_user_by_id(user["id"])
    else:
        user_id = create_user(name=data.name.strip(), email=email, password_hash=hash_password(data.password), is_admin=True)
        user = get_user_by_id(user_id)
    token = create_access_token(user)
    logger.warning("Bootstrap do primeiro administrador concluído.")
    return {
        "success": True,
        "message": "Administrador criado. O bootstrap fica agora encerrado.",
        "access_token": token,
        "token": token,
        "token_type": "bearer",
        "user": {"id": user["id"], "name": user["name"], "email": user["email"], "is_admin": True}
    }


# ============================================================
# AUTH — GOOGLE OAUTH 2.0
# ============================================================

class GoogleSessionRequest(BaseModel):
    ticket: str = Field(min_length=32, max_length=256)


class GoogleLinkStartRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


GOOGLE_ALLOWED_NEXT = {
    "artist-dashboard.html", "studio-generator", "planos.html", "studio.html"
}


def _google_login_redirect(status: str, next_page: Optional[str] = None, ticket: Optional[str] = None):
    params = {"google": status}
    if next_page in GOOGLE_ALLOWED_NEXT:
        params["next"] = next_page
    fragment = f"#google_ticket={ticket}" if ticket else ""
    return RedirectResponse(
        f"{GOOGLE_FRONTEND_URL}/login.html?{urlencode(params)}{fragment}",
        status_code=303
    )


@app.get("/auth/google")
def google_oauth_start(
    next: Optional[str] = Query(default=None),
    ref: Optional[str] = Query(default=None),
    terms_accepted: bool = Query(default=False)
):
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        raise HTTPException(status_code=503, detail="O login Google ainda não está configurado no servidor.")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    safe_next = next if next in GOOGLE_ALLOWED_NEXT else None
    safe_ref = ref.strip().upper() if ref and re.fullmatch(r"[A-Za-z0-9_-]{3,32}", ref.strip()) else None
    state_cookie = jwt.encode({
        "state": state,
        "nonce": nonce,
        "next": safe_next,
        "ref": safe_ref,
        "terms_accepted": bool(terms_accepted),
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "purpose": "google_oauth_state",
        "exp": datetime.utcnow() + timedelta(minutes=10)
    }, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "prompt": "select_account"
    }
    response = RedirectResponse(
        "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params),
        status_code=302
    )
    response.set_cookie(
        key="google_oauth_state",
        value=state_cookie,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=600,
        path="/auth/google/callback"
    )
    return response


@app.post("/auth/google/link/start")
def start_google_account_link(data: GoogleLinkStartRequest, request: Request):
    """Confirma a palavra-passe da conta e inicia a associação Google."""
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        raise HTTPException(status_code=503, detail="O login Google ainda não está configurado no servidor.")

    email = data.email.strip().lower()
    user = get_user_by_email(email)
    if not user or not user.get("is_active", 1) or not verify_password(data.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Email ou palavra-passe incorrectos.")
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    state_cookie = jwt.encode({
        "state": state,
        "nonce": nonce,
        "purpose": "google_link_state",
        "user_id": int(user["id"]),
        "exp": datetime.utcnow() + timedelta(minutes=10)
    }, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "prompt": "select_account"
    }
    response = JSONResponse({
        "success": True,
        "authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)
    })
    response.set_cookie(
        key="google_oauth_state",
        value=state_cookie,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=600,
        path="/auth/google/callback"
    )
    return response


@app.get("/auth/google/callback")
def google_oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None)
):
    state_cookie = request.cookies.get("google_oauth_state")
    if error or not code or not state or not state_cookie:
        response = _google_login_redirect("error")
        response.delete_cookie("google_oauth_state", path="/auth/google/callback")
        return response

    try:
        state_data = jwt.decode(
            state_cookie,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM]
        )
        if state_data.get("purpose") not in {"google_oauth_state", "google_link_state"}:
            raise ValueError("Invalid OAuth state purpose.")
        if not secrets.compare_digest(str(state_data.get("state", "")), state):
            raise ValueError("OAuth state mismatch.")

        token_response = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": GOOGLE_CLIENT_ID,
                "client_secret": GOOGLE_CLIENT_SECRET,
                "redirect_uri": GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code"
            },
            timeout=20
        )
        if not token_response.ok:
            raise ValueError("Google token exchange failed.")
        google_tokens = token_response.json()
        id_token = google_tokens.get("id_token")
        if not id_token:
            raise ValueError("Google did not return an ID token.")

        jwks_client = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs")
        signing_key = jwks_client.get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(
            id_token,
            signing_key,
            algorithms=["RS256"],
            audience=GOOGLE_CLIENT_ID,
            issuer=["accounts.google.com", "https://accounts.google.com"],
            options={
                "require": ["exp", "iat", "iss", "aud", "sub", "nonce", "email", "email_verified"]
            }
        )
        if not secrets.compare_digest(str(claims.get("nonce", "")), str(state_data.get("nonce", ""))):
            raise ValueError("Google nonce mismatch.")
        token_audiences = claims.get("aud")
        if isinstance(token_audiences, list) and len(token_audiences) > 1 and claims.get("azp") != GOOGLE_CLIENT_ID:
            raise ValueError("Google authorized party mismatch.")
        if claims.get("email_verified") is not True:
            raise ValueError("Google email is not verified.")

        google_sub = str(claims.get("sub") or "").strip()
        email = str(claims.get("email") or "").strip().lower()
        name = str(claims.get("name") or email.split("@")[0]).strip()[:100]
        if not google_sub or not email or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Google profile is incomplete.")

        if state_data.get("purpose") == "google_link_state":
            link_user_id = state_data.get("user_id")
            if not link_user_id:
                raise ValueError("Google link state has no user.")
            link_user = get_user_by_id(int(link_user_id))
            if not link_user or not link_user.get("is_active", 1):
                response = _google_login_redirect("inactive")
                response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                return response
            if str(link_user.get("email", "")).strip().lower() != email:
                response = _google_login_redirect("link_email_mismatch")
                response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                return response
            already_linked = get_user_by_google_sub(google_sub)
            if already_linked and int(already_linked["id"]) != int(link_user["id"]):
                response = _google_login_redirect("google_already_linked")
                response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                return response
            if not link_google_identity(int(link_user["id"]), google_sub):
                response = _google_login_redirect("google_already_linked")
                response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                return response
            user = get_user_by_id(int(link_user["id"]))
        else:
            user = get_user_by_google_sub(google_sub)
        if not user and state_data.get("purpose") != "google_link_state":
            existing = get_user_by_email(email)
            if existing:
                # A login started from the sign-in page has no signup consent flag.
                # A verified Google email may safely authenticate and link that same
                # email account; the signup page must never take this path.
                if state_data.get("terms_accepted") is not True:
                    if not existing.get("is_active", 1):
                        response = _google_login_redirect("inactive", state_data.get("next"))
                        response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                        return response
                    if not link_google_identity(int(existing["id"]), google_sub):
                        response = _google_login_redirect("google_already_linked", state_data.get("next"))
                        response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                        return response
                    user = get_user_by_id(int(existing["id"]))
                else:
                    response = _google_login_redirect("account_exists", state_data.get("next"))
                    response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                    return response
            if user is None and state_data.get("terms_accepted") is not True:
                response = _google_login_redirect("terms_required", state_data.get("next"))
                response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                return response
            if user is None:
                user_id = create_google_user(
                    name=name or "Utilizador Google",
                    email=email,
                    google_sub=google_sub,
                    password_hash=hash_password(secrets.token_urlsafe(48)),
                    referral_code=state_data.get("ref"),
                    terms_version=state_data.get("terms_version"),
                    privacy_version=state_data.get("privacy_version")
                )
                if user_id is None:
                    # Another request may have registered this email after the
                    # initial lookup. Do not link Google to an existing account.
                    response = _google_login_redirect("account_exists", state_data.get("next"))
                    response.delete_cookie("google_oauth_state", path="/auth/google/callback")
                    return response
                user = get_user_by_id(user_id)

        if not user or not user.get("is_active", 1):
            response = _google_login_redirect("inactive", state_data.get("next"))
            response.delete_cookie("google_oauth_state", path="/auth/google/callback")
            return response

        ticket = secrets.token_urlsafe(48)
        ticket_hash = hashlib.sha256(ticket.encode("utf-8")).hexdigest()
        now = datetime.utcnow()
        with get_connection() as connection:
            connection.execute("DELETE FROM google_login_tickets WHERE expires_at < ?", (now.isoformat(),))
            connection.execute("""
                INSERT INTO google_login_tickets (
                    ticket_hash, user_id, expires_at, consumed_at, created_at
                ) VALUES (?, ?, ?, NULL, ?)
            """, (
                ticket_hash,
                int(user["id"]),
                (now + timedelta(minutes=2)).isoformat(),
                now.isoformat()
            ))

        response = _google_login_redirect("linked" if state_data.get("purpose") == "google_link_state" else "success", state_data.get("next"), ticket)
        response.delete_cookie("google_oauth_state", path="/auth/google/callback")
        return response

    except jwt.ExpiredSignatureError:
        logger.warning("Estado do login Google expirado.")
    except Exception:
        logger.exception("Falha na autenticação Google.")

    response = _google_login_redirect("error")
    response.delete_cookie("google_oauth_state", path="/auth/google/callback")
    return response


@app.post("/auth/google/session")
def exchange_google_login_ticket(data: GoogleSessionRequest):
    ticket_hash = hashlib.sha256(data.ticket.encode("utf-8")).hexdigest()
    now = datetime.utcnow().isoformat()
    with get_connection() as connection:
        row = connection.execute("""
            UPDATE google_login_tickets
            SET consumed_at = ?
            WHERE ticket_hash = ?
              AND consumed_at IS NULL
              AND expires_at > ?
            RETURNING user_id
        """, (now, ticket_hash, now)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="A sessão Google expirou ou já foi utilizada. Tenta novamente.")
        user_id = int(row["user_id"])
        connection.commit()

    user = get_user_by_id(user_id)
    if not user or not user.get("is_active", 1):
        raise HTTPException(status_code=403, detail="Esta conta está desactivada.")

    token = create_access_token(user)
    return {
        "success": True,
        "access_token": token,
        "token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "is_admin": bool(user.get("is_admin", 0))
        }
    }


# ============================================================
# AUTH — REGISTER
# ============================================================

@app.post(
    "/auth/register"
)
def register(
    data: RegisterRequest
):

    if not data.terms_accepted:
        raise HTTPException(
            status_code=400,
            detail="É necessário aceitar os Termos de utilização e a Política de privacidade."
        )

    name = data.name.strip()

    email = data.email.strip().lower()

    password = data.password

    if not name:

        raise HTTPException(
            status_code=400,
            detail="Nome obrigatório."
        )

    existing = get_user_by_email(
        email
    )

    if existing:

        raise HTTPException(
            status_code=409,
            detail="Este email já está registado."
        )

    password_hash = hash_password(
        password
    )

    # A recompensa é concedida dentro da mesma transacção do registo,
    # apenas para contas comuns; o administrador não recebe crédito promocional.
    user_id = create_user(
        name=name,
        email=email,
        password_hash=password_hash,
        grant_signup_reward=True,
        referral_code=data.referral_code,
        terms_version=TERMS_VERSION,
        privacy_version=PRIVACY_VERSION,
        consent_method="email"
    )

    user = get_user_by_id(
        user_id
    )

    token = create_access_token(
        user
    )

    return {

        "success": True,

        "message":
            "Conta criada com sucesso! Recebeste 1 música de teste gratuita.",
        "signup_reward": {
            "granted": True,
            "credits": 1,
            "description": "1 geração de música gratuita na promoção de lançamento"
        },

        "access_token":
            token,

        "token":
            token,

        "token_type":
            "bearer",

        "user": {

            "id": user["id"],

            "name": user["name"],

            "email": user["email"],

            "is_admin": bool(
                user["is_admin"]
            )
        }
    }


# ============================================================
# AUTH — LOGIN
# ============================================================

@app.post(
    "/auth/login"
)
def login(
    data: LoginRequest
):

    email = data.email.strip().lower()

    user = get_user_by_email(
        email
    )

    if not user:

        raise HTTPException(
            status_code=401,
            detail="Email ou palavra-passe incorretos."
        )

    if not user.get(
        "is_active",
        1
    ):

        raise HTTPException(
            status_code=403,
            detail="Esta conta está desativada."
        )

    if not verify_password(
        data.password,
        user["password_hash"]
    ):

        raise HTTPException(
            status_code=401,
            detail="Email ou palavra-passe incorretos."
        )

    # Garantir a oferta de lançamento também para contas criadas antes desta funcionalidade.
    # A chave única (user_id, reward_code) impede concessões repetidas.
    if not user.get("is_admin"):
        ensure_signup_song_credit(int(user["id"]))

    token = create_access_token(
        user
    )

    return {

        "success": True,

        "access_token":
            token,

        "token":
            token,

        "token_type":
            "bearer",

        "user": {

            "id": user["id"],

            "name": user["name"],

            "email": user["email"],

            "is_admin": bool(
                user["is_admin"]
            )
        }
    }

# ============================================================
# AUTH — ME
# Consultar o perfil do utilizador autenticado
# ============================================================

@app.get("/auth/me")
def auth_me(
    user=Depends(get_current_user)
):

    return {
        "success": True,

        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],

            "foto": user.get("foto"),
            "sobremim": user.get("sobremim") or "",
            "telefone": user.get("telefone") or "",

            "is_active": bool(
                user.get("is_active", 1)
            ),

            "is_admin": bool(
                user.get("is_admin", 0)
            ),

            "created_at": user.get("created_at")
        }
    }

# ============================================================
# AUTH — ATUALIZAR PERFIL
# ============================================================

@app.patch("/auth/me")
def update_my_profile(    data: UpdateProfileRequest,
    user=Depends(get_current_user)
):

    name = data.name.strip()
    email = data.email.strip().lower()
    sobremim = data.sobremim.strip()
    telefone = data.telefone.strip() if data.telefone is not None else None

    # Angola: aceitar 9 dígitos (9XXXXXXXX) ou +244 seguido dos 9 dígitos.
    # Guardar no formato nacional de 9 dígitos, adequado à API BitPay.
    if telefone is not None and telefone:
        telefone = re.sub(r"[\s().-]", "", telefone)
        if telefone.startswith("+244"):
            telefone = telefone[4:]
        elif telefone.startswith("00244"):
            telefone = telefone[5:]
        if not re.fullmatch(r"9\d{8}", telefone):
            raise HTTPException(
                status_code=400,
                detail="Introduza um número angolano válido com 9 dígitos, começando por 9."
            )

    if not name:
        raise HTTPException(
            status_code=400,
            detail="O nome completo é obrigatório."
        )

    if not email or not re.match(
        r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        email
    ):
        raise HTTPException(
            status_code=400,
            detail="Introduza um endereço de email válido."
        )

    if len(sobremim) > 1000:
        raise HTTPException(
            status_code=400,
            detail="O campo Sobre mim não pode ultrapassar 1000 caracteres."
        )

    try:

        updated_user = update_user_profile(
            user_id=user["id"],
            name=name,
            email=email,
            sobremim=sobremim,
            telefone=telefone
        )

    except ValueError as error:

        raise HTTPException(
            status_code=409,
            detail=str(error)
        )

    if not updated_user:
        raise HTTPException(
            status_code=404,
            detail="Utilizador não encontrado."
        )

    return {
        "success": True,
        "message": "Perfil atualizado com sucesso.",

        "user": {
            "id": updated_user["id"],
            "name": updated_user["name"],
            "email": updated_user["email"],
            "foto": updated_user.get("foto"),
            "sobremim": updated_user.get("sobremim") or "",
            "telefone": updated_user.get("telefone") or "",
            "is_active": bool(
                updated_user.get("is_active", 1)
            ),
            "is_admin": bool(
                updated_user.get("is_admin", 0)
            ),
            "created_at": updated_user.get("created_at")
        }
    }
@app.post("/auth/change-password")
def change_password(
    data: ChangePasswordRequest,
    user=Depends(get_current_user)
):
    """
    Permite ao utilizador autenticado alterar a palavra-passe.
    Exige a palavra-passe actual para confirmar a identidade.
    """

    current_password = data.current_password
    new_password = data.new_password

# Verificar a palavra-passe actual.
    stored_hash = user.get("password_hash")

    if not stored_hash or not verify_password(
        current_password,
        stored_hash
    ):
        raise HTTPException(
            status_code=400,
            detail="A palavra-passe actual está incorrecta."
    )

# Impedir a reutilização da mesma palavra-passe.
    if verify_password(new_password, stored_hash):
        raise HTTPException(
            status_code=400,
            detail=(
                "A nova palavra-passe deve ser diferente "
                "da palavra-passe actual."
            )
        )

# Gerar o hash seguro da nova palavra-passe.
    new_password_hash = hash_password(new_password)

# Guardar na base de dados.
    updated = update_user_password(
        user["id"],
        new_password_hash
    )

    if not updated:
        raise HTTPException(
            status_code=500,
            detail="Não foi possível actualizar a palavra-passe."
        )

    return {
        "success": True,
        "message": "Palavra-passe alterada com sucesso."
    }
# ============================================================
# AUTH — ATUALIZAR FOTOGRAFIA DO PERFIL
# ============================================================

@app.post("/auth/me/photo")
async def update_my_profile_photo(
    file: UploadFile = File(...),
    user=Depends(get_current_user)
):
    """Envia a fotografia para Cloudinary e guarda apenas o URL no PostgreSQL."""

    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    filename_extension = Path(file.filename or "").suffix.lower()
    supported_extensions = {
        ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp",
        ".tif", ".tiff", ".avif", ".heic", ".heif", ".ico"
    }
    supported_mime_types = {
        "image/jpeg", "image/png", "image/webp", "image/gif",
        "image/bmp", "image/x-ms-bmp", "image/tiff",
        "image/avif", "image/heic", "image/heif",
        "image/vnd.microsoft.icon", "image/x-icon"
    }

    if content_type == "image/svg+xml" or filename_extension == ".svg":
        raise HTTPException(status_code=415, detail="O formato SVG não é aceite para fotografias de perfil.")
    if not content_type.startswith("image/") and filename_extension not in supported_extensions:
        raise HTTPException(status_code=415, detail="O ficheiro enviado não é reconhecido como imagem.")
    # Aceitar qualquer MIME image/* reconhecido pelo navegador; o Cloudinary
    # valida o conteúdo real e só armazena formatos de imagem suportados.

    extension = filename_extension if filename_extension in supported_extensions else ".img"
    max_size = 4 * 1024 * 1024
    content = await file.read(max_size + 1)

    if not content:
        raise HTTPException(
            status_code=400,
            detail="O ficheiro enviado está vazio."
        )

    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail="A fotografia não pode ultrapassar 4 MB."
        )

    signatures = {
        ".jpg": content.startswith(bytes.fromhex("FFD8FF")),
        ".jpeg": content.startswith(bytes.fromhex("FFD8FF")),
        ".png": content.startswith(bytes.fromhex("89504E470D0A1A0A")),
        ".webp": len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP",
        ".gif": content.startswith((b"GIF87a", b"GIF89a")),
        ".bmp": content.startswith(b"BM"),
        ".tif": content.startswith((b"II*\x00", b"MM\x00*")),
        ".tiff": content.startswith((b"II*\x00", b"MM\x00*"))
    }
    if extension in signatures and not signatures[extension]:
        raise HTTPException(status_code=400, detail="O conteúdo do ficheiro não corresponde ao formato de imagem indicado.")
    if extension in {".avif", ".heic", ".heif"} and not (len(content) >= 12 and content[4:8] == b"ftyp"):
        raise HTTPException(status_code=400, detail="O ficheiro AVIF/HEIC não parece ser uma imagem válida.")
    if not content:
        raise HTTPException(status_code=400, detail="O ficheiro enviado está vazio.")

    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    api_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
    api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()

    if not all((cloud_name, api_key, api_secret)):
        logger.error("Cloudinary não está completamente configurado no ambiente.")
        raise HTTPException(
            status_code=503,
            detail="O serviço de imagens não está configurado. Contacta o suporte."
        )

    timestamp = int(time.time())
    folder = "studiomusic/profiles"
    signature_payload = f"folder={folder}&timestamp={timestamp}{api_secret}"
    signature = hashlib.sha1(signature_payload.encode("utf-8")).hexdigest()
    filename = f"profile_{user['id']}{extension}"

    try:
        upload_response = requests.post(
            f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload",
            data={
                "api_key": api_key,
                "timestamp": timestamp,
                "folder": folder,
                "signature": signature
            },
            files={
                "file": (filename, content, file.content_type)
            },
            timeout=45
        )

        try:
            cloud_result = upload_response.json()
        except ValueError:
            cloud_result = {}

        if upload_response.status_code not in (200, 201):
            logger.error(
                "Cloudinary rejeitou o upload do avatar: HTTP %s - %s",
                upload_response.status_code,
                cloud_result.get("error", {}).get("message", "resposta inválida")
            )
            raise HTTPException(
                status_code=502,
                detail="Não foi possível enviar a fotografia para o serviço de imagens."
            )

        photo_url = cloud_result.get("secure_url")
        if not photo_url or not photo_url.startswith("https://"):
            logger.error("Cloudinary não devolveu um secure_url válido para o avatar.")
            raise HTTPException(
                status_code=502,
                detail="O serviço de imagens não devolveu um endereço válido."
            )

        updated_user = update_user_photo(
            user_id=user["id"],
            foto=photo_url
        )

        if not updated_user:
            raise HTTPException(
                status_code=404,
                detail="Utilizador não encontrado."
            )

        return {
            "success": True,
            "message": "Fotografia atualizada com sucesso.",
            "foto": photo_url,
            "user": {
                "id": updated_user["id"],
                "name": updated_user["name"],
                "email": updated_user["email"],
                "foto": updated_user.get("foto"),
                "sobremim": updated_user.get("sobremim") or ""
            }
        }

    except HTTPException:
        raise
    except requests.RequestException:
        logger.exception("Falha de comunicação com o Cloudinary ao carregar avatar.")
        raise HTTPException(
            status_code=502,
            detail="Não foi possível contactar o serviço de imagens. Tenta novamente."
        )
    except Exception:
        logger.exception("Erro inesperado ao guardar a fotografia do perfil.")
        raise HTTPException(
            status_code=500,
            detail="Não foi possível guardar a fotografia."
        )
    finally:
        await file.close()

# ============================================================
# GERAR MÚSICA
# ============================================================

def get_user_paid_subscription(user_id: int) -> bool:
    """True apenas quando existe uma assinatura activa de um plano pago."""
    subscription = get_user_subscription(user_id)
    if not subscription or str(subscription.get("status") or "").lower() != "active":
        return False
    try:
        return Decimal(str(subscription.get("plan_price") or "0")) > 0
    except (TypeError, ValueError, ArithmeticError):
        return False


def is_mureka_test_user(user: dict) -> bool:
    email = str(user.get("email") or "").strip().lower()
    return bool(MUREKA_TEST_MODE and email and email in MUREKA_TEST_EMAILS)


@app.post("/api/music/upload-source")
async def upload_source_audio(
    file: UploadFile = File(...),
    purpose: str = Form(default="reference"),
    user=Depends(get_current_user)
):
    """Envia o áudio de referência recebido ao backend e à API Mureka."""
    if not MUSIC_MOCK_MODE and not MUREKA_API_KEY:
        raise HTTPException(status_code=503, detail="MUREKA_API_KEY não configurada no servidor.")
    admin_access = bool(user.get("is_admin"))
    if MUSIC_MOCK_MODE and not admin_access:
        raise HTTPException(status_code=503, detail="O modo de teste simulado está activo apenas para administradores.")
    if not admin_access and not get_user_paid_subscription(user["id"]) and not is_mureka_test_user(user):
        raise HTTPException(status_code=403, detail="O envio de áudio requer uma subscrição paga ou acesso de teste autorizado.")
    if purpose not in {"reference", "instrumental"}:
        raise HTTPException(status_code=400, detail="Finalidade de áudio inválida.")

    filename = Path(file.filename or "reference.mp3").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".mp3", ".m4a"}:
        raise HTTPException(status_code=415, detail="A Mureka aceita áudio de referência em MP3 ou M4A.")

    content = await file.read(10 * 1024 * 1024 + 1)
    await file.close()
    if not content:
        raise HTTPException(status_code=400, detail="O ficheiro de áudio está vazio.")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="O áudio de referência deve ter menos de 10 MB.")

    # Validar a duração antes de enviar à Mureka (também no modo MOCK).
    try:
        audio_file = MutagenFile(io.BytesIO(content))
        audio_duration = float(audio_file.info.length) if audio_file and audio_file.info else 0
    except Exception:
        audio_duration = 0
    if audio_duration <= 0:
        raise HTTPException(status_code=415, detail="Não foi possível ler a duração do áudio. Envia um ficheiro MP3 ou M4A válido.")
    if audio_duration > MAX_REFERENCE_AUDIO_DURATION:
        raise HTTPException(status_code=400, detail=f"O áudio de referência não pode ultrapassar {MAX_REFERENCE_AUDIO_DURATION} segundos. O ficheiro tem {audio_duration:.1f} segundos.")

    if MUSIC_MOCK_MODE:
        return {
            "success": True,
            "mock": True,
            "reference_id": f"mock-reference-{int(time.time())}",
            "instrumental_id": f"mock-reference-{int(time.time())}" if purpose == "instrumental" else None,
            "filename": filename,
            "size_bytes": len(content),
            "message": "Áudio validado localmente; não foi enviado à Mureka."
        }

    try:
        response = requests.post(
            f"{MUREKA_BASE_URL}/v1/files/upload",
            headers={"Authorization": f"Bearer {MUREKA_API_KEY}"},
            data={"purpose": purpose},
            files={"file": (filename, content, file.content_type or "audio/mpeg")},
            timeout=60
        )
        try:
            result = response.json()
        except ValueError:
            result = {"message": response.text[:1000]}
        if response.status_code not in {200, 201}:
            logger.error("Mureka reference upload failed (%s): %s", response.status_code, result)
            raise HTTPException(status_code=502, detail=f"A Mureka não aceitou o áudio de referência: {result.get('error', result.get('message', 'erro do fornecedor'))}")
        reference_id = result.get("id") or result.get("reference_id")
        if not reference_id:
            raise HTTPException(status_code=502, detail="A Mureka não devolveu o ID do áudio de referência.")
        return {"success": True, "reference_id": str(reference_id),
                "instrumental_id": str(reference_id) if purpose == "instrumental" else None,
                "filename": filename, "size_bytes": len(content)}
    except HTTPException:
        raise
    except requests.RequestException as exc:
        logger.warning("Mureka reference upload connection error: %s", exc)
        raise HTTPException(status_code=502, detail="Não foi possível enviar o áudio para a Mureka.")


@app.post("/api/music/clone-voice")
async def clone_voice_sample(
    file: UploadFile = File(...),
    authorized: bool = Form(default=False),
    user=Depends(get_current_user)
):
    """Cria um Vocal ID Mureka apenas para uma voz que o utilizador tem direito a usar."""
    if not MUSIC_MOCK_MODE and not MUREKA_API_KEY:
        raise HTTPException(status_code=503, detail="MUREKA_API_KEY não configurada no servidor.")
    if MUSIC_MOCK_MODE and not bool(user.get("is_admin")):
        raise HTTPException(status_code=503, detail="O modo de teste simulado está activo apenas para administradores.")
    if not bool(user.get("is_admin")) and not get_user_paid_subscription(user["id"]):
        raise HTTPException(status_code=403, detail="A clonagem vocal requer uma subscrição paga activa.")
    if not authorized:
        raise HTTPException(status_code=400, detail="Confirma que tens autorização para utilizar esta voz.")
    filename = Path(file.filename or "voice.mp3").name
    if Path(filename).suffix.lower() not in {".mp3", ".m4a"}:
        raise HTTPException(status_code=415, detail="A amostra vocal deve ser MP3 ou M4A.")
    content = await file.read(10 * 1024 * 1024 + 1)
    await file.close()
    if not content:
        raise HTTPException(status_code=400, detail="A amostra vocal está vazia.")
    if len(content) >= 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="A amostra vocal deve ter menos de 10 MB.")
    if MUSIC_MOCK_MODE:
        return {
            "success": True,
            "mock": True,
            "vocal_id": f"mock-vocal-{int(time.time())}",
            "message": "A amostra foi validada; não foi enviada à Mureka nem foi criada uma voz real."
        }

    try:
        response = requests.post(
            f"{MUREKA_BASE_URL}/v1/song/vocal-clone",
            headers={"Authorization": f"Bearer {MUREKA_API_KEY}"},
            files={"file": (filename, content, file.content_type or "audio/mpeg")},
            timeout=60
        )
        try:
            result = response.json()
        except ValueError:
            result = {"message": response.text[:1000]}
        if response.status_code not in {200, 201}:
            logger.warning("Mureka vocal clone rejected (%s): %s", response.status_code, result)
            detail = result.get("error") or result.get("message") or result
            raise HTTPException(status_code=502, detail=f"A Mureka não aceitou a amostra vocal: {detail}")
        vocal_id = result.get("vocal_id") or result.get("id")
        if not vocal_id:
            raise HTTPException(status_code=502, detail="A Mureka não devolveu o ID da voz.")
        return {"success": True, "vocal_id": str(vocal_id)}
    except HTTPException:
        raise
    except requests.RequestException as exc:
        logger.warning("Mureka vocal clone connection error: %s", exc)
        raise HTTPException(status_code=502, detail="Não foi possível enviar a amostra vocal para a Mureka.")


@app.post("/api/music/generate")
def generate_music(data: GenerateMusicRequest, user=Depends(get_current_user)):
    """Cria uma tarefa de música na Mureka, mantendo a cobrança de créditos."""
    if not MUSIC_MOCK_MODE and not MUREKA_API_KEY:
        raise HTTPException(status_code=503, detail="MUREKA_API_KEY não configurada no servidor.")

    # O modo mock é exclusivo do administrador e nunca contacta a Mureka nem consome créditos.
    if MUSIC_MOCK_MODE and not bool(user.get("is_admin")):
        raise HTTPException(status_code=503, detail="O modo de teste simulado está activo apenas para administradores.")

    # O administrador autenticado tem acesso ilimitado sem consumir créditos.
    # O bypass vem do registo do utilizador validado pelo backend, nunca do frontend.
    admin_access = bool(user.get("is_admin"))
    test_access = is_mureka_test_user(user)
    # A oferta promocional permite gerar uma música mesmo sem subscrição paga.
    # O saldo é validado no servidor e o crédito é consumido atomicamente mais abaixo.
    has_available_credit = get_user_credit_balance(int(user["id"])) > 0
    if not admin_access and not get_user_paid_subscription(user["id"]) and not test_access and not has_available_credit:
        raise HTTPException(status_code=403, detail="Sem subscrição activa ou crédito gratuito disponível. A oferta de uma música já foi utilizada; escolha um plano para continuar.")
    if test_access and not admin_access:
        user_songs = get_songs() or []
        test_count = sum(1 for item in user_songs if isinstance(item, dict) and item.get("user_id") is not None and int(item.get("user_id")) == int(user["id"]))
        if test_count >= MUREKA_TEST_MAX_GENERATIONS:
            raise HTTPException(status_code=429, detail=f"Limite de teste atingido ({MUREKA_TEST_MAX_GENERATIONS} gerações).")

    prompt = (data.prompt or "").strip()
    lyrics = (data.lyrics or "").strip()
    style = (data.style or "").strip()
    reference_id = (data.source_reference_id or "").strip()
    if data.source_url and not reference_id:
        raise HTTPException(status_code=400, detail="O áudio precisa de ser enviado primeiro para /api/music/upload-source.")
    if not (prompt or style or lyrics or reference_id):
        raise HTTPException(status_code=400, detail="Indique uma descrição, um estilo musical, forneça a letra ou carregue um áudio de referência.")
    if len(prompt) > 1024 or len(style) > 256:
        raise HTTPException(status_code=400, detail="A descrição não pode ultrapassar 1024 caracteres e o estilo não pode ultrapassar 256 caracteres.")
    if data.vocal_gender not in {None, "m", "f", "male", "female"}:
        raise HTTPException(status_code=400, detail="vocal_gender deve ser m/f ou male/female.")
    vocal_id = (data.vocal_id or "").strip()
    if data.instrumental and vocal_id:
        raise HTTPException(status_code=400, detail="Uma voz clonada não pode ser usada numa geração instrumental.")

    # Apenas o plano Premium pode escolher entre Mureka 7.6 e 9.5.
    # A permissão é confirmada no backend pela subscrição activa, nunca pelo frontend.
    active_subscription = get_user_subscription(user["id"])
    premium_access = bool(
        admin_access
        or (
            active_subscription
            and str(active_subscription.get("plan_code") or "").strip().lower() == "premium"
        )
    )
    requested_model = (data.model or "mureka-7.6").strip().lower()
    if requested_model not in {"mureka-7.6", "mureka-9.5"}:
        requested_model = "mureka-7.6"
    model = requested_model if premium_access else "mureka-7.6"
    if model == "mureka-o2" and vocal_id:
        raise HTTPException(status_code=400, detail="O modelo mureka-o2 não aceita um perfil vocal vocal_id.")
    gender = {"m": "male", "f": "female"}.get(data.vocal_gender, data.vocal_gender)
    music_prompt = ", ".join(part for part in (prompt, style) if part)
    if len(music_prompt) > 1024:
        raise HTTPException(status_code=400, detail="A descrição e o estilo juntos não podem ultrapassar 1024 caracteres.")

    generation_notice = None

    if data.instrumental:
        endpoint = "/v1/instrumental/generate"
        if reference_id:
            # A API oficial da Mureka não permite combinar instrumental_id com prompt.
            # A referência é, portanto, o único controlo musical nesta modalidade.
            payload = {"model": model, "instrumental_id": reference_id, "n": 1}
            if music_prompt:
                generation_notice = "A Mureka utilizou o áudio de referência como controlo musical. O prompt escrito não foi combinado porque a API não permite essa combinação."
        else:
            payload = {"model": model, "prompt": music_prompt, "n": 1}
            if model == "mureka-9.5" and data.duration:
                payload["duration"] = max(120, min(300, int(data.duration)))
    elif lyrics:
        endpoint = "/v1/song/generate"
        payload = {"model": model, "lyrics": lyrics, "n": 1}
        if reference_id:
            # Para preservar o estilo do áudio, enviamos lyrics + reference_id.
            # A API não documenta prompt + reference_id como combinação suportada.
            payload["reference_id"] = reference_id
            if music_prompt:
                generation_notice = "A Mureka utilizou o áudio de referência para orientar o estilo. O prompt escrito não foi combinado porque a API não documenta essa combinação."
        elif music_prompt:
            payload["prompt"] = music_prompt
        if gender:
            payload["gender"] = gender
        if vocal_id:
            payload["vocal_id"] = vocal_id
        if not reference_id and model == "mureka-9.5" and data.duration:
            payload["duration"] = max(120, min(300, int(data.duration)))
    else:
        if reference_id:
            raise HTTPException(
                status_code=400,
                detail="Para gerar uma música com voz usando áudio de referência, forneça também a letra. A Mureka exige letra neste modo."
            )
        endpoint = "/v1/song/easy-generate"
        payload = {"model": model, "prompt": music_prompt, "n": 1}
        if gender:
            payload["gender"] = gender
        if vocal_id:
            payload["vocal_id"] = vocal_id
        if model == "mureka-9.5" and data.duration:
            payload["duration"] = max(120, min(300, int(data.duration)))

    title = (data.title or "Nova música StudioMusic.AI").strip()[:100]

    # Diagnóstico seguro: regista apenas metadados do pedido, nunca a letra,
    # o prompt completo, ficheiros de áudio ou credenciais.
    logger.info(
        "Music generation prepared: provider=%s user_id=%s model=%s endpoint=%s "
        "instrumental=%s lyrics_chars=%s has_reference=%s has_vocal_id=%s payload_fields=%s",
        "mock" if MUSIC_MOCK_MODE else "mureka",
        user.get("id"),
        model,
        endpoint,
        bool(data.instrumental),
        len(lyrics),
        bool(reference_id),
        bool(vocal_id),
        sorted(payload.keys())
    )

    if MUSIC_MOCK_MODE:
        # Diagnóstico detalhado para administradores: mostra exactamente os dados
        # preparados para a Mureka, sem executar a chamada nem consumir créditos.
        omitted_fields = []
        if reference_id and music_prompt and (data.instrumental or lyrics):
            omitted_fields.append({
                "field": "prompt",
                "reason": (
                    "Com áudio de referência, a modalidade instrumental utiliza "
                    "instrumental_id como controlo; a API não documenta a combinação com prompt."
                    if data.instrumental else
                    "Com letra e áudio de referência, o pedido envia lyrics + reference_id; "
                    "a combinação adicional com prompt não está documentada pela Mureka."
                )
            })
        if not lyrics and not data.instrumental and reference_id:
            omitted_fields.append({
                "field": "reference_id",
                "reason": "A geração de música com voz e áudio de referência exige letra neste fluxo."
            })
        if not gender:
            omitted_fields.append({
                "field": "gender",
                "reason": "Não foi seleccionado um género vocal."
            })
        if not vocal_id:
            omitted_fields.append({
                "field": "vocal_id",
                "reason": "Não foi indicado um perfil vocal."
            })
        if model != "mureka-9.5" or not data.duration or reference_id:
            omitted_fields.append({
                "field": "duration",
                "reason": "A duração só é incluída neste fluxo para mureka-9.5 quando indicada e sem áudio de referência."
            })

        return {
            "success": True,
            "mock": True,
            "provider": "mock",
            "model": model,
            "endpoint": endpoint,
            "title": title,
            "message": "Teste técnico concluído. Os dados foram validados e o pedido foi preparado, mas nenhuma música foi gerada, nenhum crédito foi descontado e nenhuma chamada foi enviada à Mureka.",
            "provider_call_performed": False,
            "credits_consumed": False,
            "input_received": {
                "prompt": prompt,
                "style": style,
                "lyrics": lyrics,
                "source_reference_id": reference_id or None,
                "source_url_provided": bool(data.source_url),
                "vocal_id": vocal_id or None,
                "vocal_gender": gender,
                "instrumental": bool(data.instrumental),
                "requested_model": requested_model,
                "effective_model": model,
                "duration": data.duration
            },
            "prepared_payload": payload,
            "omitted_fields": omitted_fields,
            "generation_notice": generation_notice,
            "diagnostics": {
                "prompt_characters": len(prompt),
                "style_characters": len(style),
                "combined_prompt_characters": len(music_prompt),
                "lyrics_characters": len(lyrics),
                "has_reference_audio": bool(reference_id),
                "has_vocal_id": bool(vocal_id),
                "instrumental": bool(data.instrumental),
                "payload_fields": sorted(payload.keys())
            }
        }

    credit_lot_id = None if (test_access or admin_access) else consume_user_credit(user["id"])
    if not (test_access or admin_access) and credit_lot_id is None:
        available = get_user_credit_balance(user["id"])
        raise HTTPException(status_code=402, detail=f"Créditos insuficientes. Saldo actual: {available}.")

    # Créditos promocionais de registo/convite permitem música completa ou instrumental
    # no modelo económico 7.6, com o mesmo consumo de um crédito.
    credit_source = get_credit_lot_source(credit_lot_id) if credit_lot_id is not None else None
    promotional_credit = credit_source in {"signup", "referral"}
    if promotional_credit:
        model = "mureka-7.6"
        payload["model"] = "mureka-7.6"
    song_prompt = prompt or lyrics or style or "Música completa StudioMusic.AI"
    try:
        song = create_song(
            title=title, prompt=song_prompt, model=model,
            duration=(max(120, min(300, int(data.duration)))
                      if model == "mureka-9.5" and data.duration and not reference_id else 180),
            instrumental=data.instrumental, status="pending",
            user_id=user["id"], is_public=False
        )
        song_id = song["id"]
    except Exception as exc:
        if credit_lot_id is not None:
            restore_user_credit(credit_lot_id)
        logger.exception("Could not create local song record")
        raise HTTPException(status_code=500, detail="Não foi possível registar a música. O crédito foi reposto.")

    try:
        response = requests.post(
            f"{MUREKA_BASE_URL}{endpoint}",
            headers={"Authorization": f"Bearer {MUREKA_API_KEY}", "Content-Type": "application/json"},
            json=payload, timeout=60
        )
        try:
            result = response.json()
        except ValueError:
            result = {"message": response.text[:1000]}
        logger.info(
            "Mureka generation response: http_status=%s response_keys=%s has_task_id=%s",
            response.status_code,
            sorted(result.keys()) if isinstance(result, dict) else [],
            bool(isinstance(result, dict) and (result.get("id") or result.get("task_id") or result.get("generation_id")))
        )
        if response.status_code not in {200, 201, 202}:
            update_song(song_id=song_id, status="failed", error_message=str(result)[:2000])
            if credit_lot_id is not None:
                restore_user_credit(credit_lot_id)
            detail = (result.get("error") or {}).get("message") if isinstance(result.get("error"), dict) else result.get("error")
            detail = detail or result.get("message") or result
            raise HTTPException(status_code=502, detail=f"A Mureka recusou o pedido ({response.status_code}): {detail}")

        generation_id = result.get("id") or result.get("task_id") or result.get("generation_id")
        if not generation_id:
            update_song(song_id=song_id, status="failed", error_message="Resposta Mureka sem ID da tarefa.")
            if credit_lot_id is not None:
                restore_user_credit(credit_lot_id)
            raise HTTPException(status_code=502, detail="A Mureka não devolveu o identificador da tarefa.")
        generation_json = {
            "provider": "mureka", "mode": "generate",
            "submission": result, "credit_lot_id": credit_lot_id,
            "credit_source": credit_source,
            "referral_reward": credit_source == "referral",
            "admin_unlimited_generation": admin_access,
            "reference_id": reference_id or None,
            "vocal_id": vocal_id or None
        }
        update_song(song_id=song_id, task_id=str(generation_id), generation_json=json.dumps(generation_json))
        return {"success": True, "song_id": song_id, "generation_id": str(generation_id),
                "status": result.get("status", "queued"), "provider": "mureka",
                "notice": generation_notice,
                "message": "Pedido aceite pela Mureka. Consulte o estado para acompanhar a geração."}
    except HTTPException:
        raise
    except requests.RequestException as exc:
        update_song(song_id=song_id, status="failed", error_message=str(exc)[:2000])
        if credit_lot_id is not None:
            restore_user_credit(credit_lot_id)
        logger.warning("Mureka generation connection error: %s", exc)
        raise HTTPException(status_code=502, detail="Não foi possível comunicar com a Mureka.")


# ============================================================
# MINHAS MÚSICAS E FAVORITOS — ROTAS ESTÁTICAS
# Devem ficar antes de /api/music/{song_id}, pois "favorites"
# seria interpretado como song_id e causaria erro 422.
# ============================================================

@app.get("/api/music")
def list_user_music(user=Depends(get_current_user)):
    # Filtrar no PostgreSQL evita carregar músicas de todos os utilizadores
    # para depois as descartar no backend.
    songs = get_songs(user_id=int(user["id"])) or []
    return [serialize_song(song, user=user) for song in songs]


@app.get("/api/music/favorites")
def list_user_favorites(user=Depends(get_current_user)):
    favorite_items = get_favorites(user["id"]) or []
    result = []

    for item in favorite_items:
        if not isinstance(item, dict):
            continue

        # DB implementations may return a joined song or a favorite row.
        nested_song = item.get("song") or item.get("music")
        if isinstance(nested_song, dict):
            song = nested_song
        else:
            song_id = item.get("song_id") or item.get("music_id") or item.get("id")
            try:
                song = get_song(int(song_id)) if song_id is not None else None
            except (TypeError, ValueError):
                song = None
            if song is None and item.get("title"):
                song = item

        if song:
            result.append(serialize_song(song, user=user))

    return result



# ============================================================
@app.get("/api/music/{song_id}/status")
def get_music_generation_status(song_id: int, background_tasks: BackgroundTasks, user=Depends(get_current_user)):
    song = get_song(song_id)
    if not song or (song.get("user_id") != user["id"] and not user.get("is_admin")):
        raise HTTPException(status_code=404, detail="Geração não encontrada.")
    if song.get("status") in {"completed", "failed"} or not song.get("task_id"):
        if song.get("status") == "completed" and not song.get("cover_url"):
            song = ensure_song_cover(song)
        return serialize_song(song, user=user)

    try:
        gen_json = json.loads(song.get("generation_json") or "{}")
    except (TypeError, ValueError):
        gen_json = {}
    task_id = str(song.get("task_id"))
    if not MUREKA_API_KEY:
        raise HTTPException(status_code=503, detail="MUREKA_API_KEY não configurada.")
    url = f"{MUREKA_BASE_URL}/v1/song/query/{task_id}"
    headers = {"Authorization": f"Bearer {MUREKA_API_KEY}"}
    provider_name = "Mureka"

    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        result = response.json()
    except requests.RequestException as exc:
        logger.warning("Generation status query failed (%s): %s", provider_name, exc)
        raise HTTPException(status_code=502, detail=f"Não foi possível consultar o estado na {provider_name}.")

    state = str(result.get("status") or "processing").strip().lower()
    choices = result.get("choices") or result.get("clips") or []
    first = choices[0] if choices and isinstance(choices[0], dict) else {}
    audio_url = first.get("url") or first.get("audio_url") or first.get("mp3_url") or first.get("wav_url") or result.get("audio_url") or result.get("url")
    cover_url = first.get("image_url") or first.get("cover_url") or result.get("image_url")
    gen_json["result"] = result
    changes = {"generation_json": json.dumps(gen_json)}

    if state in {"succeeded", "success", "complete", "completed"}:
        if audio_url:
            changes.update(status="completed", audio_url=audio_url)
            # Preserve any cover already saved; provider cover is preferred.
            if cover_url:
                changes["cover_url"] = cover_url
        else:
            state = "processing"
    elif state in {"failed", "error", "timeouted", "cancelled", "canceled"}:
        failure = str(result.get("failed_reason") or result.get("error") or result.get("message") or f"A geração falhou na {provider_name}.")[:1000]
        changes.update(status="failed", error_message=failure)
        if not gen_json.get("credit_restored"):
            credit_lot_id = gen_json.get("credit_lot_id")
            if credit_lot_id:
                restore_user_credit(credit_lot_id)
            gen_json["credit_restored"] = True
            changes["generation_json"] = json.dumps(gen_json)

    was_completed = song.get("status") == "completed"
    update_song(song_id=song_id, **changes)
    if changes.get("status") == "completed" and not was_completed and song.get("user_id"):
        background_tasks.add_task(
            send_user_email_notification,
            int(song["user_id"]),
            "music_completed",
            "A tua música está pronta!",
            f"A tua música \"{song.get('title') or 'Nova música'}\" foi gerada com sucesso. "
            "Já podes ouvi-la e descarregá-la na tua biblioteca StudioMusic.AI.",
            f"music-completed-{song_id}"
        )
    refreshed = get_song(song_id)
    if refreshed and refreshed.get("status") == "completed" and not refreshed.get("cover_url"):
        refreshed = ensure_song_cover(refreshed)
    serialized = serialize_song(refreshed, user=user)
    serialized["clips"] = choices
    serialized["generation_status"] = state
    if state in {"failed", "error", "timeouted", "cancelled", "canceled"}:
        serialized["generation_error"] = str(result.get("failed_reason") or result.get("error") or result.get("message") or "A geração falhou.")[:1000]
    return serialized


@app.get(
    "/api/music/{song_id}"
)
def get_music(
    song_id: int,

    user=Depends(
        get_current_user
    )
):

    song = require_song_access(
        song_id,
        user
    )

    return serialize_song(
        song,
        user=user
    )


# ============================================================
# DELETE MÚSICA
#
# Somente proprietário ou admin.
# ============================================================

@app.delete(
    "/api/music/{song_id}"
)
def remove_music(
    song_id: int,

    user=Depends(
        get_current_user
    )
):

    song = require_song_owner(
        song_id,
        user
    )

    audio_file = song.get(
        "audio_file"
    )

    deleted = delete_song(
        song_id
    )

    if not deleted:

        raise HTTPException(
            status_code=404,
            detail="Música não encontrada."
        )

    # --------------------------------------------------------
    # Apagar ficheiro
    # --------------------------------------------------------

    if audio_file:

        path = (
            MUSIC_DIR /
            Path(
                str(audio_file)
            ).name
        )

        try:

            if path.exists():

                path.unlink()

        except Exception:

            pass

    return {

        "success": True,

        "message":
            "Música eliminada com sucesso.",

        "id":
            song_id
    }


@app.post(
    "/api/music/{song_id}/favorite"
)
def favorite_music(
    song_id: int,

    user=Depends(
        get_current_user
    )
):

    song = require_song_access(
        song_id,
        user
    )

    song_status = str(song.get("status") or "").strip().lower()
    if song_status not in {"completed", "complete", "succeeded", "success"}:
        raise HTTPException(
            status_code=400,
            detail="A música ainda não está disponível."
        )

    added = add_favorite(
        user["id"],
        song_id
    )

    return {

        "success": True,

        "favorite": True,

        "created":
            added
    }


@app.delete(
    "/api/music/{song_id}/favorite"
)
def unfavorite_music(
    song_id: int,

    user=Depends(
        get_current_user
    )
):

    removed = remove_favorite(
        user["id"],
        song_id
    )

    return {

        "success": True,

        "favorite": False,

        "removed":
            removed
    }


# ============================================================
# HISTÓRICO
# ============================================================
@app.post(
    "/api/music/{song_id}/history"
)
def add_music_history(
    song_id: int,

    user=Depends(
        get_current_user
    )
):

    song = require_song_access(
        song_id,
        user
    )

    song_status = str(song.get("status") or "").strip().lower()
    if song_status not in {"completed", "complete", "succeeded", "success"}:
        raise HTTPException(
            status_code=400,
            detail="A música ainda não está disponível."
        )

    add_history(
        user["id"],
        song_id
    )

    return {

        "success": True
    }

# ============================================================
# HISTÓRICO — LISTAR MÚSICAS DO UTILIZADOR
# ============================================================

@app.get("/api/music/history/list")
@app.get("/api/music/history")
def list_history(
    user=Depends(get_current_user)
):
    history = get_history(user["id"])

    result = []

    for song in history:
        if not song:
            continue

        owner_id = song.get("user_id")
        is_public = bool(song.get("is_public", 0))

        # Mostrar músicas próprias ou públicas.
        if (
            owner_id != user["id"]
            and not is_public
            and not bool(user.get("is_admin", 0))
        ):
            continue

        result.append(
            serialize_song(
                song,
                user=user
            )
        )

    return result


@app.delete(
    "/api/music/{song_id}/history"
)
def remove_music_history(
    song_id: int,

    user=Depends(
        get_current_user
    )
):

    removed = remove_history(
        user["id"],
        song_id
    )

    return {

        "success": True,

        "removed":
            removed
    }

@app.delete(
    "/api/music/history"
)
def delete_all_history(
    user=Depends(
        get_current_user
    )
):

    count = clear_history(
        user["id"]
    )

    return {

        "success": True,

        "deleted":
            count
    }


# ============================================================
# COMUNIDADE

# ============================================================
# INTERAÇÕES DA COMUNIDADE
# ============================================================

def community_enrich(song, user_id=None):
    result = serialize_song(song, user=None, include_private_access=False)
    sid = int(song["id"])
    owner_id = song.get("user_id")
    result["likes_count"] = community_like_count(sid)
    result["liked_by_me"] = bool(user_id and community_has_like(user_id, sid))
    result["followers_count"] = community_follow_count(owner_id) if owner_id else 0
    result["following_author"] = bool(user_id and owner_id and community_is_following(user_id, owner_id))
    result["views_count"]=get_community_song_views(song["id"])
    return result

@app.get("/api/community/interactions")
def community_interactions(user=Depends(get_current_user)):
    return {"user_id": user["id"], "likes": [], "following": []}

@app.post("/api/community/{song_id}/like")
def community_like(song_id: int, user=Depends(get_current_user)):
    song = get_public_song(song_id)
    if not song:
        raise HTTPException(status_code=404, detail="Música pública não encontrada.")
    community_set_like(user["id"], song_id, True)
    return {"success": True, "liked": True, "likes_count": community_like_count(song_id)}

@app.delete("/api/community/{song_id}/like")
def community_unlike(song_id: int, user=Depends(get_current_user)):
    community_set_like(user["id"], song_id, False)
    return {"success": True, "liked": False, "likes_count": community_like_count(song_id)}

@app.post("/api/community/users/{author_id}/follow")
def community_follow(author_id: int, user=Depends(get_current_user)):
    if author_id == user["id"]:
        raise HTTPException(status_code=400, detail="Não podes seguir a tua própria conta.")
    if not get_user_by_id(author_id):
        raise HTTPException(status_code=404, detail="Autor não encontrado.")
    community_set_follow(user["id"], author_id, True)
    return {"success": True, "following": True, "followers_count": community_follow_count(author_id)}

@app.delete("/api/community/users/{author_id}/follow")
def community_unfollow(author_id: int, user=Depends(get_current_user)):
    community_set_follow(user["id"], author_id, False)
    return {"success": True, "following": False, "followers_count": community_follow_count(author_id)}

@app.get("/api/community/me/state")
def community_my_state(user=Depends(get_current_user)):
    with __import__("database").get_connection() as connection:
        likes = [r[0] for r in connection.execute("SELECT song_id FROM community_likes WHERE user_id=?", (user["id"],))]
        following = [r[0] for r in connection.execute("SELECT following_id FROM user_follows WHERE follower_id=?", (user["id"],))]
    return {"user_id": user["id"], "likes": likes, "following": following}

#=========================================================
# COMUNIDADE - ESTATISTICA DO UTILIZADOR AUTÊNTICADO
#========================================================
@app.get("/api/community/me/stats")
def get_my_community_stats(
    user=Depends(get_current_user)
):
    """ Devolve as caracteristicas reais da comunidade
    Pertencentes ao utilizador autenticado.
    """
    try:
        user_id= int(user["id"])
        stats = get_user_community_stats(user_id)

        return {
            "success": True,
            "published_count": stats.get(
                "published_count", 0
            ),
            "views_count": get_user_community_views(user_id),
            "likes_received": stats.get(
                "likes_received", 0
            ),
            "followers_count": stats.get(
                "followers_count", 0
            ),
            "following_count": stats.get(
                "following_count", 0
            )
        }
    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "Erro ao carregar estatisticas da comunidade"
        )

        raise HTTPException(
            status_code=500,
            detail="Não foi possivel carregar as estatisticas da comunidade."
        )

@app.get(
    "/api/community"
)
def community_songs(
    limit: int = Query(
        default=100,
        ge=1,
        le=500
    )
):

    songs = get_public_songs(
        limit=limit
    )

    return [community_enrich(song) for song in songs]


@app.get(
    "/api/community/{song_id}"
)
def community_song(
    song_id: int
):

    song = get_public_song(
        song_id
    )

    if not song:

        raise HTTPException(
            status_code=404,
            detail=(
                "Música pública não encontrada."
            )
        )

    return serialize_song(
        song,
        user=None,
        include_private_access=False
    )

# ============================================================
# COMUNIDADE — PUBLICAÇÕES DO UTILIZADOR AUTENTICADO
# ============================================================

@app.get("/api/community/me/songs")
def get_my_community_songs(
    limit: int = 100,
    user=Depends(get_current_user)
):
    """
    Devolve as músicas publicadas na comunidade
    pelo utilizador autenticado.
    """

    try:

        user_id = int(user["id"])

        # Limitar quantidade de resultados.
        limit = max(1, min(limit, 200))

        songs = get_user_community_songs(
            user_id=user_id,
            limit=limit
        )

        publications = []

        for song in songs:

            # Utilizar a função existente do main.py
            # para serializar as músicas públicas.
            publication = community_enrich(
                song,
                user_id=user_id
            )

            publications.append(publication)

        return {
            "success": True,
            "published_count": len(publications),
            "publications": publications
        }

    except HTTPException:
        raise

    except Exception:

        logger.exception(
            "Erro ao carregar publicações da comunidade"
        )

        raise HTTPException(
            status_code=500,
            detail="Não foi possível carregar as publicações da comunidade."
        )
# ============================================================
# PUBLICAR NA COMUNIDADE
#
# SOMENTE o proprietário ou admin.
# ============================================================

@app.post(
    "/api/community/{song_id}/publish"
)
def publish_song(
    song_id: int,

    user=Depends(
        get_current_user
    )
):

    song = require_song_owner(
        song_id,
        user
    )

    if song.get(
        "status"
    ) != "completed":

        raise HTTPException(
            status_code=400,
            detail=(
                "Só é possível publicar "
                "músicas concluídas."
            )
        )

    set_song_public(
        song_id,
        True
    )

    updated = get_song(
        song_id
    )

    return {

        "success": True,

        "message":
            "Música publicada na comunidade.",

        "song":
            serialize_song(
                updated,
                user=user
            )
    }


# ============================================================
# RETIRAR DA COMUNIDADE
# ============================================================

@app.delete(
    "/api/community/{song_id}/publish"
)
def unpublish_song(
    song_id: int,

    user=Depends(
        get_current_user
    )
):

    song = require_song_owner(
        song_id,
        user
    )

    set_song_public(        song_id,
        False
    )

    updated = get_song(
        song_id
    )

    return {

        "success": True,

        "message":
            "Música retirada da comunidade.",

        "song":
            serialize_song(
                updated,
                user=user
            )
    }

# ============================================================
# COMUNIDADE — REGISTAR VISUALIZAÇÃO
# ============================================================

@app.post("/api/community/{song_id}/view")
def register_song_view(
    song_id: int,
    request: Request
):
    """
    Regista uma visualização de uma música pública.

    Não exige autenticação para permitir visitantes.
    """

    song = get_public_song(song_id)

    if not song:
        raise HTTPException(
            status_code=404,
            detail="Música pública não encontrada."
        )

    # Identificar o visitante sem guardar o IP em texto.
    client_ip = (
        request.client.host
        if request.client
        else "unknown"
    )

    user_agent = request.headers.get(
        "user-agent",
        ""
    )[:300]

    # Usa a chave secreta já configurada no backend.
    # SECRET_KEY deve ser a mesma utilizada pelo JWT.
    identity = f"{client_ip}|{user_agent}"

    viewer_key = hmac.new(
        JWT_SECRET_KEY.encode("utf-8"),
        identity.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    registered = register_community_view(
        song_id=song_id,
        viewer_key=viewer_key
    )

    return {
        "success": True,
        "registered": registered,
        "views_count": get_community_song_views(song_id)
    }
# ============================================================
# ÁUDIO
#
# Esta rota protege arquivos privados.
#
# Público:
#   /api/audio/123
#
# Privado:
#   /api/audio/123?token=...
# ============================================================

@app.get(
    "/api/audio/{song_id}"
)
def serve_audio(
    song_id: int,

    token: Optional[str] = Query(
        default=None
    ),

    authorization: Optional[str] = Header(
        default=None
    )
):

    song = get_song(
        song_id
    )

    if not song:

        raise HTTPException(
            status_code=404,
            detail="Áudio não encontrado."
        )

    if song.get(
        "status"
    ) != "completed":

        raise HTTPException(
            status_code=404,
            detail="Áudio ainda não disponível."
        )

    audio_file = song.get(
        "audio_file"
    )

    if not audio_file:

        raise HTTPException(
            status_code=404,
            detail="Ficheiro de áudio não encontrado."
        )

    # --------------------------------------------------------
    # Música pública
    # --------------------------------------------------------

    is_public = bool(
        song.get(
            "is_public",
            0
        )
    )

    if not is_public:

        # ----------------------------------------------------
        # Primeiro tenta token de áudio.
        # ----------------------------------------------------

        audio_payload = None

        if token:

            audio_payload = decode_audio_token(
                token
            )

        if audio_payload:

            try:

                token_song_id = int(
                    audio_payload.get(
                        "song_id"
                    )
                )

                token_user_id = int(
                    audio_payload.get(
                        "user_id"
                    )
                )

            except Exception:

                raise HTTPException(
                    status_code=403,
                    detail="Token de áudio inválido."
                )

            if token_song_id != song_id:

                raise HTTPException(
                    status_code=403,
                    detail="Token não corresponde à música."
                )

            if (
                song.get("user_id") != token_user_id
                and not bool(audio_payload.get("is_admin", False))
            ):
                raise HTTPException(
                    status_code=403,
                    detail="Sem permissão para este áudio."
                )

        else:

            # ------------------------------------------------
            # Tenta Authorization Bearer.
            # ------------------------------------------------

            bearer = extract_bearer_token(
                authorization
            )

            if not bearer:

                raise HTTPException(
                    status_code=403,
                    detail="Áudio privado."
                )

            payload = decode_token(
                bearer
            )

            try:

                user_id = int(
                    payload.get(
                        "user_id",
                        payload.get(
                            "sub"
                        )
                    )
                )

            except Exception:

                raise HTTPException(
                    status_code=403,
                    detail="Token inválido."
                )

            is_admin = bool(
                payload.get(
                    "is_admin",
                    False
                )
            )

            if (
                not is_admin
                and
                song.get(
                    "user_id"
                ) != user_id
            ):

                raise HTTPException(
                    status_code=403,
                    detail="Sem permissão para este áudio."
                )

    # --------------------------------------------------------
    # Caminho seguro
    # --------------------------------------------------------

    filename = Path(
        str(audio_file)
    ).name

    file_path = (
        MUSIC_DIR /
        filename
    )

    if not file_path.exists():

        raise HTTPException(
            status_code=404,
            detail="Ficheiro de áudio não encontrado no servidor."
        )

    # Aplicar metadados ID3 ao MP3 com o título e a descrição guardados
    # na plataforma. Mutagen já faz parte das dependências do backend.
    download_title = str(song.get("title") or "Música StudioMusic.AI").strip()
    download_description = str(
        song.get("description")
        or song.get("prompt")
        or "Música criada com StudioMusic.AI."
    ).strip()

    if file_path.suffix.lower() == ".mp3":
        try:
            from mutagen.mp3 import MP3
            from mutagen.id3 import ID3, TIT2, TPE1, TALB, TPUB, COMM, TXXX

            audio = MP3(str(file_path), ID3=ID3)
            if audio.tags is None:
                audio.add_tags()

            audio.tags.delall("TIT2")
            audio.tags.delall("TPE1")
            audio.tags.delall("TALB")
            audio.tags.delall("TPUB")
            audio.tags.delall("COMM")
            audio.tags.delall("TXXX")

            audio.tags.add(TIT2(encoding=3, text=download_title))
            audio.tags.add(TPE1(encoding=3, text="StudioMusic.AI"))
            audio.tags.add(TALB(encoding=3, text="StudioMusic.AI"))
            audio.tags.add(TPUB(encoding=3, text="StudioMusic.AI"))
            audio.tags.add(COMM(
                encoding=3,
                lang="por",
                desc="Descrição",
                text=download_description
            ))
            audio.tags.add(TXXX(
                encoding=3,
                desc="Plataforma",
                text="StudioMusic.AI"
            ))
            audio.save(v2_version=4)
        except Exception:
            # A falha nos metadados não deve impedir o download do áudio.
            logger.warning(
                "Não foi possível aplicar metadados ID3 à música %s.",
                song_id,
                exc_info=True
            )

    # O nome enviado no Content-Disposition usa o título da música,
    # mantendo a extensão real do ficheiro.
    import re
    safe_title = re.sub(r'[<>:"/\\|?*]+', "", download_title)
    safe_title = re.sub(r"\s+", " ", safe_title).strip()[:120]
    if not safe_title:
        safe_title = "Música StudioMusic.AI"
    download_filename = f"{safe_title}{file_path.suffix or '.mp3'}"

    return FileResponse(
        path=file_path,
        media_type="audio/mpeg",
        filename=download_filename,
        content_disposition_type="attachment"
    )


# ============================================================
# ADMIN — ESTATÍSTICAS
#
# FUTURO
# ============================================================

@app.get("/api/admin/referrals")
def admin_referral_statistics(admin=Depends(require_admin)):
    with get_connection() as connection:
        totals = connection.execute("""
            SELECT
                COUNT(*) AS total_invites,
                COUNT(*) FILTER (WHERE status = 'qualified') AS qualified_invites,
                COUNT(*) FILTER (WHERE status = 'pending') AS pending_invites
            FROM user_referrals
        """).fetchone()
        rewards = connection.execute("""
            SELECT COUNT(*) AS total_rewards
            FROM referral_reward_grants
        """).fetchone()
        top_inviters = connection.execute("""
            SELECT
                users.id AS user_id,
                users.name,
                users.email,
                COUNT(DISTINCT user_referrals.id) AS total_invites,
                COUNT(DISTINCT user_referrals.id) FILTER (
                    WHERE user_referrals.status = 'qualified'
                ) AS qualified_invites,
                COUNT(DISTINCT referral_reward_grants.id) AS rewards_earned
            FROM users
            LEFT JOIN user_referrals
                ON user_referrals.inviter_id = users.id
            LEFT JOIN referral_reward_grants
                ON referral_reward_grants.inviter_id = users.id
            GROUP BY users.id, users.name, users.email
            HAVING COUNT(user_referrals.id) > 0
            ORDER BY qualified_invites DESC, rewards_earned DESC
            LIMIT 100
        """).fetchall()
    return {
        "success": True,
        "total_invites": int(totals["total_invites"] or 0),
        "qualified_invites": int(totals["qualified_invites"] or 0),
        "pending_invites": int(totals["pending_invites"] or 0),
        "rewards_earned": int(rewards["total_rewards"] or 0),
        "top_inviters": [dict(row) for row in top_inviters]
    }


@app.get(
    "/api/admin/statistics"
)
def admin_statistics(
    admin=Depends(
        require_admin
    )
):

    return get_statistics()
# ============================================================
# PADDLE — INICIAR CHECKOUT INTERNACIONAL
# ============================================================

@app.post("/api/paddle/checkout")
def create_paddle_checkout(
    data: PaddleCheckoutRequest,
    user=Depends(get_current_user)
):

    if PADDLE_ENV not in {"sandbox", "live", "production"}:
        raise HTTPException(
            status_code=500,
            detail="Ambiente Paddle inválido."
        )

    if not PADDLE_CLIENT_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="Paddle Client Token não configurado."
        )

    plan = get_plan_by_id(data.plan_id)

    if not plan or not plan.get("is_active"):
        raise HTTPException(
            status_code=404,
            detail="Plano indisponível."
        )

    plan_code = plan.get("code")

    if plan_code not in {"starter", "basic", "premium"}:
        raise HTTPException(
            status_code=400,
            detail="Este plano não aceita checkout internacional."
        )

    price_id = PADDLE_PRICE_IDS.get(plan_code)

    if not price_id or not price_id.startswith("pri_"):
        raise HTTPException(
            status_code=503,
            detail="Preço Paddle não configurado para este plano."
        )

    amount_usd = float(plan.get("price_usd") or 0)
    if amount_usd <= 0:
        raise HTTPException(
            status_code=503,
            detail="O preço internacional deste plano ainda não está configurado na base de dados."
        )

    now = datetime.utcnow().isoformat()

    # Criar registo local em USD.
    # O navegador nunca escolhe o preço.

    try:

        with get_connection() as connection:

            cursor = connection.cursor()

            # Serializar checkouts concorrentes do mesmo plano.
            cursor.execute(
                "SELECT id FROM plans WHERE id = ? AND is_active = 1 FOR UPDATE",
                (plan["id"],)
            )

            pending_payment = cursor.execute("""
                SELECT id
                FROM payments
                WHERE user_id = ?
                  AND plan_id = ?
                  AND status = 'pending'
                ORDER BY id ASC
                LIMIT 1
            """, (user["id"], plan["id"])).fetchone()
            if pending_payment:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Já existe um pagamento pendente para este plano. "
                        "Conclua ou aguarde a análise do pedido existente antes de criar outro."
                    )
                )

            cursor.execute("""
                INSERT INTO payments (
                    user_id,
                    plan_id,
                    amount,
                    currency,
                    payment_method,
                    payment_provider,
                    transaction_reference,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, 'USD', 'card',
                        'paddle', ?, 'pending', ?, ?)
            """, (
                user["id"],
                plan["id"],
                amount_usd,
                "paddle_pending_" + uuid.uuid4().hex,
                now,
                now
            ))

            payment_id = cursor.lastrowid

            connection.commit()

    except HTTPException:
        raise

    except Exception:

        logger.exception(
            "Erro ao criar pagamento Paddle."
        )

        raise HTTPException(
            status_code=500,
            detail="Não foi possível iniciar o pagamento."        )

    return {
        "success": True,
        "provider": "paddle",
        "environment": PADDLE_ENV,
        "payment_id": payment_id,
        "plan_code": plan_code,
        "amount": amount_usd,
        "currency": "USD",
        "billing_interval": "month",
        "client_token": PADDLE_CLIENT_TOKEN,
        "price_id": price_id,
        "customer": {
            "email": user["email"]
        },
        "custom_data": {
            "local_payment_id": str(payment_id),
            "user_id": str(user["id"]),
            "plan_code": plan_code
        }
    }


# ============================================================
# PADDLE — WEBHOOKS ASSINADOS
# ============================================================

def _process_paddle_event(event: dict):
    event_id = event["event_id"]
    event_type = event["event_type"]
    event_data = event["data"]
    occurred_at = event.get("occurred_at")
    received_at = datetime.utcnow().isoformat()

    try:
        if event_type == "transaction.completed":
            custom_data = event_data.get("custom_data") or {}
            transaction_id = event_data.get("id")
            subscription_id = event_data.get("subscription_id")
            customer_id = event_data.get("customer_id")
            currency = event_data.get("currency_code")
            totals = (event_data.get("details") or {}).get("totals") or {}
            subtotal_minor = totals.get("subtotal")
            if (
                not isinstance(transaction_id, str)
                or not transaction_id.startswith("txn_")
                or not isinstance(subscription_id, str)
                or not subscription_id.startswith("sub_")
                or currency != "USD"
                or subtotal_minor is None
                or not str(subtotal_minor).isdigit()
            ):
                raise ValueError("Dados da transacção Paddle inválidos.")

            # Renovações são validadas contra a cotação do Standard Bank guardada para
            # aquele período, nunca contra o preço da primeira mensalidade.
            if event_data.get("origin") == "subscription_recurring":
                billing_period = event_data.get("billing_period") or {}
                period_starts_at = paddle_datetime(billing_period.get("starts_at"))
                period_ends_at = paddle_datetime(billing_period.get("ends_at"))
                if not period_starts_at or not period_ends_at:
                    raise ValueError("A renovação não contém o período de facturação completo.")

                with get_connection() as connection:
                    original = connection.execute("""
                        SELECT p.id, p.amount, p.plan_id, p.user_id
                        FROM payments p
                        INNER JOIN subscriptions s ON s.id = p.subscription_id
                        WHERE s.provider_subscription_id = ?
                          AND p.payment_provider = 'paddle'
                          AND p.status = 'confirmed'
                        ORDER BY p.id ASC
                        LIMIT 1
                        FOR UPDATE OF p
                    """, (subscription_id,)).fetchone()
                    quotes = connection.execute("""
                        SELECT id, amount_usd, billing_period_start, billing_period_end
                        FROM paddle_renewal_quotes
                        WHERE provider_subscription_id = ?
                          AND status IN ('prepared', 'applied')
                        ORDER BY created_at DESC
                        LIMIT 8
                    """, (subscription_id,)).fetchall()

                if not original:
                    raise ValueError("Pagamento inicial da subscrição Paddle não encontrado.")
                quote = next((
                    row for row in quotes
                    if paddle_datetime(row["billing_period_start"]) == period_starts_at
                    and paddle_datetime(row["billing_period_end"]) == period_ends_at
                ), None)
                if not quote:
                    raise ValueError("Não existe cotação do Standard Bank preparada para este período exacto de renovação.")
                expected_minor = int(Decimal(str(quote["amount_usd"])) * 100)
                if int(subtotal_minor) != expected_minor:
                    raise ValueError("O valor cobrado pelo Paddle não corresponde à cotação do Standard Bank guardada.")

                record_paddle_renewal(
                    int(original["id"]),
                    transaction_id,
                    subscription_id,
                    customer_id,
                    Decimal(str(quote["amount_usd"])),
                    period_starts_at,
                    period_ends_at,
                )
                with get_connection() as connection:
                    connection.execute("""
                        UPDATE paddle_renewal_quotes
                        SET status='paid', updated_at=NOW()
                        WHERE id=? AND provider_subscription_id=?
                    """, (quote["id"], subscription_id))

            else:
                local_payment_id = custom_data.get("local_payment_id")
                if not str(local_payment_id or "").isdigit():
                    raise ValueError("Identificador do pagamento inicial inválido.")
                payment_id = int(local_payment_id)
                payment = get_payment_by_id(payment_id)
                if not payment or payment.get("payment_provider") != "paddle":
                    raise ValueError("Pagamento local Paddle não encontrado.")
                plan = get_plan_by_id(payment["plan_id"])
                if not plan or not plan.get("is_active"):
                    raise ValueError("Plano associado ao pagamento indisponível.")
                expected_price_id = PADDLE_PRICE_IDS.get(plan.get("code"))
                item_price_ids = {
                    item.get("price", {}).get("id")
                    for item in (event_data.get("items") or [])
                    if isinstance(item, dict) and isinstance(item.get("price"), dict)
                }
                if not expected_price_id or expected_price_id not in item_price_ids:
                    raise ValueError("O preço do evento Paddle não corresponde ao plano local.")
                if (
                    str(custom_data.get("user_id", "")) != str(payment.get("user_id"))
                    or str(custom_data.get("plan_code", "")) != str(plan.get("code"))
                    or payment.get("currency") != "USD"
                ):
                    raise ValueError("Os dados do cliente, plano ou moeda não correspondem.")
                expected_minor = int(Decimal(str(payment.get("amount"))) * 100)
                if int(subtotal_minor) != expected_minor:
                    raise ValueError("O valor confirmado pelo Paddle não corresponde ao pagamento local.")
                if payment.get("status") == "confirmed":
                    if payment.get("provider_transaction_id") != transaction_id:
                        raise ValueError("O pagamento já foi confirmado por outra transacção.")
                elif payment.get("status") == "pending":
                    confirmation = confirm_payment_and_activate_subscription(
                        payment_id,
                        payment_provider="paddle",
                        provider_transaction_id=transaction_id,
                        provider_subscription_id=subscription_id,
                        provider_customer_id=customer_id,
                    )
                    if confirmation is None:
                        refreshed = get_payment_by_id(payment_id)
                        if not refreshed or refreshed.get("provider_transaction_id") != transaction_id:
                            raise RuntimeError("Não foi possível confirmar o pagamento Paddle.")
                else:
                    raise ValueError("O estado actual do pagamento não permite confirmação.")

        elif event_type in {
            "subscription.created",
            "subscription.updated",
            "subscription.canceled",
        }:
            subscription_id = event_data.get("id")
            paddle_status = event_data.get("status")
            if isinstance(subscription_id, str) and subscription_id.startswith("sub_"):
                status_map = {
                    "active": "active",
                    "trialing": "active",
                    "past_due": "active",
                    "paused": "paused",
                    "canceled": "canceled",
                    "deleted": "canceled",
                }
                local_status = status_map.get(paddle_status)
                if local_status:
                    current_period = event_data.get("current_billing_period") or {}
                    scheduled_change = event_data.get("scheduled_change") or {}
                    cancel_at_period_end = 1 if scheduled_change.get("action") == "cancel" else 0
                    with get_connection() as connection:
                        connection.execute("""
                            UPDATE subscriptions
                            SET status = ?,
                                expires_at = COALESCE(?, expires_at),
                                next_billing_at = ?,
                                cancel_at_period_end = ?,
                                auto_renew = ?,
                                updated_at = ?
                            WHERE billing_provider = 'paddle'
                              AND provider_subscription_id = ?
                              AND (updated_at IS NULL OR updated_at <= ?)
                        """, (
                            local_status, current_period.get("ends_at"),
                            current_period.get("ends_at"), cancel_at_period_end,
                            0 if cancel_at_period_end or local_status == "canceled" else 1,
                            occurred_at or received_at, subscription_id,
                            occurred_at or received_at,
                        ))

        with get_connection() as connection:
            connection.execute("""
                UPDATE paddle_webhook_events
                SET processing_status = 'processed',
                    processed_at = ?,
                    error_message = NULL
                WHERE event_id = ?
            """, (datetime.utcnow().isoformat(), event_id))

    except Exception as exc:
        logger.exception("Falha ao processar webhook Paddle %s (%s).", event_id, event_type)
        with get_connection() as connection:
            connection.execute("""
                UPDATE paddle_webhook_events
                SET processing_status = 'failed',
                    error_message = ?,
                    processed_at = ?
                WHERE event_id = ?
            """, (str(exc)[:1000], datetime.utcnow().isoformat(), event_id))


@app.post("/api/webhooks/paddle")
async def paddle_webhook(request: Request, background_tasks: BackgroundTasks):
    if not PADDLE_WEBHOOK_SECRET:
        logger.error("PADDLE_WEBHOOK_SECRET não configurado.")
        raise HTTPException(status_code=503, detail="Webhook Paddle não configurado.")

    raw_body = await request.body()
    signature = request.headers.get("Paddle-Signature", "")
    if not verify_paddle_signature(raw_body, signature, PADDLE_WEBHOOK_SECRET):
        raise HTTPException(status_code=401, detail="Assinatura Paddle inválida.")

    try:
        event = parse_paddle_event(raw_body)
    except PaddleWebhookError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    event_id = event["event_id"]
    received_at = datetime.utcnow()
    with get_connection() as connection:
        cursor = connection.cursor()
        cursor.execute("""
            INSERT INTO paddle_webhook_events (
                event_id, event_type, occurred_at, processing_status,
                payload_json, received_at
            )
            VALUES (?, ?, ?, 'processing', ?, ?)
            ON CONFLICT (event_id) DO NOTHING
        """, (
            event_id,
            event["event_type"],
            event.get("occurred_at"),
            raw_body.decode("utf-8"),
            received_at.isoformat(),
        ))

        should_queue = cursor.rowcount == 1
        if not should_queue:
            existing = cursor.execute("""
                SELECT processing_status, received_at
                FROM paddle_webhook_events
                WHERE event_id = ?
                FOR UPDATE
            """, (event_id,)).fetchone()
            status = existing["processing_status"] if existing else None
            if status == "processed":
                return {"success": True, "duplicate": True}
            if status == "processing":
                try:
                    previous = datetime.fromisoformat(existing["received_at"])
                    should_queue = (received_at - previous).total_seconds() > 120
                except (TypeError, ValueError):
                    should_queue = False
                if not should_queue:
                    return {"success": True, "duplicate": True, "processing": True}
            elif status != "processed":
                # Reprocess events previously marked failed.
                should_queue = True
            if should_queue:
                cursor.execute("""
                    UPDATE paddle_webhook_events
                    SET processing_status = 'processing',
                        received_at = ?,
                        error_message = NULL,
                        processed_at = NULL
                    WHERE event_id = ?
                """, (received_at.isoformat(), event_id))

    # O evento fica persistido antes da resposta. O processamento decorre
    # em background para respeitar o limite de resposta de 5 segundos do Paddle.
    background_tasks.add_task(_process_paddle_event, event)
    return JSONResponse(
        status_code=200,
        content={"success": True, "accepted": True, "event_id": event_id}
    )


# ============================================================
# ESTATÍSTICAS DO PERFIL
# ============================================================
@app.get("/auth/me/stats")
def get_my_profile_stats(
    user=Depends(get_current_user)
):
    stats = get_user_profile_stats(user["id"])
    return {
        "success": True,
        **stats
    }
# ============================================================
# ADMIN — UTILIZADORES
#
# FUTURO
# ============================================================

@app.get(
    "/api/admin/users"
)
def admin_users(
    admin=Depends(
        require_admin
    )
):

    return get_all_users()


@app.get("/api/admin/subscriptions")
def admin_subscriptions(admin=Depends(require_admin)):
    """Lista as subscrições para gestão administrativa."""
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT
                s.id, s.user_id, u.name AS user_name, u.email AS user_email,
                s.plan_id, p.name AS plan_name, p.code AS plan_code,
                s.status, s.starts_at, s.expires_at, s.auto_renew,
                s.billing_provider, s.provider_subscription_id,
                s.provider_customer_id, s.next_billing_at,
                s.cancel_at_period_end, s.created_at, s.updated_at
            FROM subscriptions AS s
            INNER JOIN users AS u ON u.id = s.user_id
            INNER JOIN plans AS p ON p.id = s.plan_id
            ORDER BY s.created_at DESC, s.id DESC
        """).fetchall()
    return {"success": True, "subscriptions": [dict(row) for row in rows]}


@app.get("/api/admin/subscriptions/{subscription_id}/history")
def admin_subscription_history(subscription_id: int, admin=Depends(require_admin)):
    with get_connection() as connection:
        exists = connection.execute(
            "SELECT id FROM subscriptions WHERE id = ?", (subscription_id,)
        ).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Subscrição não encontrada.")
        rows = connection.execute("""
            SELECT a.id, a.action, a.reason, a.created_at,
                   u.name AS admin_name, u.email AS admin_email
            FROM subscription_admin_actions AS a
            LEFT JOIN users AS u ON u.id = a.admin_id
            WHERE a.subscription_id = ?
            ORDER BY a.created_at DESC, a.id DESC
        """, (subscription_id,)).fetchall()
    return {"success": True, "history": [dict(row) for row in rows]}


@app.post("/api/admin/subscriptions/{subscription_id}/cancel")
def admin_cancel_subscription(
    subscription_id: int,
    data: dict,
    admin=Depends(require_admin)
):
    mode = str(data.get("mode") or "").strip().lower()
    reason = str(data.get("reason") or "").strip()
    if mode not in {"immediate", "period_end"}:
        raise HTTPException(status_code=400, detail="Tipo de cancelamento inválido.")
    if len(reason) < 8 or len(reason) > 500:
        raise HTTPException(status_code=400, detail="Indica um motivo entre 8 e 500 caracteres.")

    now = datetime.utcnow().isoformat()
    with get_connection() as connection:
        subscription = connection.execute("""
            SELECT * FROM subscriptions WHERE id = ? FOR UPDATE
        """, (subscription_id,)).fetchone()
        if not subscription:
            raise HTTPException(status_code=404, detail="Subscrição não encontrada.")
        if str(subscription["status"] or "").lower() != "active":
            raise HTTPException(status_code=409, detail="Só é possível cancelar uma subscrição activa.")
        if mode == "period_end" and subscription.get("cancel_at_period_end"):
            raise HTTPException(status_code=409, detail="O cancelamento no fim do período já está agendado.")

        provider_response = None
        provider_subscription_id = subscription.get("provider_subscription_id")
        if provider_subscription_id:
            if not PADDLE_API_KEY:
                raise HTTPException(status_code=503, detail="PADDLE_API_KEY não está configurada; não foi alterada a subscrição.")
            try:
                response = requests.post(
                    f"{PADDLE_API_BASE}/subscriptions/{provider_subscription_id}/cancel",
                    headers={
                        "Authorization": f"Bearer {PADDLE_API_KEY}",
                        "Content-Type": "application/json"
                    },
                    json={"effective_from": "immediately" if mode == "immediate" else "next_billing_period"},
                    timeout=20
                )
                if not response.ok:
                    logger.error("Paddle recusou cancelamento da subscrição %s: HTTP %s - %s",
                                 subscription_id, response.status_code, response.text[:1000])
                    raise HTTPException(
                        status_code=502,
                        detail="O Paddle não confirmou o cancelamento. A subscrição local foi mantida sem alterações."
                    )
                try:
                    provider_response = response.json()
                except ValueError:
                    provider_response = {"http_status": response.status_code}
            except HTTPException:
                raise
            except requests.RequestException:
                logger.exception("Falha de comunicação com Paddle ao cancelar subscrição %s.", subscription_id)
                raise HTTPException(
                    status_code=502,
                    detail="Não foi possível confirmar o cancelamento no Paddle. A subscrição local foi mantida."
                )

        if mode == "immediate":
            connection.execute("""
                UPDATE subscriptions
                SET status = 'cancelled', auto_renew = 0,
                    cancel_at_period_end = 0, updated_at = ?
                WHERE id = ?
            """, (now, subscription_id))
            action_name = "cancel_immediately"
        else:
            connection.execute("""
                UPDATE subscriptions
                SET auto_renew = 0, cancel_at_period_end = 1, updated_at = ?
                WHERE id = ?
            """, (now, subscription_id))
            action_name = "cancel_at_period_end"

        connection.execute("""
            INSERT INTO subscription_admin_actions
                (subscription_id, user_id, admin_id, action, reason, provider_response_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            subscription_id, subscription["user_id"], admin["id"],
            action_name, reason,
            json.dumps(provider_response, ensure_ascii=False) if provider_response is not None else None,
            now
        ))

    return {
        "success": True,
        "subscription_id": subscription_id,
        "status": "cancelled" if mode == "immediate" else "active",
        "cancel_at_period_end": mode == "period_end",
        "message": "Subscrição cancelada imediatamente." if mode == "immediate"
                   else "Cancelamento agendado para o fim do período."
    }


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(user_id: int, admin=Depends(require_admin)):
    """Elimina permanentemente uma conta normal, com verificações de segurança."""
    if user_id == int(admin["id"]):
        raise HTTPException(status_code=400, detail="Não podes eliminar a tua própria conta.")

    try:
        with get_connection() as connection:
            target = connection.execute(
                "SELECT id, is_admin FROM users WHERE id = ? FOR UPDATE",
                (user_id,)
            ).fetchone()
            if not target:
                raise HTTPException(status_code=404, detail="Utilizador não encontrado.")

            if int(target.get("is_admin") or 0) == 1:
                raise HTTPException(status_code=403, detail="Não é permitido eliminar outra conta de administrador.")

            external_active = connection.execute(
                """SELECT id FROM subscriptions
                   WHERE user_id = ?
                     AND LOWER(COALESCE(status, '')) = 'active'
                     AND COALESCE(provider_subscription_id, '') <> ''
                   LIMIT 1""",
                (user_id,)
            ).fetchone()
            if external_active:
                raise HTTPException(
                    status_code=409,
                    detail="Este utilizador tem uma subscrição activa num fornecedor externo. Cancele-a primeiro."
                )

            connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Não foi possível eliminar o utilizador %s.", user_id)
        raise HTTPException(
            status_code=409,
            detail="A conta não pode ser eliminada porque existem registos associados que exigem tratamento. Nenhum dado foi removido."
        )

    return {"success": True, "deleted_user_id": user_id, "message": "Conta eliminada permanentemente."}


@app.patch("/api/admin/users/{user_id}/admin")
def admin_promote_user(user_id: int, admin=Depends(require_admin)):
    """Promove uma conta existente a administrador sem alterar os seus dados."""
    if user_id == int(admin["id"]):
        raise HTTPException(status_code=400, detail="A tua conta já é a administradora da sessão.")
    with get_connection() as connection:
        target = connection.execute(
            "SELECT id, is_admin FROM users WHERE id = ? FOR UPDATE",
            (user_id,)
        ).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Utilizador não encontrado.")
        if int(target.get("is_admin") or 0) == 1:
            raise HTTPException(status_code=409, detail="Esta conta já é administradora.")
        connection.execute(
            "UPDATE users SET is_admin = 1, is_active = 1 WHERE id = ?",
            (user_id,)
        )
    logger.warning("Conta de utilizador %s promovida a administrador por %s.",
                   user_id, admin.get("id"))
    return {
        "success": True,
        "user_id": user_id,
        "is_admin": True,
        "is_active": True,
        "message": "Utilizador promovido a administrador."
    }


@app.patch(
    "/api/admin/users/{user_id}/active"
)
def admin_update_user_active(
    user_id: int,

    data: AdminActiveRequest,

    admin=Depends(
        require_admin
    )
):

    if user_id == admin["id"]:

        raise HTTPException(
            status_code=400,
            detail=(
                "O administrador não pode "
                "desativar a própria conta."
            )
        )

    updated = update_user_active(
        user_id,
        data.is_active
    )

    if not updated:

        raise HTTPException(
            status_code=404,
            detail="Utilizador não encontrado."
        )

    return {

        "success": True,

        "user_id":
            user_id,

        "is_active":
            data.is_active
    }


# ============================================================
# ADMIN — TODAS AS MÚSICAS
#
# FUTURO
# ============================================================

@app.get(
    "/api/admin/music"
)
def admin_music(
    admin=Depends(
        require_admin
    )
):

    songs = get_songs()

    return [
        serialize_song(
            song,
            user=admin
        )
        for song in songs
    ]


# ============================================================
# ADMIN — MÚSICA ESPECÍFICA
# ============================================================

@app.get(
    "/api/admin/music/{song_id}"
)
def admin_get_music(
    song_id: int,

    admin=Depends(
        require_admin
    )
):

    song = get_song(
        song_id
    )

    if not song:

        raise HTTPException(
            status_code=404,
            detail="Música não encontrada."
        )

    return serialize_song(
        song,
        user=admin
    )


# ============================================================
# ADMIN — DESCARREGAR QUALQUER MÚSICA
# ============================================================

@app.get("/api/music/{song_id}/download")
def download_user_music(
    song_id: int,
    user=Depends(get_current_user)
):
    """Descarrega a música com título e metadados StudioMusic.AI."""
    song = get_song(song_id)
    if not song:
        raise HTTPException(status_code=404, detail="Música não encontrada.")
    if song.get("status") != "completed":
        raise HTTPException(status_code=409, detail="A música ainda não está concluída.")
    if not can_access_song(song, user):
        raise HTTPException(status_code=403, detail="Não tem permissão para descarregar esta música.")

    title = str(song.get("title") or "Música StudioMusic.AI").strip()
    description = str(song.get("description") or song.get("prompt") or "Música criada com StudioMusic.AI.").strip()
    import re
    safe_title = re.sub(r'[<>:"/\\|?*]+', "", title)
    safe_title = re.sub(r"\s+", " ", safe_title).strip()[:120] or "Música StudioMusic.AI"

    audio_file = song.get("audio_file")
    if audio_file:
        filename = Path(str(audio_file)).name
        file_path = MUSIC_DIR / filename
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="Ficheiro de áudio não encontrado no servidor.")
        suffix = file_path.suffix.lower() or ".mp3"
        if suffix == ".mp3":
            try:
                from mutagen.mp3 import MP3
                from mutagen.id3 import ID3, TIT2, TPE1, TALB, TPUB, COMM, TXXX
                audio = MP3(str(file_path), ID3=ID3)
                if audio.tags is None:
                    audio.add_tags()
                for frame in ("TIT2", "TPE1", "TALB", "TPUB", "COMM", "TXXX"):
                    audio.tags.delall(frame)
                audio.tags.add(TIT2(encoding=3, text=title))
                audio.tags.add(TPE1(encoding=3, text="StudioMusic.AI"))
                audio.tags.add(TALB(encoding=3, text="StudioMusic.AI"))
                audio.tags.add(TPUB(encoding=3, text="StudioMusic.AI"))
                audio.tags.add(COMM(encoding=3, lang="por", desc="Descrição", text=description))
                audio.tags.add(TXXX(encoding=3, desc="Plataforma", text="StudioMusic.AI"))
                audio.save(v2_version=4)
            except Exception:
                logger.warning("Não foi possível aplicar metadados ID3 à música %s.", song_id, exc_info=True)
        return FileResponse(
            path=file_path,
            media_type="audio/mpeg" if suffix == ".mp3" else "application/octet-stream",
            filename=f"{safe_title}{suffix}",
            content_disposition_type="attachment"
        )

    external_url = str(song.get("audio_url") or "").strip()
    if urlparse(external_url).scheme != "https" or not urlparse(external_url).hostname:
        raise HTTPException(status_code=404, detail="O ficheiro de áudio externo não está disponível.")

    upstream = None
    try:
        download_url = external_url
        for redirect_count in range(6):
            current = urlparse(download_url)
            if current.scheme != "https" or not current.hostname:
                raise HTTPException(status_code=400, detail="Destino externo de áudio não permitido.")
            resolved = socket.getaddrinfo(current.hostname, current.port or 443, type=socket.SOCK_STREAM)
            if not resolved:
                raise HTTPException(status_code=502, detail="Não foi possível resolver o servidor de áudio.")
            for address in resolved:
                if not ipaddress.ip_address(address[4][0]).is_global:
                    raise HTTPException(status_code=400, detail="Endereço externo de áudio não permitido.")
            upstream = requests.get(download_url, stream=True, timeout=(10, 120), allow_redirects=False)
            if upstream.status_code in {301, 302, 303, 307, 308}:
                location = upstream.headers.get("Location")
                upstream.close()
                if not location or redirect_count >= 5:
                    raise HTTPException(status_code=502, detail="Redireccionamento de áudio inválido ou excessivo.")
                download_url = urljoin(download_url, location)
                continue
            upstream.raise_for_status()
            break
        else:
            raise HTTPException(status_code=502, detail="Não foi possível localizar o ficheiro de áudio.")

        chunks = []
        total_size = 0
        for chunk in upstream.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            total_size += len(chunk)
            if total_size > 100 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="O ficheiro de áudio excede o limite de download.")
            chunks.append(chunk)
        content = b"".join(chunks)
        content_type = upstream.headers.get("Content-Type", "audio/mpeg").split(";")[0]
    except HTTPException:
        raise
    except (requests.RequestException, OSError, ValueError):
        logger.exception("Falha ao obter áudio externo para download (song_id=%s).", song_id)
        raise HTTPException(status_code=502, detail="Não foi possível obter o áudio do fornecedor.")
    finally:
        if upstream is not None:
            upstream.close()

    if "mpeg" in content_type or urlparse(external_url).path.lower().endswith(".mp3"):
        try:
            from mutagen.mp3 import MP3
            from mutagen.id3 import ID3, TIT2, TPE1, TALB, TPUB, COMM, TXXX
            audio_buffer = io.BytesIO(content)
            audio = MP3(audio_buffer, ID3=ID3)
            if audio.tags is None:
                audio.add_tags()
            for frame in ("TIT2", "TPE1", "TALB", "TPUB", "COMM", "TXXX"):
                audio.tags.delall(frame)
            audio.tags.add(TIT2(encoding=3, text=title))
            audio.tags.add(TPE1(encoding=3, text="StudioMusic.AI"))
            audio.tags.add(TALB(encoding=3, text="StudioMusic.AI"))
            audio.tags.add(TPUB(encoding=3, text="StudioMusic.AI"))
            audio.tags.add(COMM(encoding=3, lang="por", desc="Descrição", text=description))
            audio.tags.add(TXXX(encoding=3, desc="Plataforma", text="StudioMusic.AI"))
            audio.save(filething=audio_buffer, v2_version=4)
            content = audio_buffer.getvalue()
            content_type = "audio/mpeg"
        except Exception:
            logger.warning("Não foi possível aplicar metadados ID3 ao áudio externo %s.", song_id, exc_info=True)

    from urllib.parse import quote
    download_name = f"{safe_title}.mp3"
    disposition = f'attachment; filename="studiomusic-{song_id}.mp3"; filename*=UTF-8\'\'{quote(download_name)}'
    return StreamingResponse(
        io.BytesIO(content),
        media_type=content_type,
        headers={"Content-Disposition": disposition}
    )


@app.get("/api/admin/music/{song_id}/download")
def admin_download_music(
    song_id: int,
    admin=Depends(require_admin)
):
    # Reutiliza o mesmo processamento de nome e metadados do download do utilizador.
    return download_user_music(song_id, admin)


# ============================================================
# ADMIN — APAGAR MÚSICA
# ============================================================

@app.delete(
    "/api/admin/music/{song_id}"
)
def admin_delete_music(
    song_id: int,

    admin=Depends(
        require_admin
    )
):

    song = get_song(
        song_id
    )

    if not song:

        raise HTTPException(
            status_code=404,
            detail="Música não encontrada."
        )

    audio_file = song.get(
        "audio_file"
    )

    deleted = delete_song(
        song_id
    )

    if audio_file:

        path = (
            MUSIC_DIR /
            Path(
                str(audio_file)
            ).name
        )

        try:

            if path.exists():

                path.unlink()

        except Exception:

            pass

    return {

        "success":
            deleted,

        "message":
            "Música eliminada pelo administrador."
    }


# ============================================================
# ADMIN — PUBLICAR / DESPUBLICAR
# ============================================================

@app.patch(
    "/api/admin/music/{song_id}/public"
)
def admin_set_public(
    song_id: int,

    data: PublishRequest,

    admin=Depends(
        require_admin
    )
):

    song = get_song(
        song_id
    )

    if not song:

        raise HTTPException(
            status_code=404,
            detail="Música não encontrada."
        )

    set_song_public(
        song_id,
        data.is_public
    )

    updated = get_song(
        song_id
    )

    return {

        "success": True,

        "is_public":
            data.is_public,

        "song":
            serialize_song(
                updated,
                user=admin
            )
    }


# ============================================================
# MUSIC HUB — CATÁLOGO PÚBLICO E ESTATÍSTICAS DE VISITA
# ============================================================

@app.get("/api/music-hub/catalog")
def music_hub_catalog(limit: int = Query(default=300, ge=1, le=500)):
    """Catálogo público: músicas públicas e concluídas do StudioMusic.AI."""
    songs = get_public_songs(limit=limit) or []
    items = []
    for song in songs:
        item = serialize_song(song, user=None, include_private_access=False)
        if song.get("audio_file"):
            item["audio_url"] = f"/api/music-hub/audio/{int(song['id'])}"
        item["source"] = "studiomusic"
        item["download_url"] = f"/api/music-hub/download/{int(song['id'])}" if song.get("audio_file") else None
        item["download_allowed"] = bool(song.get("audio_file"))
        items.append(item)

    # Músicas externas publicadas por artistas independentes.
    with get_connection() as connection:
        external = connection.execute("""
            SELECT t.id, t.user_id, t.title, t.genre, t.album_title, a.cover_url AS album_cover_url,
                   t.download_policy, t.download_price, t.created_at,
                   COALESCE(p.artist_name, u.name, u.email, 'Artista independente') AS artist_name,
                   p.avatar_url, p.cover_url
            FROM artist_tracks t
            LEFT JOIN artist_profiles p ON p.user_id = t.user_id
            LEFT JOIN users u ON u.id = t.user_id
            LEFT JOIN artist_albums a ON a.user_id = t.user_id AND a.album_title = t.album_title
            WHERE t.status = 'approved'
            ORDER BY t.created_at DESC, t.id DESC
            LIMIT ?
        """, (limit,)).fetchall()
    for track in external:
        track_id = int(track["id"])
        items.append({
            "id": -track_id,
            "artist_id": int(track["user_id"]),
            "title": track["title"],
            "style": track["genre"],
            "genre": track["genre"],
            "album_title": track["album_title"] or "Lançamentos",
            "owner_name": track["artist_name"],
            "artist_name": track["artist_name"],
            "avatar_url": track["avatar_url"],
            "artist_cover_url": track["cover_url"],
            "album_cover_url": track["album_cover_url"],
            "cover_url": track["album_cover_url"] or "",
            "audio_url": f"/api/music-hub/artist-audio/{track_id}",
            "download_url": f"/api/music-hub/artist-download/{track_id}" if track["download_policy"] == "free" else None,
            "download_allowed": track["download_policy"] == "free" if track["download_policy"] == "free" else "paid",
            "download_price": float(track["download_price"]) if track["download_price"] is not None else None,
            "source": "artist",
        })
    return {"success": True, "tracks": items}


@app.get("/api/music-hub/download/{song_id}")
def music_hub_download_audio(song_id: int):
    """Download gratuito apenas de músicas concluídas e publicadas no catálogo."""
    song = get_public_song(song_id)
    if not song or not song.get("audio_file"):
        raise HTTPException(status_code=404, detail="Música pública não encontrada.")
    filename = Path(str(song["audio_file"])).name
    file_path = (MUSIC_DIR / filename).resolve()
    if file_path.parent != MUSIC_DIR.resolve() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Ficheiro de áudio não encontrado.")
    import mimetypes
    media_type = mimetypes.guess_type(filename)[0] or "audio/mpeg"
    safe_title = re.sub(r"[^A-Za-z0-9._-]+", "-", str(song.get("title") or "studiomusic").strip()).strip("-") or "studiomusic"
    extension = Path(filename).suffix or ".mp3"
    return FileResponse(path=str(file_path), media_type=media_type,
        filename=f"{safe_title}-StudioMusic.AI{extension}",
        headers={"Cache-Control": "public, max-age=300"})


@app.get("/api/music-hub/audio/{song_id}")
def music_hub_inline_audio(song_id: int):
    """Entrega áudio público para reprodução em linha, sem Content-Disposition attachment."""
    song = get_public_song(song_id)
    if not song or not song.get("audio_file"):
        raise HTTPException(status_code=404, detail="Áudio público não encontrado.")
    filename = Path(str(song["audio_file"])).name
    file_path = (MUSIC_DIR / filename).resolve()
    if file_path.parent != MUSIC_DIR.resolve() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Ficheiro de áudio não encontrado.")
    import mimetypes
    media_type = mimetypes.guess_type(filename)[0] or "audio/mpeg"
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "public, max-age=300"
        }
    )


@app.post("/api/analytics/event")
def register_site_analytics_event(
    data: MusicHubAnalyticsEvent,
    request: Request,
    authorization: Optional[str] = Header(default=None, alias="Authorization")
):
    """Regista métricas agregadas; nunca persiste IP nem User-Agent."""
    user_agent = (request.headers.get("user-agent") or "").lower()
    if any(marker in user_agent for marker in ("bot", "crawler", "spider", "preview", "headless")):
        return {"success": True, "ignored": True, "reason": "automated_traffic"}

    user_id = None
    token_value = extract_bearer_token(authorization)
    if token_value:
        try:
            payload = decode_token(token_value)
            candidate_id = int(payload.get("user_id") or payload.get("sub"))
            account = get_user_by_id(candidate_id)
            if account and account.get("is_active", 1):
                if bool(account.get("is_admin", 0)):
                    return {"success": True, "ignored": True, "reason": "admin_activity"}
                user_id = candidate_id
        except (HTTPException, TypeError, ValueError):
            user_id = None

    page = data.page.strip()
    if not page.startswith("/") or len(page) > 180:
        page = "/"

    # Cidade/região só existem se os headers correspondentes estiverem activos no Cloudflare.
    country = (request.headers.get("cf-ipcountry") or "").strip().upper()[:2] or None
    region = unquote(request.headers.get("cf-region") or "").strip()[:100] or None
    city = unquote(request.headers.get("cf-ipcity") or "").strip()[:100] or None
    if country in {"XX", "T1"}:
        country = None

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO site_analytics_events
                (visitor_id, event_type, source, page, song_id, created_at,
                 user_id, country_code, region_name, city_name)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.visitor_id, data.event_type, data.source, page, data.song_id,
                datetime.utcnow().isoformat(), user_id, country, region, city
            )
        )
    return {"success": True}


@app.get("/api/admin/music-hub/analytics")
def admin_music_hub_analytics(admin=Depends(require_admin)):
    since = (datetime.utcnow() - timedelta(days=30)).isoformat()
    with get_connection() as connection:
        totals = connection.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE event_type = 'page_view') AS page_views,
                COUNT(DISTINCT visitor_id) FILTER (WHERE event_type = 'page_view') AS unique_visitors,
                COUNT(DISTINCT user_id) FILTER (WHERE user_id IS NOT NULL) AS registered_accounts,
                COUNT(*) FILTER (WHERE event_type = 'play_start') AS plays,
                COUNT(DISTINCT visitor_id) FILTER (
                    WHERE event_type = 'page_view'
                      AND visitor_id IN (
                          SELECT visitor_id FROM site_analytics_events
                          GROUP BY visitor_id HAVING MIN(created_at) >= ?
                      )
                ) AS new_visitors
            FROM site_analytics_events
            WHERE created_at >= ?
            """,
            (since, since)
        ).fetchone()
        sources = connection.execute(
            """
            SELECT source,
                   COUNT(*) FILTER (WHERE event_type = 'page_view') AS page_views,
                   COUNT(DISTINCT visitor_id) FILTER (WHERE event_type = 'page_view') AS visitors,
                   COUNT(*) FILTER (WHERE event_type = 'play_start') AS plays
            FROM site_analytics_events
            WHERE created_at >= ?
            GROUP BY source ORDER BY source
            """,
            (since,)
        ).fetchall()
        geography = connection.execute(
            """
            SELECT country_code, region_name, city_name,
                   COUNT(DISTINCT visitor_id) FILTER (WHERE event_type = 'page_view') AS visitors,
                   COUNT(*) FILTER (WHERE event_type = 'page_view') AS page_views
            FROM site_analytics_events
            WHERE created_at >= ? AND event_type = 'page_view'
              AND (country_code IS NOT NULL OR region_name IS NOT NULL OR city_name IS NOT NULL)
            GROUP BY country_code, region_name, city_name
            ORDER BY visitors DESC, page_views DESC
            LIMIT 50
            """,
            (since,)
        ).fetchall()
        top_tracks = connection.execute(
            """
            SELECT e.song_id, s.title, COUNT(*) AS plays
            FROM site_analytics_events e
            LEFT JOIN songs s ON s.id = e.song_id
            WHERE e.event_type = 'play_start' AND e.created_at >= ? AND e.song_id IS NOT NULL
            GROUP BY e.song_id, s.title ORDER BY plays DESC LIMIT 10
            """,
            (since,)
        ).fetchall()
        daily = connection.execute(
            """
            SELECT LEFT(created_at, 10) AS day,
                   COUNT(*) FILTER (WHERE event_type = 'page_view') AS page_views,
                   COUNT(*) FILTER (WHERE event_type = 'play_start') AS plays
            FROM site_analytics_events
            WHERE created_at >= ? GROUP BY LEFT(created_at, 10) ORDER BY day
            """,
            (since,)
        ).fetchall()
        track_total = connection.execute(
            "SELECT COUNT(*) FROM songs WHERE is_public = 1 AND status = 'completed'"
        ).fetchone()[0]
    total_data = dict(totals or {})
    unique_visitors = int(total_data.get("unique_visitors") or 0)
    new_visitors = int(total_data.get("new_visitors") or 0)
    return {
        "success": True,
        "period_days": 30,
        "page_views": int(total_data.get("page_views") or 0),
        "unique_visitors": unique_visitors,
        "registered_accounts": int(total_data.get("registered_accounts") or 0),
        "returning_visitors": max(0, unique_visitors - new_visitors),
        "new_visitors": new_visitors,
        "plays": int(total_data.get("plays") or 0),
        "public_studiomusic_tracks": int(track_total or 0),
        "sources": [dict(row) for row in sources],
        "geography": [dict(row) for row in geography],
        "top_tracks": [dict(row) for row in top_tracks],
        "daily": [dict(row) for row in daily],
        "visitor_count_note": "Visitantes únicos são IDs de navegador, não uma contagem verificada de pessoas."
    }


# ============================================================
# ROOT(ROTA)
# ============================================================

@app.get(
    "/"
)
def root():
    login_file=FRONTEND_DIR / "login.html"
    if not login_file.exists():
        raise HTTPException(
            status_code=404,
            detail="login.html não encontrado."
        )
    return FileResponse(
        path=login_file
    )

# ============================================================
# PLANOS - LISTAR PLANOS DISPONÍVEIS
# ============================================================
@app.get("/api/plans")
def list_plans():
    plans = get_all_plans(
        active_only=True
    )
    return {
        "success": True,
        "plans": plans
    }

@app.get("/api/payments/p2p/options")
def p2p_payment_options(user=Depends(get_current_user)):
    methods = []
    if P2P_UNIFI_DETAILS:
        unifi_method = {
            "id": "unifi_transfer",
            "label": "Transferência internacional UniFi",
            "details": P2P_UNIFI_DETAILS,
            "currency": "USD"
        }
        if P2P_USD_AOA_RATE > 0:
            unifi_method["aoa_per_usd"] = str(P2P_USD_AOA_RATE)
        methods.append(unifi_method)
    if P2P_BANK_DETAILS:
        methods.append({"id": "bank_transfer", "label": "Transferência bancária", "details": P2P_BANK_DETAILS, "currency": "AOA"})
    if P2P_MULTICAIXA_DETAILS:
        methods.append({"id": "multicaixa_express", "label": "Multicaixa Express (manual)", "details": P2P_MULTICAIXA_DETAILS, "currency": "AOA"})
    if P2P_USDC_WALLET_ADDRESS and P2P_USDC_NETWORK and P2P_USDC_AOA_RATE > 0:
        methods.append({
            "id": "usdc", "label": "USDC", "details": "Enviar apenas USDC na rede indicada.",
            "currency": "USDC", "network": P2P_USDC_NETWORK,
            "wallet_address": P2P_USDC_WALLET_ADDRESS,
            "aoa_per_usdc": str(P2P_USDC_AOA_RATE)
        })
    return {"success": True, "methods": methods}

# ============================================================
# SUBSCRIÇÕES - PLANO ACTUAL DO UTILIZADOR
# ============================================================
@app.get("/api/referrals/me")
def my_referrals(user=Depends(get_current_user)):
    code = get_or_create_referral_code(int(user["id"]))
    summary = get_referral_summary(int(user["id"]))
    invite_url = f"{FRONTEND_ORIGIN}/register.html?ref={code}"
    return {"success": True, "code": code, "invite_url": invite_url, **summary}


@app.get("/api/subscriptions/me")
def my_subscription(
    user=Depends(get_current_user)
):
    subscription = get_user_subscription(
        user["id"]
    )
    credits = get_user_credit_summary(user["id"])
    if subscription:
        return {
            "success": True,
            "has_subscription": True,
            "subscription": subscription,
            "credits": credits,
            "total_credits": credits["total_credits"],
            "active_credit_lots": credits["active_lots"],
        }
    free_plan = get_plan_by_code("free")
    return {
        "success": True,
        "has_subscription": False,
        "subscription": None,
        "default_plan": free_plan,
        "credits": credits,
        "total_credits": credits["total_credits"],
        "active_credit_lots": credits["active_lots"],
    }
# ============================================================
# PADDLE — VERIFICAR ASSINATURA DO WEBHOOK
# ============================================================

def verify_paddle_signature(
    raw_body: bytes,
    signature_header: str
):

    if not PADDLE_WEBHOOK_SECRET:
        logger.error(
            "PADDLE_WEBHOOK_SECRET não configurado."
        )
        return False

    if not signature_header:
        return False

    timestamp = None
    signatures = []

    try:

        for part in signature_header.split(";"):

            key, value = part.strip().split("=", 1)

            if key == "ts":
                timestamp = value

            elif key == "h1":
                signatures.append(value)

        if not timestamp or not signatures:
            return False

        timestamp_int = int(timestamp)

        # Tolerância de cinco minutos para pequenas diferenças de relógio.
        if abs(time.time() - timestamp_int) > 300:
            return False

        signed_payload = (
            timestamp.encode("utf-8")
            + b":"
            + raw_body
        )
        expected_signature = hmac.new(
            PADDLE_WEBHOOK_SECRET.encode("utf-8"),
            signed_payload,
            hashlib.sha256
        ).hexdigest()

        return any(
            hmac.compare_digest(
                expected_signature,
                received_signature
            )
            for received_signature in signatures
        )

    except Exception:

        logger.exception(
            "Erro ao verificar assinatura Paddle."
        )

        return False

# ============================================================
# PAGAMENTOS - HISTÓRICO DO UTILIZADOR
# ============================================================
@app.get("/api/payments/me")
def my_payments(
    user=Depends(get_current_user)
):
    payments = get_user_payments(
        user["id"]
    )
    return {
        "success":True,
        "payments":payments
    }

# ============================================================
# PAGAMENTOS — CRIAR PEDIDO
# ============================================================

@app.post("/api/payments")
def create_payment_request(
    data: CreatePaymentRequest,
    user=Depends(get_current_user)
):

    payment_method = data.payment_method.strip().lower()

    allowed_methods = {
        "bank_transfer",
        "multicaixa_express",
        "unifi_transfer",
        "usdc"
    }

    if payment_method not in allowed_methods:

        raise HTTPException(
            status_code=400,
            detail="Método de pagamento inválido."
        )

    # Mantém compatibilidade com os fluxos antigos de bank_transfer e
    # multicaixa_express; estes métodos já eram aceites pelo endpoint.
    if payment_method == "usdc" and not (P2P_USDC_WALLET_ADDRESS and P2P_USDC_NETWORK and P2P_USDC_AOA_RATE > 0):
        raise HTTPException(status_code=503, detail="USDC ainda não está configurado. Configure rede, carteira e taxa AOA/USDC.")

    plan = get_plan_by_id(
        data.plan_id
    )

    if not plan or not plan.get("is_active"):

        raise HTTPException(
            status_code=404,
            detail="Plano inexistente ou indisponível."
        )

    if plan.get("code") == "free":

        raise HTTPException(
            status_code=400,
            detail="O plano gratuito não necessita de pagamento."
        )

    # A moeda e o preço são obtidos da base de dados.
    # Nunca aceitar o preço/moeda enviados pelo navegador.
    plan_currency = str(plan.get("currency") or "AOA").upper()
    from payment_currency import validate_plan_payment_currency, unifi_transfer_amount
    try:
        validate_plan_payment_currency(payment_method, plan_currency)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

    if payment_method == "unifi_transfer":
        if not P2P_UNIFI_DETAILS:
            raise HTTPException(status_code=503, detail="Configure os dados de transferência UniFi antes de activar este método.")
        if plan_currency == "AOA" and P2P_USD_AOA_RATE <= 0:
            raise HTTPException(status_code=503, detail="Configure a taxa AOA/USD para pagamentos UniFi de planos em AOA.")

    amount = float(
        plan.get("price", 0)
    )

    if amount <= 0:

        raise HTTPException(
            status_code=409,
            detail=(
                "Este plano ainda não tem um preço configurado. "
                "Contacte o administrador."
            )
        )

    try:

        payment_id = create_payment(
            user_id=user["id"],
            plan_id=plan["id"],
            amount=amount,
            payment_method=payment_method,
            payment_provider=(
                "manual"
                if payment_method in {"bank_transfer", "unifi_transfer", "usdc"}
                else "pending_integration"
            ),
            transaction_reference=(
                data.transaction_reference.strip()
                if data.transaction_reference
                else None
            )
        )

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    response = {
        "success": True,
        "message": "Pedido criado. Envie o pagamento e aguarde confirmação.",
        "payment_id": payment_id,
        "amount": amount,
        "currency": plan.get("currency", "AOA"),
        "status": "pending",
        "payment_method": payment_method
    }
    if payment_method == "usdc":
        response.update({
            "crypto_amount": str((Decimal(str(amount)) / P2P_USDC_AOA_RATE).quantize(Decimal("0.000001"))),
            "crypto_currency": "USDC",
            "network": P2P_USDC_NETWORK,
            "wallet_address": P2P_USDC_WALLET_ADDRESS
        })
    elif payment_method == "unifi_transfer":
        transfer_amount = unifi_transfer_amount(
            amount, plan_currency, P2P_USD_AOA_RATE
        )
        response.update({
            "transfer_amount_usd": str(transfer_amount.quantize(Decimal("0.01"))),
            "transfer_currency": "USD"
        })
        if plan_currency == "AOA":
            response["aoa_per_usd"] = str(P2P_USD_AOA_RATE)
    return response
@app.post("/api/bitpay/checkout")
def create_bitpay_checkout(
    data: BitPayCheckoutRequest,
    user=Depends(get_current_user)
):

    if not BITPAY_SK:
        raise HTTPException(
            status_code=503,
            detail="BITPAY_SK não está configurada no servidor."
        )

    if BITPAY_ENV != "sandbox":
        raise HTTPException(
            status_code=403,
            detail="Esta integração está configurada para Sandbox."
        )

    # --------------------------------------------------------
    # VALIDAR PLANO
    # --------------------------------------------------------

    plan = get_plan_by_id(data.plan_id)

    if not plan or not plan.get("is_active"):
        raise HTTPException(
            status_code=404,
            detail="Plano inexistente ou indisponível."
        )

    if plan.get("code") == "free":
        raise HTTPException(
            status_code=400,
            detail="O plano gratuito não necessita de pagamento."
        )

    currency = str(
        plan.get("currency", "AOA")
    ).upper()

    if currency != "AOA":
        raise HTTPException(
            status_code=400,
            detail="O BitPay Angola aceita pagamentos em AOA."
        )

    try:
        amount_decimal = Decimal(
            str(plan.get("price", 0))
        )

    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Preço do plano inválido."
        )

    if amount_decimal <= 0:
        raise HTTPException(
            status_code=400,
            detail="O plano não possui um preço válido."
        )

    if amount_decimal != amount_decimal.to_integral_value():
        raise HTTPException(
            status_code=400,
            detail="O preço BitPay deve ser um valor inteiro em AOA."
        )

    amount = int(amount_decimal)

    # --------------------------------------------------------
    # VALIDAR MULTICAIXA EXPRESS
    # --------------------------------------------------------

    mobile = None

    if data.payment_method == "multicaixa_express":

        if not data.mobile:
            raise HTTPException(
                status_code=400,
                detail="O número Multicaixa Express é obrigatório."
            )

        mobile = re.sub(
            r"\D",
            "",
            data.mobile
        )

        if mobile.startswith("244") and len(mobile) == 12:
            mobile = mobile[3:]

        if not re.fullmatch(r"9\d{8}", mobile):
            raise HTTPException(
                status_code=400,
                detail="Número Multicaixa inválido."
            )

    # --------------------------------------------------------
    # CRIAR REFERÊNCIA LOCAL ÚNICA
    # --------------------------------------------------------

    local_reference = (
        "SM-" + uuid.uuid4().hex[:24]
    )

    try:

        payment_id = create_payment(
            user_id=user["id"],
            plan_id=plan["id"],
            amount=amount,
            payment_method=data.payment_method,
            payment_provider="bitpay",
            transaction_reference=local_reference
        )

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except Exception:

        logger.exception(
            "Erro ao criar pagamento local BitPay."
        )

        raise HTTPException(
            status_code=500,
            detail="Não foi possível registar o pagamento."
        )

    # --------------------------------------------------------
    # PREPARAR PEDIDO BITPAY
    # --------------------------------------------------------

    payload = {

        "amount": amount,

        "currency": "AOA",

        "payment_method": data.payment_method,

        "merchant_reference": local_reference,

        "metadata": {

            "local_payment_id": str(payment_id),

            "user_id": str(user["id"]),

            "plan_id": str(plan["id"]),

            "plan_code": str(plan["code"])

        }
    }

    if data.payment_method == "multicaixa_express":

        payload["customer"] = {
            "mobile": mobile
        }

    headers = {

        "Authorization": f"Bearer {BITPAY_SK}",

        "Content-Type": "application/json",

        "Idempotency-Key": local_reference

    }

    # --------------------------------------------------------
    # ENVIAR PARA BITPAY
    # --------------------------------------------------------

    try:

        response = requests.post(

            f"{BITPAY_API_BASE}/payment_intents",

            headers=headers,

            json=payload,

            timeout=20

        )

        if not response.ok:

            logger.error(
                "BitPay recusou pedido: HTTP %s - %s",
                response.status_code,
                response.text[:1000]
            )

            # Apenas rejeitar quando existe uma resposta
            # definitiva de erro do fornecedor.
            # Timeout e respostas ambíguas permanecem pendentes.

            if (
                400 <= response.status_code < 500
                and response.status_code not in {408, 409, 429}
            ):

                update_payment_status(
                    payment_id=payment_id,
                    status="rejected",
                    admin_note="BitPay recusou o pedido."
                )

            raise HTTPException(
                status_code=502,
                detail=(
                    "Não foi possível concluir a comunicação "
                    "com o BitPay. Consulta o histórico antes "
                    "de tentar criar outro pagamento."
                )
            )

        result = response.json()

    except HTTPException:
        raise

    except requests.RequestException:

        logger.exception(
            "Falha de comunicação com BitPay."
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Sem resposta do BitPay. O pagamento local "                "permanece pendente para evitar duplicação."
            )
        )

    except ValueError:

        logger.exception(
            "Resposta JSON inválida do BitPay."
        )

        raise HTTPException(
            status_code=502,
            detail="O BitPay devolveu uma resposta inválida."
        )

    # --------------------------------------------------------
    # VALIDAR RESPOSTA
    # --------------------------------------------------------

    bitpay_payment_id = result.get("id")

    if not bitpay_payment_id:

        logger.error(
            "BitPay não devolveu o ID do pagamento: %s",
            result
        )

        raise HTTPException(
            status_code=502,
            detail="O BitPay não devolveu o identificador do pagamento."
        )

    # --------------------------------------------------------
    # GUARDAR ID DO FORNECEDOR
    # --------------------------------------------------------

    try:

        with get_connection() as connection:

            connection.execute(
                """
                UPDATE payments

                SET
                    provider_transaction_id = ?,
                    updated_at = ?

                WHERE id = ?
                  AND payment_provider = 'bitpay'
                """,
                (
                    bitpay_payment_id,
                    datetime.utcnow().isoformat(),
                    payment_id
                )
            )

            connection.commit()

    except Exception:

        logger.exception(
            "Não foi possível guardar o ID BitPay."
        )

        raise HTTPException(
            status_code=500,
            detail="Pagamento criado, mas não foi possível actualizar o registo local."
        )

    # --------------------------------------------------------
    # RESPOSTA AO FRONTEND
    # --------------------------------------------------------

    return {

        "success": True,

        "provider": "bitpay",

        "environment": BITPAY_ENV,

        "payment_id": payment_id,

        "bitpay_payment_id": bitpay_payment_id,

        "plan_code": plan["code"],

        "amount": amount,

        "currency": "AOA",

        "payment_method": data.payment_method,

        "status": result.get("status", "PENDING"),

        "reference": result.get("reference"),

        "message": (
            "Pagamento criado. Aguarda a confirmação "
            "do Multicaixa."
        )

    }


# Os planos Básicos e Premium que configuramos inicialmente têm preço Zero.
# Esta rota recusará pedidos pagos enquanto o administrador não definir preços válidos

#=============================================================
# ADMIN - LISTAR PAGAMENTOS
#=============================================================
@app.get("/api/admin/payments")
def admin_list_payments(
    status: Optional[str] = Query(
        default=None
    ),
    admin=Depends(require_admin)
):
    allowed_statuses = {
        "pending",
        "confirmed",
        "rejected",
        "cancelled"
    }

    if status is not None and status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail="Estado de pagamento inválido."
        )
    payments = get_all_payments(
        status=status
    )
    return {
        "success": True,
        "payments": payments
    }

#=============================================================
# ADMIN - ANALISAR PAGAMENTO
#=============================================================
@app.patch("/api/admin/payments/{payment_id}/review")
def admin_review_payment(
    payment_id: int,
    data: ReviewPaymentRequest,
    admin=Depends(require_admin)
):
    payment = get_payment_by_id(
        payment_id
    )

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Pagamento não encontrado."
        )
    if payment.get("status") != "pending":
        raise HTTPException(
            status_code=409,
            detail=(
                "Este pagamento já foi analisado"
                "ou deixou de estar pendente."
            )
        )

    # Pagamentos de fornecedores externos só podem ser confirmados
    # pelo webhook autenticado do próprio fornecedor.
    if payment.get("payment_provider") not in {"manual", "pending_integration", None, ""}:
        raise HTTPException(
            status_code=403,
            detail="Este pagamento deve ser confirmado pelo fornecedor. A aprovação manual está bloqueada."
        )

    if data.status == "confirmed" and (
        not payment.get("proof_file") or not payment.get("payment_proof_hash")
    ):
        raise HTTPException(
            status_code=409,
            detail="Não existe comprovativo válido associado. Solicite o envio do comprovativo antes da análise."
        )

    if data.status == "confirmed" and len((data.admin_note or "").strip()) < 8:
        raise HTTPException(
            status_code=400,
            detail="Regista uma nota de auditoria a confirmar que verificaste a entrada do valor no extracto/conta de recebimento."
        )

    try:
        if data.status == "confirmed":
            # Só confirmar depois de verificar
            # efectivamente o recebimento do dinheiro.
            result = confirm_payment_and_activate_subscription(
                payment_id=payment_id,
                reviewed_by=admin["id"],
                admin_note=data.admin_note
            )
            if result is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "O pagamento já foi processado ou não está pendente."
                    )
                )

            return {
                "success": True,
                "message": (
                    "Pagamento confirmado e subscrição activada."
                ),
                "result": result
            }
        updated = update_payment_status(
            payment_id=payment_id,
            status="rejected",
            reviewed_by=admin["id"],
            admin_note=data.admin_note
        )
        if not updated:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Não foi possivel rejeitar o pagamento."
                    "Verifique o estado actual."
                )
            )
        return {
            "success":True,
            "message":"Pagamento regeitado.",
            "payment_id":payment_id,
            "status": "rejected"
        }
    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

# ============================================================
# PAGAMENTOS - ENVIAR COMPROVATIVO
# ============================================================

@app.post("/api/payments/{payment_id}/proof")
async def upload_payment_proof(
    payment_id: int,
    file: UploadFile = File(...),
    user=Depends(get_current_user)
):

    payment = get_payment_by_id(payment_id)

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Pagamento não encontrado."
        )

    if payment["user_id"] != user["id"]:
        raise HTTPException(
            status_code=403,
            detail="Não tem autorização para este pagamento."
        )

    if payment["status"] != "pending":
        raise HTTPException(
            status_code=400,
            detail="Este pagamento já foi processado."
        )

    if payment["payment_method"] not in {"bank_transfer", "unifi_transfer", "multicaixa_express", "usdc"}:
        raise HTTPException(
            status_code=400,
            detail="Este método não aceita comprovativo manual."
        )

    if payment.get("proof_file") and payment.get("payment_proof_hash"):
        raise HTTPException(
            status_code=409,
            detail="Este pagamento já possui um comprovativo registado."
        )

    if file.content_type not in ALLOWED_PAYMENT_PROOF_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Formato inválido. Utilize JPG, PNG ou PDF."
        )

    try:
        content = await file.read(
            MAX_PAYMENT_PROOF_SIZE + 1
        )

        if len(content) > MAX_PAYMENT_PROOF_SIZE:
            raise HTTPException(
                status_code=413,
                detail="O comprovativo não pode ultrapassar 5 MB."
            )

        if not content:
            raise HTTPException(
                status_code=400,
                detail="O ficheiro está vazio."
            )

        # Validar a assinatura real do ficheiro.
        # Não confiar apenas no Content-Type enviado.

        if file.content_type == "image/jpeg":

            valid = content.startswith(b"\xff\xd8\xff")

        elif file.content_type == "image/png":

            valid = content.startswith(
                b"\x89PNG\r\n\x1a\n"
            )

        else:

            valid = content.startswith(b"%PDF-")

        if not valid:
            raise HTTPException(
                status_code=400,
                detail="O conteúdo do ficheiro não corresponde ao formato."
            )

        extension = ALLOWED_PAYMENT_PROOF_TYPES[
            file.content_type
        ]

        filename = f"{uuid.uuid4().hex}{extension}"

        filepath = PAYMENT_PROOFS_DIR / filename

        # O hash identifica exactamente o ficheiro. Um mesmo recibo
        # não pode ser reutilizado para pagar duas encomendas/contas.
        proof_hash = hashlib.sha256(content).hexdigest()

        with get_connection() as connection:
            duplicate = connection.execute(
                """
                SELECT id FROM payments
                WHERE payment_proof_hash = ?
                  AND id <> ?
                LIMIT 1
                """,
                (proof_hash, payment_id)
            ).fetchone()

        if duplicate:
            raise HTTPException(
                status_code=409,
                detail="Este comprovativo já foi utilizado noutro pagamento. Não será aceite novamente."
            )

        # Criar o ficheiro sem substituir outro existente.
        with open(filepath, "xb") as destination:
            destination.write(content)

        try:
            updated = update_payment_proof(
                payment_id=payment_id,
                user_id=user["id"],
                proof_file=filename,
                proof_hash=proof_hash
            )

        except Exception as error:

            filepath.unlink(missing_ok=True)
            if getattr(error, "pgcode", None) == "23505":
                raise HTTPException(
                    status_code=409,
                    detail="Este comprovativo ou referência já está associado a outro pagamento."
                )
            raise

        if not updated:

            filepath.unlink(missing_ok=True)

            raise HTTPException(
                status_code=409,
                detail=(
                    "Não foi possível associar o comprovativo. "
                    "O pagamento pode ter sido alterado."
                )
            )

        return {
            "success": True,
            "message": "Comprovativo enviado com sucesso.",
            "payment_id": payment_id,
            "status": "pending",
            "verification_status": "awaiting_manual_verification",
            "verification_message": "Comprovativo recebido. O ficheiro será analisado; o envio não confirma que o dinheiro entrou na conta.",
            "proof_uploaded": True
        }

    finally:

        await file.close()

@app.get("/api/admin/payments/{payment_id}/proof")
def admin_download_payment_proof(payment_id: int, admin=Depends(require_admin)):
    payment = get_payment_by_id(payment_id)
    if not payment:
        raise HTTPException(status_code=404, detail="Pagamento não encontrado.")
    filename = payment.get("proof_file")
    if not filename:
        raise HTTPException(status_code=404, detail="Este pagamento não tem comprovativo.")
    safe_name = Path(str(filename)).name
    filepath = PAYMENT_PROOFS_DIR / safe_name
    if not filepath.is_file():
        raise HTTPException(status_code=404, detail="Comprovativo não encontrado no servidor.")
    return FileResponse(filepath, filename=safe_name)

# ============================================================
# PAGAMENTOS - CONSULTAR COMPROVATIVO
# ============================================================

@app.get("/api/payments/{payment_id}/proof")
def view_payment_proof(
    payment_id: int,
    user=Depends(get_current_user)
):

    payment = get_payment_by_id(payment_id)

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Pagamento não encontrado."
        )

    is_owner = payment["user_id"] == user["id"]

    is_admin = bool(user.get("is_admin"))

    if not is_owner and not is_admin:
        raise HTTPException(
            status_code=403,
            detail="Acesso não autorizado."
        )
    filename = payment.get("proof_file")

    if not filename:
        raise HTTPException(
            status_code=404,
            detail="Este pagamento não possui comprovativo."
        )

    # Impedir acesso a caminhos fora da pasta privada.

    filepath = (
        PAYMENT_PROOFS_DIR / filename
    ).resolve()

    if filepath.parent != PAYMENT_PROOFS_DIR.resolve():
        raise HTTPException(
            status_code=403,
            detail="Caminho de ficheiro inválido."
        )

    if not filepath.is_file():
        raise HTTPException(
            status_code=404,
            detail="Ficheiro não encontrado."
        )

    return FileResponse(
        path=str(filepath),
        filename=filepath.name,
        media_type="application/octet-stream"
    )


# ============================================================
# PADDLE — WEBHOOK
# StudioMusic.AI
# ============================================================

def paddle_datetime(value):

    if not value:
        return None

    try:

        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).replace(
            tzinfo=None
        ).isoformat()

    except Exception:

        return None


def paddle_transaction_price_ids(data):

    price_ids = []

    for item in data.get("items", []):

        price_id = item.get("price_id")

        if not price_id:

            price = item.get("price") or {}

            price_id = price.get("id")

        if price_id:
            price_ids.append(price_id)

    return price_ids


def paddle_transaction_amount(data):

    totals = (
        data.get("details", {})
        .get("totals", {})
    )

    total = totals.get("total")

    if total is None:
        return None

    try:

        # Paddle envia os valores monetários
        # em unidades mínimas da moeda.
        return Decimal(str(total)) / Decimal("100")

    except Exception:

        return None


# ============================================================
# PROCESSAR TRANSAÇÃO CONCLUÍDA
# ============================================================

def process_paddle_transaction(
    connection,
    data
):

    transaction_id = data.get("id")

    subscription_id = data.get(
        "subscription_id"
    )

    customer_id = data.get(
        "customer_id"
    )

    custom_data = (
        data.get("custom_data") or {}
    )

    local_payment_id = custom_data.get(
        "local_payment_id"
    )

    currency = data.get(
        "currency_code"
    )

    amount = paddle_transaction_amount(data)

    if not transaction_id:
        raise ValueError(
            "Transação Paddle sem identificador."
        )

    # Idempotência ao nível da transacção: um mesmo transaction_id
    # não pode criar pagamentos/lotes adicionais em webhooks repetidos.
    already_processed = connection.execute(
        """
        SELECT id FROM payments
        WHERE provider_transaction_id = ? AND status = 'confirmed'
        LIMIT 1
        """,
        (transaction_id,)
    ).fetchone()
    if already_processed:
        return

    if currency != "USD":
        raise ValueError(
            "A moeda da transação não é USD."
        )

    if amount is None or amount <= 0:
        raise ValueError(
            "Valor da transação inválido."
        )

    if not subscription_id:
        raise ValueError(
            "A transação não contém uma assinatura Paddle."
        )

    price_ids = paddle_transaction_price_ids(
        data
    )

    # --------------------------------------------------------
    # LOCALIZAR PAGAMENTO INICIAL
    # --------------------------------------------------------

    payment = None

    if local_payment_id:

        try:

            local_payment_id = int(
                local_payment_id
            )

        except (TypeError, ValueError):

            raise ValueError(
                "Identificador local de pagamento inválido."
            )

        cursor = connection.execute(
            """
            SELECT
                payments.*,
                plans.code AS plan_code,
                plans.duration_days,
                plans.price_usd

            FROM payments

            INNER JOIN plans
                ON plans.id = payments.plan_id

            WHERE payments.id = ?
            FOR UPDATE OF payments
            """,
            (local_payment_id,)
        )

        payment = cursor.fetchone()

    # --------------------------------------------------------
    # SE NÃO EXISTIR PAGAMENTO INICIAL,
    # PROCURAR ASSINATURA PARA RENOVAÇÃO
    # --------------------------------------------------------

    existing_subscription = connection.execute(
        """
        SELECT *
        FROM subscriptions
        WHERE provider_subscription_id = ?
        LIMIT 1
        """,
        (subscription_id,)
    ).fetchone()

    if payment is None:

        if existing_subscription is None:

            logger.warning(
                "Transação Paddle sem pagamento local associado: %s",
                transaction_id
            )

            return

        # Pagamento de renovação.
        subscription = existing_subscription

        plan = connection.execute(
            """
            SELECT *
            FROM plans
            WHERE id = ?
            """,
            (subscription["plan_id"],)
        ).fetchone()

        if not plan:
            raise ValueError(
                "Plano da assinatura não encontrado."
            )

        now = datetime.utcnow().isoformat()

        renewal_cursor = connection.execute(
            """
            INSERT INTO payments (
                user_id,
                plan_id,
                subscription_id,
                amount,
                currency,
                payment_method,
                payment_provider,
                transaction_reference,
                provider_transaction_id,
                status,
                confirmed_at,
                created_at,
                updated_at
            )
            VALUES (
                ?, ?, ?, ?, 'USD',
                'card', 'paddle',
                ?, ?, 'confirmed',
                ?, ?, ?
            )
            """,
            (
                subscription["user_id"],
                subscription["plan_id"],
                subscription["id"],
                float(amount),
                transaction_id,
                transaction_id,
                now,
                now,
                now
            )
        )

        period = data.get(
            "billing_period"
        ) or {}

        period_end = paddle_datetime(
            period.get("ends_at")
        )

        if not period_end:

            period_end = (
                datetime.utcnow()
                + timedelta(
                    days=plan["duration_days"]
                )
            ).isoformat()

        period_start = paddle_datetime(
            (data.get("billing_period") or {}).get("starts_at")
        ) or now

        connection.execute(
            """
            UPDATE subscriptions

            SET
                status = 'active',
                starts_at = ?,
                expires_at = ?,
                next_billing_at = ?,
                updated_at = ?

            WHERE id = ?
            """,
            (
                period_start,
                period_end,
                period_end,
                now,
                subscription["id"]
            )
        )

        activate_payment_credits(
            connection, renewal_cursor.lastrowid, subscription["id"],
            period_start, period_end, now
        )

        return

    # --------------------------------------------------------
    # VALIDAR PAGAMENTO INICIAL
    # --------------------------------------------------------

    if payment["payment_provider"] != "paddle":
        raise ValueError(
            "O pagamento não pertence ao Paddle."
        )

    if payment["currency"] != "USD":
        raise ValueError(
            "O pagamento local não está em USD."
        )

    plan_code = payment["plan_code"]

    expected_price_id = PADDLE_PRICE_IDS.get(
        plan_code
    )

    if not expected_price_id:
        raise ValueError(
            "Price ID não configurado para o plano."
        )

    if expected_price_id not in price_ids:
        raise ValueError(
            "O Price ID recebido não corresponde ao plano."
        )

    # Confirmar também o valor cobrado. O Price ID isolado não basta
    # se o checkout tiver sido alterado ou configurado incorrectamente.
    try:
        # O valor guardado no registo local foi definido pelo backend
        # ao criar o checkout; não confiar no valor do webhook isoladamente.
        expected_amount = Decimal(str(payment.get("amount") or "0"))
        received_amount = Decimal(str(amount))
    except Exception:
        raise ValueError("Não foi possível validar o valor da transação Paddle.")

    if expected_amount <= 0 or received_amount != expected_amount:
        raise ValueError("O valor recebido do Paddle não corresponde ao preço USD do plano.")

    now = datetime.utcnow().isoformat()

    # --------------------------------------------------------
    # IMPEDIR PROCESSAMENTO DUPLICADO
    # --------------------------------------------------------

    if payment["status"] == "confirmed":

        if payment["provider_transaction_id"] == transaction_id:
            return

        # Se já estava confirmado por outra transação,
        # a transação atual é uma renovação.
        if existing_subscription is None:
            raise ValueError(
                "Assinatura não encontrada para renovação."
            )

        subscription = existing_subscription

        renewal_cursor = connection.execute(
            """
            INSERT INTO payments (
                user_id,
                plan_id,
                subscription_id,
                amount,
                currency,
                payment_method,                payment_provider,
                transaction_reference,
                provider_transaction_id,
                status,
                confirmed_at,
                created_at,
                updated_at
            )
            VALUES (
                ?, ?, ?, ?, 'USD',
                'card', 'paddle',
                ?, ?, 'confirmed',
                ?, ?, ?
            )
            """,
            (
                subscription["user_id"],
                subscription["plan_id"],
                subscription["id"],
                float(amount),
                transaction_id,
                transaction_id,
                now,
                now,
                now
            )
        )

        period = data.get("billing_period") or {}
        period_start = paddle_datetime(period.get("starts_at")) or now
        period_end = paddle_datetime(period.get("ends_at"))
        if not period_end:
            period_end = (
                datetime.utcnow()
                + timedelta(days=payment["duration_days"])
            ).isoformat()

        connection.execute(
            """
            UPDATE subscriptions
            SET status = 'active', starts_at = ?, expires_at = ?,
                next_billing_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (period_start, period_end, period_end, now, subscription["id"])
        )

        activate_payment_credits(
            connection, renewal_cursor.lastrowid, subscription["id"],
            period_start, period_end, now
        )

        return

    if payment["status"] != "pending":
        raise ValueError(
            "O pagamento não está pendente."
        )

    # --------------------------------------------------------
    # CRIAR OU REUTILIZAR ASSINATURA
    # --------------------------------------------------------

    period = data.get(
        "billing_period"
    ) or {}

    period_start = (
        paddle_datetime(
            period.get("starts_at")
        )
        or now
    )

    period_end = paddle_datetime(
        period.get("ends_at")
    )

    if not period_end:

        period_end = (
            datetime.utcnow()
            + timedelta(
                days=payment["duration_days"]
            )
        ).isoformat()

    if existing_subscription:

        subscription_local_id = existing_subscription["id"]

        connection.execute(
            """
            UPDATE subscriptions

            SET
                status = 'active',
                starts_at = ?,
                expires_at = ?,
                auto_renew = 1,
                billing_provider = 'paddle',
                provider_customer_id = ?,
                next_billing_at = ?,
                updated_at = ?

            WHERE id = ?
            """,
            (
                period_start,
                period_end,
                customer_id,
                period_end,
                now,
                subscription_local_id
            )
        )

    else:

        cursor = connection.execute(
            """
            INSERT INTO subscriptions (
                user_id,
                plan_id,
                status,
                starts_at,
                expires_at,
                auto_renew,
                billing_provider,
                provider_subscription_id,
                provider_customer_id,
                next_billing_at,
                cancel_at_period_end,
                created_at,
                updated_at
            )
            VALUES (
                ?, ?, 'active',
                ?, ?, 1,
                'paddle', ?, ?, ?,
                0, ?, ?
            )
            """,
            (
                payment["user_id"],
                payment["plan_id"],
                period_start,
                period_end,
                subscription_id,
                customer_id,
                period_end,
                now,
                now
            )
        )

        subscription_local_id = cursor.lastrowid

    # --------------------------------------------------------
    # CONFIRMAR PAGAMENTO
    # --------------------------------------------------------

    connection.execute(
        """
        UPDATE payments

        SET
            status = 'confirmed',
            amount = ?,
            subscription_id = ?,
            provider_transaction_id = ?,
            confirmed_at = ?,
            verification_source = 'provider_webhook',
            verified_at = ?,
            updated_at = ?

        WHERE id = ?
          AND status = 'pending'
        """,
        (
            float(amount),
            subscription_local_id,
            transaction_id,
            now,
            now,
            now,
            payment["id"]
        )
    )

    activate_payment_credits(
        connection, payment["id"], subscription_local_id,
        period_start, period_end, now
    )
    qualify_referral_for_paid_subscription(
        connection, int(payment["user_id"]), int(payment["id"])
    )


# ============================================================
# ATUALIZAR ESTADO DA ASSINATURA PADDLE
# ============================================================

def process_paddle_subscription(
    connection,
    data,
    event_type
):

    provider_subscription_id = data.get(
        "id"
    )

    if not provider_subscription_id:
        return

    subscription = connection.execute(
        """
        SELECT id
        FROM subscriptions
        WHERE provider_subscription_id = ?
        LIMIT 1
        """,
        (provider_subscription_id,)
    ).fetchone()

    if not subscription:
        logger.warning(
            "Assinatura Paddle ainda não encontrada: %s",
            provider_subscription_id
        )
        return

    status = data.get("status")

    cancel_at_period_end = bool(
        data.get("scheduled_change")
        and data["scheduled_change"].get("action") == "cancel"
    )

    current_period = data.get(
        "current_billing_period"
    ) or {}

    period_end = paddle_datetime(
        current_period.get("ends_at")
    )

    now = datetime.utcnow().isoformat()

    if event_type == "subscription.canceled":
        local_status = "cancelled"

    elif status == "canceled":
        local_status = "cancelled"

    elif status in ("active", "trialing"):
        local_status = "active"

    else:
        # Não revogar acesso automaticamente em estados
        # transitórios, como past_due.
        local_status = None

    connection.execute(
        """
        UPDATE subscriptions

        SET
            status = COALESCE(?, status),
            provider_customer_id = COALESCE(?, provider_customer_id),
            next_billing_at = COALESCE(?, next_billing_at),
            expires_at = COALESCE(?, expires_at),
            cancel_at_period_end = ?,
            auto_renew = ?,
            updated_at = ?

        WHERE id = ?
        """,
        (
            local_status,
            data.get("customer_id"),
            period_end,
            period_end,
            1 if cancel_at_period_end else 0,
            0 if cancel_at_period_end or local_status == "cancelled" else 1,
            now,
            subscription["id"]
        )
    )


# ============================================================
# ENDPOINT PÚBLICO DO WEBHOOK
# ============================================================

@app.post("/api/paddle/webhook")
async def paddle_webhook(
    request: Request
):

    if not PADDLE_WEBHOOK_SECRET:

        raise HTTPException(
            status_code=503,
            detail="Webhook Paddle não configurado."
        )

    raw_body = await request.body()

    signature = request.headers.get(
        "Paddle-Signature",
        ""
    )

    if not verify_paddle_signature(
        raw_body,
        signature
    ):

        raise HTTPException(
            status_code=401,
            detail="Assinatura Paddle inválida."
        )

    try:

        payload = json.loads(
            raw_body.decode("utf-8")
        )

    except Exception:

        raise HTTPException(
            status_code=400,
            detail="JSON do Webhook inválido."
        )

    event_id = payload.get("event_id")
    event_type = payload.get("event_type")
    occurred_at = payload.get("occurred_at")
    data = payload.get("data") or {}

    if not event_id or not event_type:

        raise HTTPException(
            status_code=400,
            detail="Identificação do evento inválida."
        )

    now = datetime.utcnow().isoformat()

    try:
        with get_connection() as connection:
            inserted = connection.execute(
                """
                INSERT INTO paddle_webhook_events (
                    event_id, event_type, occurred_at,
                    processing_status, payload_json, received_at
                )
                VALUES (?, ?, ?, 'received', ?, ?)
                ON CONFLICT (event_id) DO NOTHING
                """,
                (event_id, event_type, occurred_at, raw_body.decode("utf-8"), now)
            )
            if inserted.rowcount == 0:
                existing = connection.execute(
                    "SELECT processing_status FROM paddle_webhook_events WHERE event_id = ?",
                    (event_id,)
                ).fetchone()
                if existing and existing["processing_status"] == "processed":
                    return {"success": True, "duplicate": True}
                if existing and existing["processing_status"] == "failed":
                    connection.execute(
                        """
                        UPDATE paddle_webhook_events
                        SET processing_status = 'received',
                            error_message = NULL,
                            received_at = ?
                        WHERE event_id = ? AND processing_status = 'failed'
                        """,
                        (now, event_id)
                    )
                else:
                    raise HTTPException(status_code=409, detail="Este evento já está a ser processado.")

            # ------------------------------------------------
            # PROCESSAR EVENTO AUTENTICADO
            # ------------------------------------------------
            # ------------------------------------------------
            # EVENTOS DE TRANSAÇÃO
            # ------------------------------------------------

            if event_type == "transaction.completed":

                process_paddle_transaction(
                    connection,
                    data                )

            # ------------------------------------------------
            # EVENTOS DE ASSINATURA
            # ------------------------------------------------

            elif event_type in (
                "subscription.created",
                "subscription.updated",
                "subscription.canceled"
            ):

                process_paddle_subscription(
                    connection,
                    data,
                    event_type
                )

            # ------------------------------------------------
            # MARCAR EVENTO COMO PROCESSADO
            # ------------------------------------------------

            connection.execute(
                """
                UPDATE paddle_webhook_events

                SET
                    processing_status = 'processed',
                    processed_at = ?,
                    error_message = NULL

                WHERE event_id = ?
                """,
                (
                    datetime.utcnow().isoformat(),
                    event_id
                )
            )

            connection.commit()

        logger.info(
            "Webhook Paddle processado: %s (%s)",
            event_id,
            event_type
        )

        return {
            "success": True,
            "event_id": event_id,
            "event_type": event_type
        }

    except Exception as error:

        logger.exception(
            "Erro ao processar Webhook Paddle."
        )

        try:

            with get_connection() as connection:

                connection.execute(
                    """
                    UPDATE paddle_webhook_events

                    SET
                        processing_status = 'failed',
                        error_message = ?,
                        processed_at = ?

                    WHERE event_id = ?
                    """,
                    (
                        str(error)[:1000],
                        datetime.utcnow().isoformat(),
                        event_id
                    )
                )

                connection.commit()

        except Exception:

            logger.exception(
                "Não foi possível registar falha do Webhook."
            )

        raise HTTPException(
            status_code=500,
            detail="Erro ao processar notificação Paddle."
        )

# ============================================================
# BITPAY — VERIFICAR ASSINATURA WEBHOOK
# ============================================================

def verify_bitpay_signature(
    raw_body: bytes,
    signature_header: Optional[str]
):

    if not BITPAY_WEBHOOK_SECRET:
        logger.error(
            "BITPAY_WEBHOOK_SECRET não configurada."
        )
        return False

    if not signature_header:
        return False

    match = re.fullmatch(
        r"t=(\d+),v1=([a-fA-F0-9]{64})",
        signature_header.strip()
    )

    if not match:
        return False

    timestamp = match.group(1)
    received_signature = match.group(2)

    try:

        timestamp_int = int(timestamp)

        # Tolerância de 10 minutos.

        if abs(time.time() - timestamp_int) > 600:
            return False

        signed_payload = (
            timestamp.encode("utf-8")
            + b"."
            + raw_body
        )

        expected_signature = hmac.new(
            BITPAY_WEBHOOK_SECRET.encode("utf-8"),
            signed_payload,
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(
            expected_signature,
            received_signature
        )

    except Exception:

        logger.exception(
            "Erro na verificação do webhook BitPay."
        )

        return False


# ============================================================
# BITPAY — LOCALIZAR PAGAMENTO
# ============================================================

def get_bitpay_local_payment(
    bitpay_payment_id: str,
    metadata: dict
):

    with get_connection() as connection:

        payment = connection.execute(
            """
            SELECT *
            FROM payments

            WHERE payment_provider = 'bitpay'
              AND provider_transaction_id = ?

            LIMIT 1
            """,
            (bitpay_payment_id,)
        ).fetchone()

        if payment is not None:
            return dict(payment)

        # Segunda possibilidade:
        # procurar pelo ID local enviado nos metadata.

        local_payment_id = metadata.get(
            "local_payment_id"
        )

        if local_payment_id:

            try:
                local_payment_id = int(local_payment_id)
            except (TypeError, ValueError):
                return None

            payment = connection.execute(
                """
                SELECT *
                FROM payments

                WHERE id = ?
                  AND payment_provider = 'bitpay'

                LIMIT 1
                """,
                (local_payment_id,)
            ).fetchone()

            if payment is not None:
                return dict(payment)

    return None


# ============================================================
# BITPAY — PROCESSAR EVENTO
# ============================================================

def process_bitpay_event(event):

    event_type = event.get("type")

    data = event.get("data") or {}

    bitpay_payment_id = data.get("id")

    if event_type not in {
        "payment.succeeded",
        "payment.failed",
        "payment.expired",
        "payment.cancelled",
        "payment.unknown",
        "payment.reconciled",
        "reference.paid"
    }:

        logger.info(
            "Evento BitPay ignorado: %s",
            event_type
        )

        return

    if not bitpay_payment_id:
        raise ValueError(
            "Evento BitPay sem identificador de pagamento."
        )

    metadata = data.get("metadata") or {}

    payment = get_bitpay_local_payment(
        bitpay_payment_id,
        metadata
    )

    if not payment:

        raise ValueError(
            "Pagamento local não encontrado para o evento BitPay."
        )

    payment_id = int(payment["id"])

    # --------------------------------------------------------
    # PAGAMENTO CONFIRMADO
    # --------------------------------------------------------

    if event_type == "payment.succeeded":

        if data.get("status") != "SUCCEEDED":

            raise ValueError(
                "O estado do pagamento não é SUCCEEDED."
            )

        currency = str(
            data.get("currency", "")
        ).upper()

        if currency != "AOA" or payment["currency"] != "AOA":

            raise ValueError(
                "Moeda do pagamento não corresponde a AOA."
            )

        try:

            received_amount = Decimal(
                str(data.get("amount"))
            )

            local_amount = Decimal(
                str(payment["amount"])
            )

        except Exception:

            raise ValueError(
                "Valor do pagamento inválido."
            )

        if received_amount != local_amount:

            raise ValueError(
                "O valor recebido não corresponde ao pagamento local."
            )

        if payment["status"] == "confirmed":
            return

        if payment["status"] != "pending":

            raise ValueError(
                "O pagamento local já não está pendente."
            )

        result = confirm_payment_and_activate_subscription(
            payment_id=payment_id,
            admin_note="Confirmado automaticamente pelo webhook BitPay."
        )

        if result is None:

            # Pode acontecer se outro evento já tiver
            # confirmado o mesmo pagamento.

            current_payment = get_payment_by_id(payment_id)

            if (
                not current_payment
                or current_payment.get("status") != "confirmed"
            ):

                raise ValueError(
                    "Não foi possível activar a assinatura."
                )

        logger.info(
            "Pagamento BitPay confirmado: %s",
            bitpay_payment_id
        )

        return

    # --------------------------------------------------------
    # PAGAMENTO FALHOU
    # --------------------------------------------------------

    if event_type in {
        "payment.failed",
        "payment.expired"
    }:

        if payment["status"] == "pending":

            update_payment_status(
                payment_id=payment_id,
                status="rejected",
                admin_note=(
                    "BitPay: "
                    + str(data.get("failure_code") or event_type)
                )
            )

        return

    # --------------------------------------------------------
    # PAGAMENTO CANCELADO
    # --------------------------------------------------------

    if event_type == "payment.cancelled":

        if payment["status"] == "pending":

            update_payment_status(
                payment_id=payment_id,
                status="cancelled",
                admin_note="Pagamento cancelado no BitPay."
            )

        return

    # --------------------------------------------------------
    # UNKNOWN / RECONCILED / REFERENCE PAID
    # --------------------------------------------------------

    # UNKNOWN não significa falha.
    # REFERENCE PAID não substitui payment.succeeded.
    # RECONCILED é informativo.
    #
    # Mantemos o pagamento pendente até receber
    # o evento payment.succeeded.
    
    return

# ============================================================
# BITPAY — WEBHOOK PRINCIPAL
# ============================================================

@app.post("/api/bitpay/webhook")
async def bitpay_webhook(
    request: Request
):

    raw_body = await request.body()

    signature = request.headers.get(
        "BitPay-Signature"
    )

    event_header_id = request.headers.get(
        "BitPay-Event-Id"
    )

    # --------------------------------------------------------
    # VALIDAR ASSINATURA
    # --------------------------------------------------------

    if not verify_bitpay_signature(
        raw_body,
        signature
    ):

        logger.warning(
            "Webhook BitPay rejeitado: assinatura inválida."
        )

        raise HTTPException(
            status_code=401,
            detail="Assinatura BitPay inválida."
        )

    # --------------------------------------------------------
    # LER EVENTO
    # --------------------------------------------------------

    try:

        event = json.loads(
            raw_body.decode("utf-8")
        )

    except Exception:

        raise HTTPException(
            status_code=400,
            detail="JSON do webhook inválido."
        )

    event_id = (
        event_header_id
        or event.get("id")
    )

    event_type = event.get("type")

    if not event_id or not event_type:

        raise HTTPException(
            status_code=400,
            detail="Identificador ou tipo de evento em falta."
        )

    # --------------------------------------------------------
    # REGISTAR EVENTO E EVITAR DUPLICAÇÃO
    # --------------------------------------------------------

    try:

        with get_connection() as connection:

            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO bitpay_webhook_events (
                    event_id,
                    event_type,
                    status,
                    received_at
                )
                VALUES (?, ?, 'processing', ?)
                """,
                (
                    event_id,
                    event_type,
                    datetime.utcnow().isoformat()
                )
            )

            if cursor.rowcount == 0:

                existing = connection.execute(
                    """
                    SELECT status
                    FROM bitpay_webhook_events
                    WHERE event_id = ?
                    """,
                    (event_id,)
                ).fetchone()

                if existing and existing["status"] == "processed":

                    return {
                        "success": True,
                        "duplicate": True
                    }

                raise HTTPException(
                    status_code=409,
                    detail="Este evento já está a ser processado."
                )

            connection.commit()

        # ----------------------------------------------------
        # PROCESSAR
        # ----------------------------------------------------

        process_bitpay_event(event)

        # ----------------------------------------------------
        # MARCAR COMO PROCESSADO
        # ----------------------------------------------------

        with get_connection() as connection:

            connection.execute(
                """
                UPDATE bitpay_webhook_events

                SET
                    status = 'processed',
                    processed_at = ?

                WHERE event_id = ?
                """,
                (
                    datetime.utcnow().isoformat(),
                    event_id
                )
            )

            connection.commit()

        return {
            "success": True,
            "message": "Webhook BitPay processado."
        }

    except HTTPException:
        raise

    except Exception:

        logger.exception(
            "Erro ao processar webhook BitPay."
        )

        # Apagar evento não concluído para permitir
        # nova tentativa de entrega pelo BitPay.

        with get_connection() as connection:

            connection.execute(
                """
                DELETE FROM bitpay_webhook_events
                WHERE event_id = ?
                  AND status = 'processing'
                """,
                (event_id,)
            )

            connection.commit()

        raise HTTPException(
            status_code=500,
            detail="Erro ao processar notificação BitPay."
        )

from password_reset import router as password_reset_router
app.include_router(password_reset_router)

from artist_portal import router as artist_portal_router, init_artist_portal_schema
app.include_router(artist_portal_router)

from africa_promotions import router as africa_promotions_router, init_africa_promo_schema
app.include_router(africa_promotions_router)

# ============================================================
# VIDEO AI — ROTAS AUTENTICADAS
# ============================================================
from video_api import router as video_ai_router, configure_video_router

configure_video_router(get_current_user)
app.include_router(video_ai_router)

#=============================================================
# FRONTEND
#=============================================================
if not FRONTEND_DIR.exists():
    raise RuntimeError(
        f"Pasta frontend não encontrada: {FRONTEND_DIR}"
    )
app.mount(
    "/",
    StaticFiles(
        directory=str(FRONTEND_DIR),
        html=True
    ),
    name="frontend"
)
# ============================================================
# LIMPEZA AUTOMÁTICA DE NOTIFICAÇÕES ANTIGAS
# ============================================================
NOTIFICATION_RETENTION_DAYS = 30
NOTIFICATION_CLEANUP_INTERVAL_SECONDS = 24 * 60 * 60
LEGAL_REVIEW_CLEANUP_INTERVAL_SECONDS = 5 * 60
_notification_cleanup_task = None
_paddle_webhook_recovery_task = None
_legal_review_cleanup_task = None


def cleanup_old_notifications():
    """Remove notificações com mais de 30 dias, sem tocar noutros dados."""
    cutoff = (datetime.utcnow() - timedelta(days=NOTIFICATION_RETENTION_DAYS)).isoformat()
    with get_connection() as connection:
        result = connection.execute(
            "DELETE FROM user_notifications WHERE created_at < ?",
            (cutoff,)
        )
        deleted_count = result.rowcount
    if deleted_count:
        logger.info("Limpeza automática: %s notificações antigas removidas.", deleted_count)
    return deleted_count


async def notification_cleanup_loop():
    while True:
        try:
            cleanup_old_notifications()
        except Exception:
            logger.exception("Falha na limpeza automática de notificações antigas.")
        await asyncio.sleep(NOTIFICATION_CLEANUP_INTERVAL_SECONDS)


async def legal_review_cleanup_loop():
    """Purge expired B2B legal research every five minutes, independently of API traffic."""
    while True:
        try:
            deleted = await asyncio.to_thread(purge_expired_legal_reviews, get_connection)
            if deleted:
                logger.info("Revisões legais expiradas removidas: %s", deleted)
        except Exception:
            logger.exception("Falha na limpeza periódica das revisões legais.")
        await asyncio.sleep(LEGAL_REVIEW_CLEANUP_INTERVAL_SECONDS)


async def paddle_webhook_recovery_loop():
    """Recover persisted webhook jobs interrupted by a process restart."""
    while True:
        try:
            cutoff = (datetime.utcnow() - timedelta(minutes=2)).isoformat()
            now_text = datetime.utcnow().isoformat()
            pending_events = []
            with get_connection() as connection:
                cursor = connection.cursor()
                rows = cursor.execute("""
                    SELECT event_id, payload_json
                    FROM paddle_webhook_events
                    WHERE processing_status IN ('processing', 'failed')
                      AND attempt_count < 5
                      AND received_at < ?
                    ORDER BY received_at ASC
                    LIMIT 20
                    FOR UPDATE SKIP LOCKED
                """, (cutoff,)).fetchall()
                for row in rows:
                    cursor.execute("""
                        UPDATE paddle_webhook_events
                        SET processing_status = 'processing',
                            attempt_count = attempt_count + 1,
                            received_at = ?,
                            processed_at = NULL,
                            error_message = NULL
                        WHERE event_id = ?
                    """, (now_text, row["event_id"]))
                    pending_events.append(row["payload_json"])

            for payload in pending_events:
                try:
                    event = parse_paddle_event(payload.encode("utf-8"))
                    await asyncio.to_thread(_process_paddle_event, event)
                except Exception:
                    logger.exception("Falha ao recuperar evento Paddle pendente.")

        except Exception:
            logger.exception("Falha no ciclo de recuperação de webhooks Paddle.")

        await asyncio.sleep(60)




# ============================================================
# INICIALIZAÇÃO
# ============================================================
@app.on_event("startup")
async def startup_event():
    global _notification_cleanup_task, _paddle_webhook_recovery_task, _legal_review_cleanup_task

    init_database()
    init_sales_agent_schema(get_connection)
    ensure_video_ai_schema()
    add_cover_column()
    add_public_column()
    create_indexes()
    initialize_default_plans()
    migrate_international_billing()
    ensure_paddle_fx_schema(get_connection)
    ensure_bitpay_webhook_table()
    init_artist_portal_schema()
    init_africa_promo_schema()
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS site_analytics_events (
                id BIGSERIAL PRIMARY KEY,
                visitor_id TEXT NOT NULL,
                event_type TEXT NOT NULL CHECK (event_type IN ('page_view', 'play_start')),
                source TEXT NOT NULL CHECK (source IN ('hub', 'app')),
                page TEXT NOT NULL,
                song_id BIGINT,
                created_at TEXT NOT NULL,
                user_id BIGINT,
                country_code TEXT,
                region_name TEXT,
                city_name TEXT
            )
        """)
        connection.execute("ALTER TABLE site_analytics_events ADD COLUMN IF NOT EXISTS user_id BIGINT")
        connection.execute("ALTER TABLE site_analytics_events ADD COLUMN IF NOT EXISTS country_code TEXT")
        connection.execute("ALTER TABLE site_analytics_events ADD COLUMN IF NOT EXISTS region_name TEXT")
        connection.execute("ALTER TABLE site_analytics_events ADD COLUMN IF NOT EXISTS city_name TEXT")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_site_analytics_created ON site_analytics_events(created_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_site_analytics_visitor ON site_analytics_events(visitor_id, created_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_site_analytics_song ON site_analytics_events(song_id, event_type, created_at)")

    # Limpa já no arranque e continua a verificar uma vez por dia.
    cleanup_old_notifications()
    _notification_cleanup_task = asyncio.create_task(notification_cleanup_loop())
    _paddle_webhook_recovery_task = asyncio.create_task(paddle_webhook_recovery_loop())
    _legal_review_cleanup_task = asyncio.create_task(legal_review_cleanup_loop())

    print()
    print("=" * 60)
    print("StudioMusic.AI")
    print("=" * 60)
    print(
        "Servidor: http://127.0.0.1:8000"
    )
    print(
        "Health:   http://127.0.0.1:8000/api/health"
    )
    print(
        "Mureka:  " + ("configurada" if MUREKA_API_KEY else "não configurada")
    )
    print(
        "BitPay:   " + BITPAY_ENV.upper()
    )
    print("=" * 60)


@app.on_event("shutdown")
async def shutdown_notification_cleanup():
    global _notification_cleanup_task, _paddle_webhook_recovery_task, _legal_review_cleanup_task
    if _legal_review_cleanup_task is not None:
        _legal_review_cleanup_task.cancel()
        try:
            await _legal_review_cleanup_task
        except asyncio.CancelledError:
            pass
        _legal_review_cleanup_task = None
    if _notification_cleanup_task is not None:
        _notification_cleanup_task.cancel()
        try:
            await _notification_cleanup_task
        except asyncio.CancelledError:
            pass
        _notification_cleanup_task = None
    if _paddle_webhook_recovery_task is not None:
        _paddle_webhook_recovery_task.cancel()
        try:
            await _paddle_webhook_recovery_task
        except asyncio.CancelledError:
            pass
        _paddle_webhook_recovery_task = None


