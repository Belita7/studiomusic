import unittest
from fastapi import HTTPException

from africa_promotions import _validate_promo_video_url


class PromoVideoUrlTests(unittest.TestCase):
    def test_accepts_supported_https_sources(self):
        urls = [
            "https://youtu.be/abc123",
            "https://www.youtube.com/watch?v=abc123",
            "https://player.vimeo.com/video/12345",
            "https://cdn.example.com/campaign.mp4",
            "https://cdn.example.com/campaign.webm",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(_validate_promo_video_url(url), url)

    def test_rejects_unsupported_sources(self):
        urls = [
            "http://youtu.be/abc123",
            "javascript:alert(1)",
            "https://example.com/watch?v=abc123",
            "not-a-url",
        ]
        for url in urls:
            with self.subTest(url=url):
                with self.assertRaises(HTTPException) as error:
                    _validate_promo_video_url(url)
                self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
