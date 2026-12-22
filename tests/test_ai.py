import json

import pytest

from bot.services.ai import DEMO_BUNDLE, GeminiProvider, ProviderError


class FakeResponse:
    def __init__(self, text: str | None) -> None:
        self.text = text


class FakeModels:
    def __init__(self, text: str | None) -> None:
        self.text = text
        self.calls: list[dict] = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return FakeResponse(self.text)


class FakeClient:
    def __init__(self, text: str | None) -> None:
        self.models = FakeModels(text)


async def test_gemini_provider_returns_model_text() -> None:
    client = FakeClient(json.dumps(DEMO_BUNDLE))
    provider = GeminiProvider(api_key="test", model="gemini-test", client=client)

    raw = await provider.analyze(b"image", "image/jpeg")

    assert json.loads(raw) == DEMO_BUNDLE
    call = client.models.calls[0]
    assert call["model"] == "gemini-test"
    assert call["config"].response_mime_type == "application/json"


async def test_gemini_provider_raises_on_empty_response() -> None:
    provider = GeminiProvider(api_key="test", model="gemini-test", client=FakeClient(None))

    with pytest.raises(ProviderError):
        await provider.analyze(b"image", "image/jpeg")
