"""Strict, testable CORS origin configuration for StudioMusic.AI."""
from urllib.parse import urlsplit

FRONTEND_ORIGIN = "https://studiomusic-r63.pages.dev"
CUSTOM_FRONTEND_ORIGINS = (
    "https://studiomusic.stream",
    "https://www.studiomusic.stream",
)
_FRONTEND_HOST = "studiomusic-r63.pages.dev"


def _parse_origins(value: str) -> list[str]:
    return [
        origin.strip().rstrip("/")
        for origin in (value or "").split(",")
        if origin.strip()
    ]


def _is_project_preview(origin: str) -> bool:
    try:
        hostname = (urlsplit(origin).hostname or "").lower()
    except ValueError:
        return False
    return (
        hostname.endswith(".studiomusic-r63.pages.dev")
        and hostname != _FRONTEND_HOST
    )


def build_cors_allowed_origins(
    app_env: str,
    allowed_origins: str = "",
    preview_origins: str = "",
) -> list[str]:
    """Build exact CORS origins and reject unsafe production configuration."""
    environment = (app_env or "development").strip().lower()
    origins = _parse_origins(allowed_origins)

    # Keep the Pages deployment and both verified custom-domain origins available.
    for origin in (FRONTEND_ORIGIN, *CUSTOM_FRONTEND_ORIGINS):
        if origin not in origins:
            origins.append(origin)

    # Preview origins are explicitly opt-in and never loaded in production.
    if environment != "production":
        origins.extend(_parse_origins(preview_origins))

    origins = list(dict.fromkeys(origins))

    if environment == "production":
        if any(_is_project_preview(origin) for origin in origins):
            raise RuntimeError(
                "Remova origens de preview de CORS_ALLOWED_ORIGINS em produção."
            )
        if not origins:
            raise RuntimeError(
                "Configure CORS_ALLOWED_ORIGINS antes de iniciar em produção."
            )
        if "*" in origins:
            raise RuntimeError("Não é permitido utilizar CORS '*'.")
        if "null" in origins:
            raise RuntimeError("A origem null não é permitida em produção.")

    return origins
