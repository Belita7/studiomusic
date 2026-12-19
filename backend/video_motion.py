"""Provider boundary for real image-to-video animation.

The Render API remains the orchestrator. Heavy open models run on a separate
GPU worker; this module transfers one private image and returns a real MP4.
No provider is enabled unless explicitly configured.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import requests

logger = logging.getLogger("studiomusic.video.motion")

MAX_PROMPT_CHARS = 1200
MAX_IMAGE_BYTES = 20 * 1024 * 1024
ALLOWED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_DURATIONS = {4, 6, 8}


class MotionError(RuntimeError):
    """A safe, user-displayable motion generation failure."""


class MotionNotConfigured(MotionError):
    """No real animation provider is configured."""


@dataclass(frozen=True)
class MotionRequest:
    image_path: Path
    prompt: str
    output_path: Path
    duration_seconds: int = 6
    aspect_ratio: str = "16:9"
    model: str = "ltx-2.5"


@dataclass(frozen=True)
class MotionResult:
    output_path: Path
    provider: str
    model: str
    is_real_animation: bool = True


class MotionProvider(Protocol):
    name: str

    def generate(self, request: MotionRequest) -> MotionResult:
        """Generate an MP4 from one input image and a motion instruction."""


def _validate_request(request: MotionRequest) -> None:
    image = Path(request.image_path)
    prompt = (request.prompt or "").strip()
    if not image.is_file():
        raise MotionError("A imagem de origem da animação não foi encontrada.")
    if image.suffix.lower() not in ALLOWED_IMAGE_SUFFIXES:
        raise MotionError("Formato de imagem não suportado para animação por IA.")
    if image.stat().st_size <= 0 or image.stat().st_size > MAX_IMAGE_BYTES:
        raise MotionError("A imagem para animação deve ter entre 1 byte e 20 MB.")
    if not prompt:
        raise MotionError("Escreve uma instrução de movimento antes de gerar.")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise MotionError(f"A instrução de movimento não pode exceder {MAX_PROMPT_CHARS} caracteres.")
    if request.duration_seconds not in ALLOWED_DURATIONS:
        raise MotionError("A duração do clip de animação deve ser 4, 6 ou 8 segundos.")
    if request.aspect_ratio not in {"16:9", "9:16"}:
        raise MotionError("Formato de vídeo não suportado. Usa 16:9 ou 9:16.")


class HttpGpuWorker:
    """Adapter for our separately hosted Python/GPU inference worker.

    Contract:
      POST {MOTION_WORKER_URL}/v1/image-to-video
      multipart: image, prompt, duration_seconds, aspect_ratio, model
      response: video/mp4 bytes

    The worker hosts the selected open model (for example LTX-2.5 or Wan).
    The API server never downloads model weights or attempts GPU inference.
    """

    name = "open_model_gpu_worker"

    def __init__(self, base_url: str, token: str, timeout_seconds: int = 900):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout_seconds = max(60, min(int(timeout_seconds), 1800))

    def generate(self, request: MotionRequest) -> MotionResult:
        _validate_request(request)
        if not self.base_url.startswith("https://"):
            raise MotionNotConfigured("O endereço do motor GPU deve usar HTTPS.")
        if not self.token:
            raise MotionNotConfigured("MOTION_WORKER_TOKEN não está configurado.")

        output = Path(request.output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "video/mp4"}
        form = {
            "prompt": request.prompt.strip(),
            "duration_seconds": str(request.duration_seconds),
            "aspect_ratio": request.aspect_ratio,
            "model": request.model,
        }
        try:
            with Path(request.image_path).open("rb") as image_file:
                response = requests.post(
                    f"{self.base_url}/v1/image-to-video",
                    headers=headers,
                    data=form,
                    files={"image": (Path(request.image_path).name, image_file, "application/octet-stream")},
                    stream=True,
                    timeout=(15, self.timeout_seconds),
                )
            if response.status_code >= 400:
                detail = (response.text or "")[:300]
                logger.warning("Motion worker returned HTTP %s: %s", response.status_code, detail)
                raise MotionError("O motor de animação por IA não conseguiu gerar este clip.")
            content_type = response.headers.get("Content-Type", "").lower()
            if "video/mp4" not in content_type and "application/octet-stream" not in content_type:
                raise MotionError("O motor de animação devolveu um formato inesperado; era esperado MP4.")
            total = 0
            with output.open("wb") as target:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > 512 * 1024 * 1024:
                        raise MotionError("O clip gerado excede o limite de 512 MB.")
                    target.write(chunk)
            if total < 1024 or not output.is_file():
                raise MotionError("O motor de animação devolveu um vídeo vazio ou inválido.")
        except requests.Timeout as exc:
            output.unlink(missing_ok=True)
            raise MotionError("A animação demorou demasiado tempo. Tenta novamente mais tarde.") from exc
        except requests.RequestException as exc:
            output.unlink(missing_ok=True)
            logger.warning("Motion worker connection failed: %s", str(exc)[:300])
            raise MotionError("Não foi possível contactar o motor de animação por IA.") from exc
        except Exception:
            output.unlink(missing_ok=True)
            raise
        finally:
            if "response" in locals():
                response.close()

        return MotionResult(
            output_path=output,
            provider=self.name,
            model=request.model,
            is_real_animation=True,
        )


def get_motion_provider() -> MotionProvider:
    """Resolve the configured provider. Safe default is disabled."""
    provider = os.getenv("MOTION_PROVIDER", "disabled").strip().lower()
    if provider in {"", "disabled", "none"}:
        raise MotionNotConfigured(
            "A animação real por IA ainda não está activada. Este vídeo não será apresentado como animado por IA."
        )
    if provider == "http_worker":
        return HttpGpuWorker(
            base_url=os.getenv("MOTION_WORKER_URL", "").strip(),
            token=os.getenv("MOTION_WORKER_TOKEN", "").strip(),
            timeout_seconds=int(os.getenv("MOTION_WORKER_TIMEOUT_SECONDS", "900")),
        )
    if provider == "veo":
        raise MotionNotConfigured(
            "O adaptador Veo ainda não foi instalado. Nenhuma chamada paga foi efectuada."
        )
    raise MotionNotConfigured(f"MOTION_PROVIDER desconhecido: {provider}.")
