from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Protocol

from bot.config import Settings

SYSTEM_PROMPT = "\n".join(
    [
        "You are Re:Prompt, an expert prompt engineer for Midjourney, Flux/SDXL "
        "and Kling/Runway.",
        "",
        "Analyze the reference image and return a JSON object with exactly these keys:",
        "",
        "{",
        '  "summary_ru": "1-2 sentences in Russian describing the frame",',
        '  "what_i_saw": ["3-5 short phrases in Russian about subject, composition, '
        'light, camera, style"],',
        '  "midjourney": "English Midjourney prompt",',
        '  "flux": "English Flux/SDXL prompt",',
        '  "negative": "English negative prompt for Flux/SDXL",',
        '  "kling": "English video prompt for Kling/Runway"',
        "}",
        "",
        "Rules:",
        "- Be faithful to the reference. Do not invent objects, people, brands or "
        "text that are not present.",
        "- Write all prompts in English. Write summary_ru and what_i_saw in Russian.",
        "- Midjourney: 50-90 words. Include subject, setting, composition, lighting, "
        "camera/lens, style and color. Do not add --ar or other parameters; the app "
        "adds them.",
        "- Flux: 50-100 words. Include subject, setting, composition, lighting, "
        "camera/lens, style and detail. Do not put the negative prompt in this field.",
        "- Negative: comma-separated list of things to avoid, such as text, watermark, "
        "logo, extra objects, deformed, low quality, oversaturated.",
        "- Kling: 35-70 words. Focus on motion: camera movement, subject action, "
        'lighting, mood. Add "cinematic" and a duration if useful.',
        "- Do not include Markdown, code fences or explanations outside the JSON.",
        "- If the image has no clear subject, describe the composition, light and "
        "mood anyway.",
    ]
).strip()


class ProviderError(RuntimeError):
    """Raised when the vision provider cannot analyze an image."""


class VisionProvider(Protocol):
    name: str
    is_demo: bool

    async def analyze(self, image: bytes, mime_type: str) -> str:
        """Return a raw JSON response from the vision model."""


class GeminiProvider:
    name = "gemini"
    is_demo = False

    def __init__(self, api_key: str, model: str, client: Any | None = None) -> None:
        from google import genai
        from google.genai import types

        self.model = model
        self._types = types
        self._client = client if client is not None else genai.Client(api_key=api_key)
        self._config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            temperature=0.4,
            max_output_tokens=1800,
        )

    async def analyze(self, image: bytes, mime_type: str) -> str:
        image_part = self._types.Part.from_bytes(data=image, mime_type=mime_type)

        def call() -> str:
            response = self._client.models.generate_content(
                model=self.model,
                contents=[
                    image_part,
                    "Analyze this reference image and return the JSON.",
                ],
                config=self._config,
            )
            text = getattr(response, "text", None)
            if not text:
                raise ProviderError("Gemini returned an empty response")
            return text

        try:
            return await asyncio.to_thread(call)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("Gemini request failed") from exc


DEMO_BUNDLE = {
    "summary_ru": (
        "Белая керамическая кружка на деревянном столе у окна. "
        "Мягкий утренний свет, тёплые нейтральные тона."
    ),
    "what_i_saw": [
        "Белая матовая кружка в центре кадра",
        "Деревянный стол и размытое окно на фоне",
        "Мягкий боковой свет слева",
        "Крупный план, малая глубина резкости",
        "Спокойная минималистичная атмосфера",
    ],
    "midjourney": (
        "white ceramic mug on a rustic wooden table beside a window, soft morning side light, "
        "shallow depth of field, 50mm lens, cozy minimalist cafe, warm neutral palette, "
        "photorealistic editorial product photography"
    ),
    "flux": (
        "A white matte ceramic mug resting on a rustic wooden table next to a large window, "
        "soft natural morning light from the left, subtle shadows, a blurred cozy interior in "
        "the background, eye-level close-up, 50mm lens, shallow depth of field, warm neutral "
        "colors, photorealistic editorial product photography, high detail"
    ),
    "negative": (
        "text, watermark, logo, extra objects, deformed, low quality, oversaturated, "
        "harsh flash, cluttered background"
    ),
    "kling": (
        "Slow push-in toward a white ceramic mug on a wooden table by a window, soft morning "
        "light drifting across the surface, gentle steam rising, warm and calm mood, cinematic "
        "product shot, 5 seconds"
    ),
}


class MockProvider:
    name = "demo"
    is_demo = True

    def __init__(self, delay: float = 0.0) -> None:
        self._delay = delay

    async def analyze(self, image: bytes, mime_type: str) -> str:
        if self._delay:
            await asyncio.sleep(self._delay)
        return json.dumps(DEMO_BUNDLE, ensure_ascii=False)


def build_provider(settings: Settings) -> VisionProvider:
    if settings.use_demo:
        return MockProvider(delay=0.7)
    return GeminiProvider(api_key=settings.gemini_api_key, model=settings.gemini_model)


def read_image_bytes(path: str | Path) -> tuple[bytes, str]:
    path = Path(path)
    suffix = path.suffix.lower()
    mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(suffix, "application/octet-stream")
    return path.read_bytes(), mime
