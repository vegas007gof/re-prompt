from __future__ import annotations

import math
from io import BytesIO

from PIL import Image

from bot.services.ai import VisionProvider
from bot.services.schema import PromptBundle, parse_prompt_bundle

COMMON_RATIOS: tuple[tuple[int, int], ...] = (
    (1, 1),
    (4, 5),
    (5, 4),
    (3, 4),
    (4, 3),
    (2, 3),
    (3, 2),
    (9, 16),
    (16, 9),
)


def closest_aspect_ratio(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "1:1"
    target = width / height
    best = min(
        COMMON_RATIOS,
        key=lambda ratio: abs(math.log((ratio[0] / ratio[1]) / target)),
    )
    return f"{best[0]}:{best[1]}"


def get_image_size(image: bytes) -> tuple[int, int]:
    with Image.open(BytesIO(image)) as picture:
        return picture.size


class PromptService:
    def __init__(self, provider: VisionProvider) -> None:
        self.provider = provider

    @property
    def is_demo(self) -> bool:
        return self.provider.is_demo

    async def analyze(self, image: bytes, mime_type: str) -> PromptBundle:
        raw = await self.provider.analyze(image, mime_type)
        return parse_prompt_bundle(raw)
