from io import BytesIO

from PIL import Image

from bot.services.ai import MockProvider
from bot.services.analysis import (
    PromptService,
    closest_aspect_ratio,
    get_image_size,
)


def test_common_aspect_ratios() -> None:
    assert closest_aspect_ratio(1080, 1350) == "4:5"
    assert closest_aspect_ratio(1080, 1920) == "9:16"
    assert closest_aspect_ratio(1920, 1080) == "16:9"
    assert closest_aspect_ratio(1000, 1000) == "1:1"
    assert closest_aspect_ratio(900, 1200) == "3:4"
    assert closest_aspect_ratio(0, 100) == "1:1"


def test_get_image_size() -> None:
    buffer = BytesIO()
    Image.new("RGB", (320, 240), "white").save(buffer, format="JPEG")
    assert get_image_size(buffer.getvalue()) == (320, 240)


async def test_service_uses_provider_and_parses_response() -> None:
    service = PromptService(MockProvider())
    bundle = await service.analyze(b"fake-image", "image/jpeg")
    assert bundle.summary_ru
    assert bundle.midjourney
    assert service.is_demo is True
