from __future__ import annotations

from html import escape

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.services.schema import PromptBundle

MODEL_KEYS = ("midjourney", "flux", "kling")
MODEL_LABELS = {
    "midjourney": "Midjourney",
    "flux": "Flux / SDXL",
    "kling": "Kling / Runway",
}


def start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Как это работает", callback_data="help:how")]
        ]
    )


def model_keyboard(prompt_id: str, active_model: str) -> InlineKeyboardMarkup:
    def button(model: str) -> InlineKeyboardButton:
        prefix = "✓ " if model == active_model else ""
        return InlineKeyboardButton(
            text=prefix + MODEL_LABELS[model],
            callback_data=f"model:{prompt_id}:{model}",
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [button("midjourney"), button("flux")],
            [button("kling")],
        ]
    )


def format_bundle(
    bundle: PromptBundle,
    model: str,
    aspect_ratio: str,
    *,
    is_demo: bool = False,
    footer: str | None = None,
) -> str:
    if model not in MODEL_KEYS:
        raise ValueError(f"Unknown model: {model}")

    parts: list[str] = []

    if is_demo:
        parts.append(
            "<i>Демо-режим: это пример ответа, а не разбор вашего фото. "
            "Добавь ключ Gemini в .env, чтобы включить настоящую модель.</i>"
        )

    parts.append("<b>Что я увидел</b>")
    parts.append(f"<i>{escape(bundle.summary_ru)}</i>")
    parts.append("\n".join(f"• {escape(item)}" for item in bundle.what_i_saw))

    if model == "midjourney":
        prompt = f"{bundle.midjourney} --ar {aspect_ratio} --style raw"
        parts.append(
            "<b>Промпт для Midjourney</b>\n"
            f"<pre>{escape(prompt)}</pre>\n"
            f"<i>Формат: {aspect_ratio}. Параметры --ar и --style raw можно менять.</i>"
        )
    elif model == "flux":
        parts.append(
            "<b>Промпт для Flux / SDXL</b>\n"
            f"<pre>{escape(bundle.flux)}</pre>"
        )
        parts.append(
            "<b>Negative prompt</b>\n"
            f"<pre>{escape(bundle.negative)}</pre>"
        )
    else:
        parts.append(
            "<b>Промпт для Kling / Runway</b>\n"
            f"<pre>{escape(bundle.kling)}</pre>"
        )

    if footer:
        parts.append(f"<i>{escape(footer)}</i>")

    parts.append("<i>Переключи модель кнопкой ниже — промпт изменится.</i>")
    return "\n\n".join(parts)
