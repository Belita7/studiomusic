"""Automated tests for production and preview CORS origin policy."""
import pathlib
import sys
import unittest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from cors_config import (
    CUSTOM_FRONTEND_ORIGINS,
    FRONTEND_ORIGIN,
    build_cors_allowed_origins,
)  # noqa: E402


class CorsConfigurationTests(unittest.TestCase):
    def test_official_frontend_is_always_allowed(self):
        origins = build_cors_allowed_origins("production")
        self.assertEqual(origins, [FRONTEND_ORIGIN, *CUSTOM_FRONTEND_ORIGINS])

    def test_exact_preview_is_allowed_outside_production(self):
        preview = "https://pr-123.studiomusic-r63.pages.dev"
        origins = build_cors_allowed_origins(
            "preview", allowed_origins="", preview_origins=preview
        )
        self.assertIn(preview, origins)
        self.assertIn(FRONTEND_ORIGIN, origins)

    def test_both_custom_domains_are_always_allowed(self):
        origins = build_cors_allowed_origins("production")
        for origin in CUSTOM_FRONTEND_ORIGINS:
            self.assertIn(origin, origins)

    def test_preview_environment_variable_is_ignored_in_production(self):
        preview = "https://pr-123.studiomusic-r63.pages.dev"
        origins = build_cors_allowed_origins(
            "production", allowed_origins="", preview_origins=preview
        )
        self.assertNotIn(preview, origins)
        self.assertEqual(origins, [FRONTEND_ORIGIN, *CUSTOM_FRONTEND_ORIGINS])

    def test_accidental_preview_in_production_allowlist_fails_closed(self):
        preview = "https://pr-123.studiomusic-r63.pages.dev"
        with self.assertRaisesRegex(RuntimeError, "origens de preview"):
            build_cors_allowed_origins(
                "production", allowed_origins=preview
            )

    def test_preview_host_check_is_case_insensitive(self):
        preview = "https://PR-123.StudioMusic-R63.Pages.Dev"
        with self.assertRaisesRegex(RuntimeError, "origens de preview"):
            build_cors_allowed_origins(
                "production", allowed_origins=preview
            )

    def test_duplicate_origins_and_trailing_slashes_are_normalized(self):
        preview = "https://pr-123.studiomusic-r63.pages.dev"
        origins = build_cors_allowed_origins(
            "development",
            allowed_origins=f"{FRONTEND_ORIGIN}/, https://api.example.com/",
            preview_origins=f"{preview}, {preview}/",
        )
        self.assertEqual(origins.count(FRONTEND_ORIGIN), 1)
        self.assertEqual(origins.count(preview), 1)
        self.assertIn("https://api.example.com", origins)

    def test_wildcard_is_rejected_in_production(self):
        with self.assertRaisesRegex(RuntimeError, "CORS '\*'"):
            build_cors_allowed_origins("production", allowed_origins="*")

    def test_null_origin_is_rejected_in_production(self):
        with self.assertRaisesRegex(RuntimeError, "origem null"):
            build_cors_allowed_origins("production", allowed_origins="null")


if __name__ == "__main__":
    unittest.main()
