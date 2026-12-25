import pytest
from fastapi import HTTPException

from africa_promotions import _validate_promo_video_url


@pytest.mark.parametrize("url", [
    "https://youtu.be/abc123",
    "https://www.youtube.com/watch?v=abc123",
    "https://player.vimeo.com/video/12345",
    "https://cdn.example.com/campaign.mp4",
    "https://cdn.example.com/campaign.webm",
])
def test_public_promo_video_accepts_supported_https_sources(url):
    assert _validate_promo_video_url(url) == url


@pytest.mark.parametrize("url", [
    "http://youtu.be/abc123",
    "javascript:alert(1)",
    "https://example.com/watch?v=abc123",
    "not-a-url",
])
def test_public_promo_video_rejects_unsupported_sources(url):
    with pytest.raises(HTTPException) as error:
        _validate_promo_video_url(url)
    assert error.value.status_code == 422
