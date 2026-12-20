"""Free, local video assembly engine for StudioMusic.AI.

This module uses the system FFmpeg binary only. It does not call paid APIs.
It creates a slideshow-style music video from user-provided images and preserves
the supplied audio track. Persistent storage and authenticated API routes are
wired in a later integration step.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Iterable


class VideoEngineError(RuntimeError):
    """Raised when video rendering cannot be completed safely."""


MAX_IMAGES = 30
MAX_AUDIO_SECONDS = 300
ALLOWED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".webm"}


def ffmpeg_binary() -> str:
    binary = shutil.which("ffmpeg")
    if not binary:
        raise VideoEngineError(
            "FFmpeg não está instalado no servidor. A montagem de vídeo está indisponível."
        )
    return binary


def probe_duration(media_path: str | Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise VideoEngineError("FFprobe não está instalado no servidor.")
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(media_path)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        duration = float(result.stdout.strip())
    except (OSError, subprocess.SubprocessError, TypeError, ValueError) as exc:
        raise VideoEngineError("Não foi possível determinar a duração do áudio.") from exc
    if duration <= 0 or duration > MAX_AUDIO_SECONDS:
        raise VideoEngineError("A música deve ter duração entre 1 segundo e 5 minutos.")
    return duration


def validate_inputs(images: Iterable[str | Path], audio_path: str | Path) -> list[Path]:
    image_paths = [Path(item).resolve() for item in images]
    audio = Path(audio_path).resolve()
    if not 1 <= len(image_paths) <= MAX_IMAGES:
        raise VideoEngineError(f"Adicione entre 1 e {MAX_IMAGES} imagens.")
    if audio.suffix.lower() not in ALLOWED_AUDIO_SUFFIXES or not audio.is_file():
        raise VideoEngineError("O ficheiro de áudio não é válido.")
    for image in image_paths:
        if image.suffix.lower() not in ALLOWED_IMAGE_SUFFIXES or not image.is_file():
            raise VideoEngineError("Um dos ficheiros de imagem não é válido.")
    return image_paths


def render_music_video(
    images: Iterable[str | Path],
    audio_path: str | Path,
    output_path: str | Path,
    *,
    resolution: str = "720p",
    style: str = "cinematic",
    voice_tracks: Iterable[tuple[int, str | Path]] | None = None,
    audio_start_seconds: float = 0,
    audio_duration_seconds: float | None = None,
) -> Path:
    """Render a simple animated image sequence with the original audio.

    Inputs must already be stored in a private per-job directory. Callers are
    responsible for authentication, quotas, upload limits and cleanup.
    """
    image_paths = validate_inputs(images, audio_path)
    audio = Path(audio_path).resolve()
    output = Path(output_path).resolve()
    if resolution not in {"720p", "1080p"}:
        raise VideoEngineError("Resolução não suportada.")
    if style not in {"cinematic", "depth3d", "promo", "story"}:
        raise VideoEngineError("Estilo de animação não suportado.")

    source_duration = probe_duration(audio)
    if audio_start_seconds < 0 or audio_start_seconds >= source_duration:
        raise VideoEngineError("O início do trecho está fora da duração da música.")
    duration = float(audio_duration_seconds) if audio_duration_seconds is not None else source_duration - audio_start_seconds
    if duration <= 0 or audio_start_seconds + duration > source_duration + 0.05:
        raise VideoEngineError("O trecho seleccionado ultrapassa a duração da música.")
    width, height = (1280, 720) if resolution == "720p" else (1920, 1080)
    segment_duration = duration / len(image_paths)
    fps = 25
    frames_per_image = max(1, round(segment_duration * fps))
    filters = []
    inputs = []
    for index, image in enumerate(image_paths):
        # Feed exactly one still frame to zoompan. At the default 25 fps,
        # using a segment-length input here multiplies the intended output.
        inputs.extend(["-loop", "1", "-framerate", "1", "-t", "1", "-i", str(image)])
        # Make motion accumulate across every output frame. The previous
        # increments were too subtle, especially on short scenes and 720p.
        # "on" is the zoompan output-frame counter (0..d-1).
        progress = f"on/{max(frames_per_image - 1, 1)}"
        if style == "depth3d":
            zoom = f"1+0.28*on/{max(frames_per_image - 1, 1)}"
            pan_x = f"(iw-iw/zoom)*{progress}" if index % 2 == 0 else f"(iw-iw/zoom)*(1-{progress})"
            pan_y = f"(ih-ih/zoom)*(1-{progress})"
        elif style == "promo":
            zoom = f"1+0.16*on/{max(frames_per_image - 1, 1)}"
            pan_x = f"(iw-iw/zoom)*(0.25+0.5*{progress})"
            pan_y = f"(ih-ih/zoom)*0.5"
        elif style == "story":
            zoom = f"1+0.22*on/{max(frames_per_image - 1, 1)}"
            # Alternate left-to-right and right-to-left camera movement.
            pan_x = f"(iw-iw/zoom)*{progress}" if index % 2 == 0 else f"(iw-iw/zoom)*(1-{progress})"
            pan_y = f"(ih-ih/zoom)*0.5"
        else:
            zoom = f"1+0.20*on/{max(frames_per_image - 1, 1)}"
            pan_x = f"(iw-iw/zoom)*(0.15+0.7*{progress})"
            pan_y = f"(ih-ih/zoom)*(0.35+0.3*{progress})"
        filters.append(
            f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},zoompan=z='{zoom}':d={frames_per_image}:"
            f"x='{pan_x}':y='{pan_y}':s={width}x{height}:fps={fps},"
            f"setsar=1,trim=duration={segment_duration:.4f},setpts=PTS-STARTPTS[v{index}]"
        )
    concat_inputs = "".join(f"[v{i}]" for i in range(len(image_paths)))
    filters.append(f"{concat_inputs}concat=n={len(image_paths)}:v=1:a=0,format=yuv420p[vout]")
    voice_items = list(voice_tracks or [])
    if voice_items:
        audio_labels = ["[music]"]
        filters.append(f"[{len(image_paths)}:a]volume=0.38[music]")
        for offset, (scene_index, voice_path) in enumerate(voice_items, start=1):
            if type(scene_index) is not int or scene_index < 0 or scene_index >= len(image_paths): raise VideoEngineError("Uma gravação de voz está associada a uma cena inválida.")
            voice_path = Path(voice_path).resolve()
            if not voice_path.is_file() or voice_path.suffix.lower() not in ALLOWED_AUDIO_SUFFIXES: raise VideoEngineError("Uma gravação de voz não é válida.")
            delay_ms = round(scene_index * segment_duration * 1000)
            label = f"voice{offset}"
            filters.append(f"[{len(image_paths)+offset}:a]adelay={delay_ms}|{delay_ms},volume=1.0[{label}]")
            audio_labels.append(f"[{label}]")
        filters.append("".join(audio_labels) + f"amix=inputs={len(audio_labels)}:duration=first:dropout_transition=2[aout]")
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg_binary(), "-y", *inputs, "-ss", f"{audio_start_seconds:.4f}", "-t", f"{duration:.4f}", "-i", str(audio),
        *[arg for _, voice_path in voice_items for arg in ("-i", str(Path(voice_path).resolve()))],
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", ("[aout]" if voice_items else f"{len(image_paths)}:a:0"),
        "-t", f"{duration:.4f}", "-r", str(fps),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        str(output),
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired as exc:
        raise VideoEngineError("A montagem excedeu o tempo máximo de processamento.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "")[-1200:]
        raise VideoEngineError(f"FFmpeg não conseguiu montar o vídeo: {detail}") from exc
    if not output.is_file() or output.stat().st_size == 0:
        raise VideoEngineError("O vídeo não foi criado.")
    return output
