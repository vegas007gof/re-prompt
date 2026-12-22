from bot.services.ai import DEMO_BUNDLE
from bot.services.formatting import format_bundle, model_keyboard
from bot.services.schema import PromptBundle

BUNDLE = PromptBundle.model_validate(DEMO_BUNDLE)


def test_midjourney_message_contains_parameters() -> None:
    text = format_bundle(BUNDLE, "midjourney", "4:5")
    assert "--ar 4:5" in text
    assert "--style raw" in text
    assert "Промпт для Midjourney" in text
    assert "Что я увидел" in text


def test_flux_message_contains_negative_prompt() -> None:
    text = format_bundle(BUNDLE, "flux", "1:1")
    assert "Negative prompt" in text
    assert BUNDLE.negative in text


def test_kling_message_contains_video_prompt() -> None:
    text = format_bundle(BUNDLE, "kling", "9:16")
    assert "Kling / Runway" in text
    assert BUNDLE.kling in text


def test_demo_notice_is_optional() -> None:
    assert "Демо-режим" not in format_bundle(BUNDLE, "midjourney", "1:1")
    assert "Демо-режим" in format_bundle(
        BUNDLE, "midjourney", "1:1", is_demo=True
    )


def test_prompt_html_is_escaped() -> None:
    bundle = BUNDLE.model_copy(
        update={"midjourney": "a mug <script>alert(1)</script> on a table"}
    )
    text = format_bundle(bundle, "midjourney", "1:1")
    assert "<script>" not in text
    assert "&lt;script&gt;" in text


def test_keyboard_marks_active_model() -> None:
    keyboard = model_keyboard("abc123", "flux")
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert len(buttons) == 3
    labels = {button.text for button in buttons}
    assert "✓ Flux / SDXL" in labels
    assert "Midjourney" in labels
