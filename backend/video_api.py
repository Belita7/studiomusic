"""Authenticated Video AI API: private uploads, quotas, rendering and downloads."""
from __future__ import annotations

import io
import json
import base64
import wave
import logging
import math
import mimetypes
import tempfile
import uuid
import threading
import time
import os
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from database import get_connection, get_user_subscription, get_plan_by_code
from video_engine import render_music_video, probe_duration, VideoEngineError
from video_storage import (
    upload_stream, upload_file, download_file, create_download_url,
    delete_object, is_configured, VideoStorageError,
)

logger = logging.getLogger("studiomusic.video")
_worker_lock = threading.Lock()
_worker_started = False
router = APIRouter(prefix="/api/video", tags=["Video AI"])

RETENTION_DAYS = {"free": 3, "starter": 7, "basic": 15, "premium": 30, "admin": 90}

PLAN_LIMITS = {
    "free": {"videos": 2, "seconds": 60, "max_duration": 30, "resolution": "720p"},
    "starter": {"videos": 4, "seconds": 240, "max_duration": 60, "resolution": "720p"},
    "basic": {"videos": 8, "seconds": 960, "max_duration": 120, "resolution": "720p"},
    "premium": {"videos": 16, "seconds": 2880, "max_duration": 180, "resolution": "1080p"},
}
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_AUDIO_BYTES = 30 * 1024 * 1024
IMAGE_TYPES = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
}
AUDIO_TYPES = {
    "audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav",
    "audio/x-wav": ".wav", "audio/mp4": ".m4a", "audio/aac": ".aac",
    "audio/ogg": ".ogg", "application/ogg": ".ogg", "audio/webm": ".webm",
}


class ProjectCreate(BaseModel):
    title: str = Field(default="Novo vídeo", min_length=1, max_length=120)


class GenerateRequest(BaseModel):
    resolution: str = Field(default="720p", pattern="^(720p|1080p)$")
    style: str = Field(default="cinematic", pattern="^(cinematic|depth3d|promo|story)$")
    story_prompt: str = Field(default="", max_length=1200)
    story_script: dict | None = None
    scene_image_indices: list[int] | None = None
    audio_start_seconds: float = Field(default=0, ge=0, le=300)
    audio_duration_seconds: float | None = Field(default=None, gt=0, le=300)


class StoryboardRequest(BaseModel):
    story_prompt: str = Field(min_length=20, max_length=1200)


class SceneTTSRequest(BaseModel):
    narration: str = Field(default="", max_length=1800)
    dialogue: str = Field(default="", max_length=1800)
    narrator_voice: str = Field(default="Kore", max_length=40)
    character_voice: str = Field(default="Puck", max_length=40)
    style: str = Field(default="natural, clear Portuguese narration", max_length=240)


FREE_GEMINI_MODELS = {
    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite", "gemini-3.8-flash",
    "gemini-4-hydrogen",
}

FREE_GEMINI_TTS_MODELS = {"gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"}
FREE_GEMINI_TTS_VOICES = {"Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe", "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi", "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat"}


def _generate_storyboard(prompt: str):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_STORY_MODEL", "gemini-3.5-flash-lite").strip()
    if not api_key:
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY não está configurada no Render.")
    if model not in FREE_GEMINI_MODELS:
        raise HTTPException(status_code=503, detail="O modelo configurado não está na lista permitida de modelos Gemini com nível gratuito. Nenhum modelo pago será utilizado.")
    instruction = (
        "Cria um roteiro audiovisual em português para um videoclip musical. "
        "Devolve APENAS JSON válido com as chaves title, logline, characters e scenes. "
        "characters é uma lista de objectos com name, description, role e appearance (traços visuais fixos). "
        "scenes é uma lista de 4 a 8 objectos com number, setting, visual_action, narration, dialogue, "
        "image_prompt e camera_direction. image_prompt deve ser uma descrição visual completa e autónoma "
        "para criar uma imagem estática da cena, incluindo personagens, roupa, ambiente, iluminação, "
        "composição e estilo cinematográfico. Mantém rigorosamente a aparência dos personagens entre cenas. "
        "camera_direction descreve o enquadramento. "
        "Usa narração e diálogos curtos, coerência narrativa e cenas filmáveis. "
        "Não inventes que foram criadas imagens ou personagens reais; estás apenas a escrever prompts visuais. Ideia: " + prompt
    )
    body = json.dumps({
        "contents": [{"parts": [{"text": instruction}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"}
    }).encode("utf-8")
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=body, headers={"Content-Type": "application/json", "x-goog-api-key": api_key}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))
        raw = result["candidates"][0]["content"]["parts"][0]["text"]
        script = json.loads(raw)
        if not isinstance(script.get("scenes"), list) or not script["scenes"]:
            raise ValueError("O roteiro não contém cenas.")
        return script
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        if exc.code == 429:
            raise HTTPException(status_code=429, detail="A quota gratuita do Gemini foi atingida. Tenta novamente mais tarde; não será activado um modelo pago.")
        if exc.code in (403, 404):
            raise HTTPException(status_code=503, detail="O projecto Google não tem acesso gratuito a este modelo ou o modelo não está disponível. Verifica a elegibilidade no AI Studio; não será activada facturação.")
        logger.warning("Gemini storyboard HTTP %s: %s", exc.code, detail)
        raise HTTPException(status_code=502, detail="O Gemini não conseguiu criar o roteiro.")
    except (urllib.error.URLError, TimeoutError):
        raise HTTPException(status_code=502, detail="Não foi possível contactar o Gemini.")
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=502, detail="O Gemini devolveu um roteiro num formato inválido.")


def _plan_for(user):
    if bool(user.get("is_admin", 0)):
        return "admin", {"videos": None, "seconds": None, "max_duration": 300, "resolution": "1080p"}
    subscription = get_user_subscription(int(user["id"]))
    code = str((subscription or {}).get("plan_code") or "free").strip().lower()
    if code not in PLAN_LIMITS:
        code = "free"
    return code, PLAN_LIMITS[code]


def _owned_project(user_id: int, project_id: int):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM video_projects WHERE id = ? AND user_id = ? AND status <> 'deleted'",
            (project_id, user_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Projecto de vídeo não encontrado.")
    return dict(row)


def _usage(user_id: int):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT videos_used, seconds_used FROM video_monthly_usage WHERE user_id = ? AND usage_month = ?",
            (user_id, date.today().replace(day=1).isoformat()),
        ).fetchone()
    return dict(row) if row else {"videos_used": 0, "seconds_used": 0}


@router.get("/limits")
def video_limits(user=Depends(lambda: None)):
    # Replaced by configure_video_router() with the application's real auth dependency.
    raise HTTPException(status_code=500, detail="Autenticação do Video AI não configurada.")


def configure_video_router(auth_dependency):
    """Bind the application's established JWT dependency without duplicating auth logic."""
    global _auth_dependency
    _auth_dependency = auth_dependency
    router.routes.clear()
    _start_video_worker()

    @router.post("/storyboard")
    def create_storyboard(data: StoryboardRequest, user=Depends(_auth_dependency)):
        script = _generate_storyboard(data.story_prompt.strip())
        return {"success": True, "model": os.getenv("GEMINI_STORY_MODEL", "gemini-3.5-flash-lite"), "script": script}

    @router.get("/limits")
    def limits(user=Depends(_auth_dependency)):
        code, limits = _plan_for(user)
        used = _usage(int(user["id"]))
        return {
            "success": True, "plan": code, "limits": limits,
            "usage": used,
            "remaining": {
                "videos": None if limits["videos"] is None else max(0, limits["videos"] - used["videos_used"]),
                "seconds": None if limits["seconds"] is None else max(0, limits["seconds"] - used["seconds_used"]),
            },
            "storage_configured": is_configured(),
        }

    @router.post("/projects")
    def create_project(data: ProjectCreate, user=Depends(_auth_dependency)):
        plan_code, _ = _plan_for(user)
        retention_days = RETENTION_DAYS.get(plan_code, 3)
        with get_connection() as conn:
            row = conn.execute(
                """INSERT INTO video_projects
                   (user_id, title, status, retention_days, expires_at)
                   VALUES (?, ?, 'draft', ?, NULL)
                   RETURNING id AS project_id""",
                (int(user["id"]), data.title.strip(), retention_days),
            ).fetchone()
            conn.commit()
        if row is None:
            raise HTTPException(status_code=500, detail="Não foi possível confirmar a criação do projecto.")
        return {"success": True, "project_id": int(row["project_id"]), "status": "draft"}

    @router.post("/projects/{project_id}/images")
    async def upload_image(project_id: int, file: UploadFile = File(...), user=Depends(_auth_dependency)):
        project = _owned_project(int(user["id"]), project_id)
        if project["status"] in {"queued", "processing", "completed"}:
            raise HTTPException(status_code=409, detail="Este projecto já foi enviado para geração.")
        mime = (file.content_type or "").lower()
        suffix = IMAGE_TYPES.get(mime)
        if not suffix:
            suffix = Path(file.filename or "").suffix.lower()
            if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
                raise HTTPException(status_code=415, detail="Formato de imagem não suportado.")
            suffix = ".jpg" if suffix == ".jpeg" else suffix
        data = await file.read(MAX_IMAGE_BYTES + 1)
        await file.close()
        if not data or len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Cada imagem deve ter no máximo 12 MB.")
        with get_connection() as conn:
            current = conn.execute(
                "SELECT image_object_keys FROM video_projects WHERE id = ? AND user_id = ?",
                (project_id, int(user["id"])),
            ).fetchone()
        keys = current["image_object_keys"] or []
        if isinstance(keys, str):
            keys = json.loads(keys)
        if len(keys) >= 30:
            raise HTTPException(status_code=400, detail="O limite é de 30 imagens por vídeo.")
        key = f"users/{int(user['id'])}/video/{project_id}/images/{uuid.uuid4().hex}{suffix}"
        try:
            upload_stream(io.BytesIO(data), key, mime or mimetypes.guess_type("image"+suffix)[0] or "application/octet-stream")
        except VideoStorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        keys.append(key)
        with get_connection() as conn:
            conn.execute(
                "UPDATE video_projects SET image_object_keys = ?::jsonb, expires_at = COALESCE(expires_at, NOW() + (retention_days * INTERVAL '1 day')), updated_at = NOW() WHERE id = ? AND user_id = ?",
                (json.dumps(keys), project_id, int(user["id"])),
            )
            conn.commit()
        return {"success": True, "image_count": len(keys)}

    @router.post("/projects/{project_id}/audio")
    async def upload_audio(project_id: int, file: UploadFile = File(...), user=Depends(_auth_dependency)):
        project = _owned_project(int(user["id"]), project_id)
        if project["status"] in {"queued", "processing", "completed"}:
            raise HTTPException(status_code=409, detail="Este projecto já foi enviado para geração.")
        mime = (file.content_type or "").lower()
        suffix = AUDIO_TYPES.get(mime)
        if not suffix:
            suffix = Path(file.filename or "").suffix.lower()
            if suffix not in {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".webm"}:
                raise HTTPException(status_code=415, detail="Formato de áudio não suportado.")
        data = await file.read(MAX_AUDIO_BYTES + 1)
        await file.close()
        if not data or len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="A música deve ter no máximo 30 MB.")
        key = f"users/{int(user['id'])}/video/{project_id}/audio/{uuid.uuid4().hex}{suffix}"
        try:
            upload_stream(io.BytesIO(data), key, mime or mimetypes.guess_type("audio"+suffix)[0] or "application/octet-stream")
        except VideoStorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        old_key = project.get("audio_object_key")
        with get_connection() as conn:
            conn.execute(
                "UPDATE video_projects SET audio_object_key = ?, expires_at = COALESCE(expires_at, NOW() + (retention_days * INTERVAL '1 day')), updated_at = NOW() WHERE id = ? AND user_id = ?",
                (key, project_id, int(user["id"])),
            )
            conn.commit()
        if old_key:
            try:
                delete_object(old_key)
            except Exception:
                logger.warning("Não foi possível remover o áudio antigo do projecto %s", project_id)
        return {"success": True, "audio_uploaded": True}

    @router.post("/projects/{project_id}/voice/{scene_index}")
    async def upload_scene_voice(project_id: int, scene_index: int, file: UploadFile = File(...), user=Depends(_auth_dependency)):
        project = _owned_project(int(user["id"]), project_id)
        if project["status"] in {"queued", "processing", "completed"}:
            raise HTTPException(status_code=409, detail="Este projecto já foi enviado para geração.")
        if scene_index < 0 or scene_index >= 8: raise HTTPException(status_code=400, detail="O índice da cena deve estar entre 0 e 7.")
        mime = (file.content_type or "").lower(); suffix = AUDIO_TYPES.get(mime)
        if not suffix:
            suffix = Path(file.filename or "").suffix.lower()
            if suffix not in {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".webm"}: raise HTTPException(status_code=415, detail="Formato de voz não suportado.")
        data = await file.read(MAX_AUDIO_BYTES + 1); await file.close()
        if not data or len(data) > MAX_AUDIO_BYTES: raise HTTPException(status_code=413, detail="Cada gravação de voz deve ter no máximo 30 MB.")
        key = f"users/{int(user['id'])}/video/{project_id}/voice/scene-{scene_index}-{uuid.uuid4().hex}{suffix}"
        try: upload_stream(io.BytesIO(data), key, mime or mimetypes.guess_type("voice"+suffix)[0] or "application/octet-stream")
        except VideoStorageError as exc: raise HTTPException(status_code=503, detail=str(exc))
        voice_keys = project.get("scene_voice_keys") or {}
        if isinstance(voice_keys, str): voice_keys = json.loads(voice_keys)
        old_key = voice_keys.get(str(scene_index)); voice_keys[str(scene_index)] = key
        with get_connection() as conn:
            conn.execute("UPDATE video_projects SET scene_voice_keys = ?::jsonb, expires_at = COALESCE(expires_at, NOW() + (retention_days * INTERVAL '1 day')), updated_at = NOW() WHERE id = ? AND user_id = ?", (json.dumps(voice_keys), project_id, int(user["id"])))
            conn.commit()
        if old_key:
            try: delete_object(old_key)
            except Exception: logger.warning("Não foi possível remover a gravação de voz antiga da cena %s", scene_index)
        return {"success": True, "scene_index": scene_index, "voice_uploaded": True}

    @router.get("/tts/status")
    def gemini_tts_status(user=Depends(_auth_dependency)):
        enabled = (os.getenv("GEMINI_TTS_ENABLED", "").strip().lower() == "true" and os.getenv("GEMINI_TTS_FREE_TIER_CONFIRMED", "").strip().lower() == "true" and bool(os.getenv("GEMINI_API_KEY", "").strip()) and os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts").strip() in FREE_GEMINI_TTS_MODELS)
        return {"success": True, "enabled": enabled, "model": "gemini-3.8-flash-lite-tts" if enabled else None}

    @router.post("/projects/{project_id}/tts/{scene_index}")
    def generate_scene_voice(project_id: int, scene_index: int, data: SceneTTSRequest, user=Depends(_auth_dependency)):
        project = _owned_project(int(user["id"]), project_id)
        if project.get("status") in {"queued", "processing", "completed"}: raise HTTPException(status_code=409, detail="Este projecto já foi enviado para geração.")
        if scene_index < 0 or scene_index >= 8: raise HTTPException(status_code=400, detail="Índice de cena inválido.")
        narration, dialogue = data.narration.strip(), data.dialogue.strip()
        if not narration and not dialogue: raise HTTPException(status_code=400, detail="Escreve uma narração ou diálogo antes de gerar a voz.")
        if data.narrator_voice not in FREE_GEMINI_TTS_VOICES or data.character_voice not in FREE_GEMINI_TTS_VOICES: raise HTTPException(status_code=400, detail="Voz seleccionada inválida.")
        if not (os.getenv("GEMINI_TTS_ENABLED", "").strip().lower() == "true" and os.getenv("GEMINI_TTS_FREE_TIER_CONFIRMED", "").strip().lower() == "true"): raise HTTPException(status_code=503, detail="A geração automática está protegida e ainda não foi activada. Confirma primeiro a quota Gemini TTS gratuita no Google AI Studio; não foi feita nenhuma chamada nem cobrança.")
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key: raise HTTPException(status_code=503, detail="GEMINI_API_KEY não está configurada.")
        model = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts").strip()
        if model not in FREE_GEMINI_TTS_MODELS: raise HTTPException(status_code=503, detail="Modelo TTS não permitido. Só são aceites os modelos Gemini TTS da lista gratuita.")
        if narration and dialogue:
            parts = [{"text": narration, "speechMetadata": {"speaker": "Narrador", "style": data.style.strip() or "warm, clear narration"}}, {"text": dialogue, "speechMetadata": {"speaker": "Personagem", "style": "natural, expressive character dialogue"}}]
            speech_config = {"multiSpeakerVoiceConfig": {"speakerVoiceConfigs": [{"speaker": "Narrador", "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": data.narrator_voice}}}, {"speaker": "Personagem", "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": data.character_voice}}}]}}
        else:
            parts = [{"text": narration or dialogue, "speechMetadata": {"style": data.style.strip() or "natural, expressive Portuguese speech"}}]
            voice = data.narrator_voice if narration else data.character_voice
            speech_config = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}
        payload = {"contents": [{"role": "user", "parts": parts}], "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": speech_config}}
        request = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", "x-goog-api-key": api_key}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=120) as response: result = json.loads(response.read().decode("utf-8"))
            audio_part = next((part.get("inlineData") for candidate in result.get("candidates", []) for part in candidate.get("content", {}).get("parts", []) if part.get("inlineData", {}).get("data")), None)
            if not audio_part: raise ValueError("Gemini não devolveu áudio.")
            audio_bytes = base64.b64decode(audio_part["data"], validate=True)
            mime = str(audio_part.get("mimeType") or "audio/wav").split(";", 1)[0].lower()
            if mime in {"audio/l16", "audio/pcm"} or not audio_bytes.startswith(b"RIFF"):
                buffer = io.BytesIO()
                with wave.open(buffer, "wb") as wav_file: wav_file.setnchannels(1); wav_file.setsampwidth(2); wav_file.setframerate(24000); wav_file.writeframes(audio_bytes)
                audio_bytes = buffer.getvalue()
            if len(audio_bytes) > MAX_AUDIO_BYTES or not audio_bytes.startswith(b"RIFF"): raise ValueError("Áudio WAV inválido ou demasiado grande.")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:400]
            if exc.code == 429: raise HTTPException(status_code=429, detail="A quota gratuita Gemini TTS foi atingida. Tenta mais tarde; não será usado outro modelo.")
            if exc.code in (403, 404): raise HTTPException(status_code=503, detail="O Google recusou o acesso gratuito ao Gemini TTS neste projecto. Confirma a elegibilidade no AI Studio; não será activado um modelo pago.")
            logger.warning("Gemini TTS HTTP %s: %s", exc.code, detail)
            raise HTTPException(status_code=502, detail="O Gemini TTS não conseguiu gerar a voz.")
        except (urllib.error.URLError, TimeoutError): raise HTTPException(status_code=502, detail="Não foi possível contactar o Gemini TTS.")
        except (KeyError, IndexError, TypeError, ValueError, base64.binascii.Error) as exc:
            logger.warning("Gemini TTS response invalid: %s", str(exc)[:200])
            raise HTTPException(status_code=502, detail="O Gemini TTS devolveu um áudio inválido.")
        user_id = int(user["id"])
        key = f"users/{user_id}/video/{project_id}/voice/scene-{scene_index}-{uuid.uuid4().hex}.wav"
        try: upload_stream(io.BytesIO(audio_bytes), key, "audio/wav")
        except VideoStorageError as exc: raise HTTPException(status_code=503, detail=str(exc))
        voice_keys = project.get("scene_voice_keys") or {}
        if isinstance(voice_keys, str): voice_keys = json.loads(voice_keys)
        old_key = voice_keys.get(str(scene_index)); voice_keys[str(scene_index)] = key
        with get_connection() as conn:
            conn.execute("UPDATE video_projects SET scene_voice_keys = ?::jsonb, expires_at = COALESCE(expires_at, NOW() + (retention_days * INTERVAL '1 day')), updated_at = NOW() WHERE id = ? AND user_id = ?", (json.dumps(voice_keys), project_id, int(user["id"])))
            conn.commit()
        if old_key:
            try: delete_object(old_key)
            except Exception: logger.warning("Não foi possível remover a gravação anterior da cena %s", scene_index)
        return {"success": True, "scene_index": scene_index, "voice_generated": True, "format": "wav"}
    @router.post("/projects/{project_id}/generate", status_code=202)
    def generate(project_id: int, data: GenerateRequest, user=Depends(_auth_dependency)):
        project = _owned_project(int(user["id"]), project_id)
        if project.get("status") in {"queued", "processing", "completed"}:
            raise HTTPException(status_code=409, detail="Este projecto já está em processamento ou concluído.")
        images = project.get("image_object_keys") or []
        if isinstance(images, str):
            images = json.loads(images)
        if not images or not project.get("audio_object_key"):
            raise HTTPException(status_code=400, detail="Carregue pelo menos uma imagem e uma música antes de gerar.")
        story_prompt = (data.story_prompt or "").strip()
        if data.style == "story" and len(story_prompt) < 20:
            raise HTTPException(status_code=400, detail="Na História visual, descreva a ideia da história com pelo menos 20 caracteres.")
        scene_image_indices = []
        if data.style == "story":
            scenes = (data.story_script or {}).get("scenes") or []
            if not scenes:
                raise HTTPException(status_code=400, detail="O roteiro não contém cenas válidas.")
            scene_image_indices = data.scene_image_indices or [i % len(images) for i in range(len(scenes))]
            if len(scene_image_indices) != len(scenes) or any(type(i) is not int or i < 0 or i >= len(images) for i in scene_image_indices):
                raise HTTPException(status_code=400, detail="Associa uma fotografia válida a cada cena do roteiro.")
        code, limits = _plan_for(user)
        if data.resolution == "1080p" and limits["resolution"] != "1080p":
            raise HTTPException(status_code=403, detail="A resolução 1080p está disponível no plano Premium e para administradores.")
        try:
            with tempfile.TemporaryDirectory(prefix="studiomusic-video-check-") as tmp:
                audio_check = Path(tmp) / ("audio" + Path(project["audio_object_key"]).suffix)
                download_file(project["audio_object_key"], audio_check)
                audio_total = float(probe_duration(audio_check))
                duration = math.ceil(audio_total)
        except (VideoEngineError, VideoStorageError) as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        audio_start = float(data.audio_start_seconds or 0)
        if audio_start >= audio_total:
            raise HTTPException(status_code=422, detail="O início do trecho está fora da duração da música.")
        selected_duration = float(data.audio_duration_seconds or min(audio_total - audio_start, limits["max_duration"]))
        if selected_duration <= 0 or audio_start + selected_duration > audio_total + 0.05:
            raise HTTPException(status_code=422, detail="O trecho seleccionado ultrapassa a duração da música.")
        duration = math.ceil(selected_duration)
        if duration > limits["max_duration"]:
            raise HTTPException(status_code=403, detail=f"O teu plano permite vídeos até {limits['max_duration']} segundos. Reduz a duração do trecho.")
        month = date.today().replace(day=1).isoformat()
        if limits["videos"] is not None:
            with get_connection() as conn:
                row = conn.execute(
                    """INSERT INTO video_monthly_usage (user_id, usage_month, videos_used, seconds_used)
                       VALUES (?, ?, 1, ?)
                       ON CONFLICT (user_id, usage_month) DO UPDATE
                       SET videos_used = video_monthly_usage.videos_used + 1,
                           seconds_used = video_monthly_usage.seconds_used + EXCLUDED.seconds_used,
                           updated_at = NOW()
                       WHERE video_monthly_usage.videos_used < ?
                         AND video_monthly_usage.seconds_used + EXCLUDED.seconds_used <= ?
                       RETURNING videos_used""",
                    (int(user["id"]), month, duration, limits["videos"], limits["seconds"]),
                ).fetchone()
                if not row:
                    raise HTTPException(status_code=429, detail="Atingiste o limite mensal de vídeos do teu plano.")
                updated = conn.execute(
                    "UPDATE video_projects SET status = 'queued', resolution = ?, style = ?, story_prompt = ?, story_script = ?::jsonb, scene_image_indices = ?::jsonb, duration_seconds = ?, usage_month = ?::date, quota_charged = TRUE, error_message = NULL, updated_at = NOW() WHERE id = ? AND user_id = ? AND status NOT IN ('queued', 'processing', 'completed', 'deleted') RETURNING id",
                    (data.resolution, data.style, story_prompt, json.dumps({**(data.story_script or {}), "_audio_segment": {"start": audio_start, "duration": selected_duration}}), json.dumps(scene_image_indices), duration, month, project_id, int(user["id"])),
                ).fetchone()
                if not updated:
                    current = conn.execute("SELECT status FROM video_projects WHERE id = ? AND user_id = ?", (project_id, int(user["id"]))).fetchone()
                    current_status = current["status"] if current else "não encontrado"
                    if current_status in {"queued", "processing", "completed"}:
                        conn.execute("UPDATE video_monthly_usage SET videos_used = GREATEST(0, videos_used - 1), seconds_used = GREATEST(0, seconds_used - ?) WHERE user_id = ? AND usage_month = ?::date", (duration, int(user["id"]), month))
                        conn.commit()
                        return {"success": True, "project_id": project_id, "status": current_status, "duration_seconds": duration, "already_submitted": True}
                    logger.error("Video AI: falha ao colocar projecto %s na fila; estado actual=%s", project_id, current_status)
                    raise HTTPException(status_code=409, detail=f"Não foi possível colocar o projecto na fila. Estado actual: {current_status}.")
                conn.commit()
        else:
            with get_connection() as conn:
                updated = conn.execute(
                    "UPDATE video_projects SET status = 'queued', resolution = ?, style = ?, story_prompt = ?, story_script = ?::jsonb, scene_image_indices = ?::jsonb, duration_seconds = ?, usage_month = ?::date, quota_charged = FALSE, error_message = NULL, updated_at = NOW() WHERE id = ? AND user_id = ? AND status NOT IN ('queued', 'processing', 'completed', 'deleted') RETURNING id",
                    (data.resolution, data.style, story_prompt, json.dumps({**(data.story_script or {}), "_audio_segment": {"start": audio_start, "duration": selected_duration}}), json.dumps(scene_image_indices), duration, month, project_id, int(user["id"])),
                ).fetchone()
                if not updated:
                    current = conn.execute("SELECT status FROM video_projects WHERE id = ? AND user_id = ?", (project_id, int(user["id"]))).fetchone()
                    current_status = current["status"] if current else "não encontrado"
                    if current_status in {"queued", "processing", "completed"}:
                        conn.commit()
                        return {"success": True, "project_id": project_id, "status": current_status, "duration_seconds": duration, "already_submitted": True}
                    logger.error("Video AI: falha ao colocar projecto %s na fila; estado actual=%s", project_id, current_status)
                    raise HTTPException(status_code=409, detail=f"Não foi possível colocar o projecto na fila. Estado actual: {current_status}.")
                conn.commit()
        return {"success": True, "project_id": project_id, "status": "queued", "duration_seconds": duration}

    @router.get("/projects/{project_id}/status")
    def status(project_id: int, user=Depends(_auth_dependency)):
        project = _owned_project(int(user["id"]), project_id)
        return {"success": True, "project": _public_project(project)}

    @router.get("/history")
    def history(limit: int = 30, user=Depends(_auth_dependency)):
        limit = max(1, min(limit, 100))
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM video_projects WHERE user_id = ? AND status <> 'deleted' ORDER BY created_at DESC, id DESC LIMIT ?",
                (int(user["id"]), limit),
            ).fetchall()
        return {"success": True, "projects": [_public_project(dict(row)) for row in rows]}

    @router.get("/projects/{project_id}/download")
    def download(project_id: int, user=Depends(_auth_dependency)):
        project = _owned_project(int(user["id"]), project_id)
        expires_at = project.get("expires_at")
        if project.get("files_deleted_at") or (expires_at and expires_at <= datetime.now(timezone.utc)) or not project.get("output_object_key"):
            raise HTTPException(status_code=410, detail="Os ficheiros deste projecto expiraram e foram eliminados.")
        if project["status"] != "completed":
            raise HTTPException(status_code=409, detail="O vídeo ainda não está disponível.")
        try:
            url = create_download_url(project["output_object_key"], 900)
        except VideoStorageError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        return {"success": True, "download_url": url, "expires_in": 900}

    @router.delete("/projects/{project_id}")
    def delete_project(project_id: int, user=Depends(_auth_dependency)):
        project = _owned_project(int(user["id"]), project_id)
        if project.get("status") in {"queued", "processing"}:
            raise HTTPException(status_code=409, detail="Não é possível apagar um vídeo enquanto está a ser gerado.")
        keys = list(project.get("image_object_keys") or [])
        if isinstance(keys, str):
            keys = json.loads(keys)
        voice_keys = project.get("scene_voice_keys") or {}
        if isinstance(voice_keys, str): voice_keys = json.loads(voice_keys)
        keys += list(voice_keys.values())
        keys += [project.get("audio_object_key"), project.get("output_object_key")]
        deletion_failed = False
        for key in dict.fromkeys(key for key in keys if key):
            try:
                delete_object(key)
            except Exception:
                deletion_failed = True
                logger.exception("Falha ao remover objecto do projecto %s", project_id)
        if deletion_failed:
            raise HTTPException(status_code=503, detail="Não foi possível apagar todos os ficheiros. Tenta novamente.")
        with get_connection() as conn:
            conn.execute(
                """UPDATE video_projects
                   SET status = 'deleted', image_object_keys = '[]'::jsonb,
                       audio_object_key = NULL, scene_voice_keys = '{}'::jsonb, output_object_key = NULL,
                       files_deleted_at = COALESCE(files_deleted_at, NOW()),
                       updated_at = NOW()
                   WHERE id = ? AND user_id = ?""",
                (project_id, int(user["id"])),
            )
            conn.commit()
        return {"success": True, "deleted": True}


def _public_project(project):
    keys = project.get("image_object_keys") or []
    if isinstance(keys, str):
        try:
            keys = json.loads(keys)
        except Exception:
            keys = []
    return {
        "id": int(project["id"]), "title": project.get("title"),
        "status": project.get("status"), "image_count": len(keys),
        "has_audio": bool(project.get("audio_object_key")),
        "duration_seconds": project.get("duration_seconds"),
        "resolution": project.get("resolution"), "style": project.get("style"),
        "story_prompt": project.get("story_prompt") or "",
        "story_script": project.get("story_script") or {},
        "voice_scene_count": len(project.get("scene_voice_keys") or {}),
        "error_message": project.get("error_message"),
        "created_at": str(project.get("created_at") or ""),
        "updated_at": str(project.get("updated_at") or ""),
        "expires_at": str(project.get("expires_at") or ""),
        "retention_days": project.get("retention_days"),
        "files_expired": bool(project.get("files_deleted_at")) or bool(project.get("expires_at") and project.get("expires_at") <= datetime.now(timezone.utc)),
        "ready_to_download": project.get("status") == "completed" and bool(project.get("output_object_key")) and not bool(project.get("files_deleted_at")),
    }


def _start_video_worker():
    """Start one polling worker per API process; queued jobs live in PostgreSQL."""
    global _worker_started
    with _worker_lock:
        if _worker_started:
            logger.info("Video AI worker já iniciado neste processo.")
            return
        logger.info("A iniciar Video AI worker persistente.")
        thread = threading.Thread(target=_video_worker_loop, name="video-ai-worker", daemon=True)
        thread.start()
        _worker_started = True
        logger.info("Thread do Video AI worker iniciada.")


def _claim_next_video_job():
    """Recover stale leases and atomically claim one queued job."""
    with get_connection() as conn:
        # A render is capped at five minutes of audio; 30 minutes gives
        # slow Render instances room while recovering jobs after crashes.
        conn.execute(
            """UPDATE video_projects
               SET status = 'queued', updated_at = NOW()
               WHERE status = 'processing'
                 AND updated_at < NOW() - INTERVAL '30 minutes'"""
        )
        row = conn.execute(
            """WITH candidate AS (
                   SELECT id FROM video_projects
                   WHERE status = 'queued'
                   ORDER BY created_at ASC, id ASC
                   FOR UPDATE SKIP LOCKED
                   LIMIT 1
               )
               UPDATE video_projects AS project
               SET status = 'processing', updated_at = NOW()
               FROM candidate
               WHERE project.id = candidate.id
               RETURNING project.*"""
        ).fetchone()
        conn.commit()
    return dict(row) if row else None


def _job_arguments(job):
    """Normalize a PostgreSQL row into the stable renderer argument tuple."""
    images = job.get("image_object_keys") or []
    if isinstance(images, str):
        images = json.loads(images)
    scene_image_indices = job.get("scene_image_indices") or []
    if isinstance(scene_image_indices, str):
        scene_image_indices = json.loads(scene_image_indices)
    scene_voice_keys = job.get("scene_voice_keys") or {}
    if isinstance(scene_voice_keys, str):
        scene_voice_keys = json.loads(scene_voice_keys)
    story_script = job.get("story_script") or {}
    if isinstance(story_script, str):
        story_script = json.loads(story_script)
    audio_segment = story_script.get("_audio_segment", {}) if isinstance(story_script, dict) else {}
    usage_month = job.get("usage_month")
    month = (
        usage_month.isoformat()
        if hasattr(usage_month, "isoformat")
        else str(usage_month or date.today().replace(day=1))
    )
    return (
        int(job["id"]), int(job["user_id"]), images, scene_image_indices, scene_voice_keys,
        job["audio_object_key"], job["resolution"], job["style"],
        int(job["duration_seconds"] or 0), bool(job.get("quota_charged")),
        month, audio_segment,
    )


def _video_worker_loop():
    """Claim durable jobs with SKIP LOCKED and recover abandoned leases."""
    logger.info("Video AI worker entrou no ciclo de procura de trabalhos.")
    while True:
        try:
            job = _claim_next_video_job()
            if job:
                logger.info("Video AI worker aceitou projecto %s.", job.get("id"))
                _render_job(*_job_arguments(job))
            else:
                time.sleep(5)
        except Exception:
            logger.exception("Erro no worker persistente de Video AI")
            time.sleep(10)


def _render_job(project_id, user_id, image_keys, scene_image_indices, scene_voice_keys, audio_key, resolution, style, duration, charged, month, audio_segment=None):
    """Render in a temporary directory; persist only private R2 object keys."""
    logger.info("Projecto %s: início da geração (imagens=%s, estilo=%s, resolução=%s, duração=%ss).", project_id, len(image_keys), style, resolution, duration)
    try:
        with get_connection() as conn:
            conn.execute("UPDATE video_projects SET status = 'processing', updated_at = NOW() WHERE id = ? AND user_id = ?", (project_id, user_id))
            conn.commit()
        with tempfile.TemporaryDirectory(prefix=f"studiomusic-video-{project_id}-") as tmp:
            root = Path(tmp)
            local_images = []
            for index, key in enumerate(image_keys):
                path = root / f"image-{index:02d}{Path(key).suffix.lower()}"
                logger.info("Projecto %s: a descarregar imagem %s/%s.", project_id, index + 1, len(image_keys))
                download_file(key, path)
                local_images.append(path)
            if style == "story" and scene_image_indices:
                if any(type(i) is not int or i < 0 or i >= len(local_images) for i in scene_image_indices):
                    raise VideoEngineError("A associação de fotografias às cenas é inválida.")
                local_images = [local_images[i] for i in scene_image_indices]
            audio_path = root / f"audio{Path(audio_key).suffix.lower()}"
            output_path = root / "video.mp4"
            logger.info("Projecto %s: a descarregar música de fundo.", project_id)
            download_file(audio_key, audio_path)
            local_voice_tracks = []
            for scene_key, voice_key in (scene_voice_keys or {}).items():
                scene_number = int(scene_key)
                if scene_number < 0 or scene_number >= len(local_images): raise VideoEngineError("A gravação de voz está associada a uma cena inválida.")
                voice_path = root / f"voice-{scene_number:02d}{Path(voice_key).suffix.lower()}"
                download_file(voice_key, voice_path)
                local_voice_tracks.append((scene_number, voice_path))
            segment = audio_segment or {}
            logger.info("Projecto %s: a iniciar renderização FFmpeg.", project_id)
            render_music_video(local_images, audio_path, output_path, resolution=resolution, style=style, voice_tracks=local_voice_tracks, audio_start_seconds=float(segment.get("start", 0)), audio_duration_seconds=float(segment.get("duration", duration)))
            logger.info("Projecto %s: FFmpeg terminou; a enviar MP4 para armazenamento.", project_id)
            output_key = f"users/{user_id}/video/{project_id}/output/{uuid.uuid4().hex}.mp4"
            upload_file(output_path, output_key, "video/mp4")
        with get_connection() as conn:
            conn.execute(
                "UPDATE video_projects SET status = 'completed', output_object_key = ?, error_message = NULL, expires_at = NOW() + (retention_days * INTERVAL '1 day'), updated_at = NOW() WHERE id = ? AND user_id = ?",
                (output_key, project_id, user_id),
            )
            conn.commit()
        logger.info("Projecto %s: geração concluída com sucesso.", project_id)
    except Exception as exc:
        logger.exception("Falha na geração do vídeo %s", project_id)
        with get_connection() as conn:
            conn.execute(
                "UPDATE video_projects SET status = 'failed', error_message = ?, updated_at = NOW() WHERE id = ? AND user_id = ?",
                (str(exc)[:500], project_id, user_id),
            )
            conn.commit()
        if charged:
            with get_connection() as conn:
                conn.execute(
                    """UPDATE video_monthly_usage
                       SET videos_used = GREATEST(0, videos_used - 1),
                           seconds_used = GREATEST(0, seconds_used - ?), updated_at = NOW()
                       WHERE user_id = ? AND usage_month = ?""",
                    (duration, user_id, month),
                )
                conn.commit()
