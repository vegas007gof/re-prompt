from __future__ import annotations

import logging
import mimetypes
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.services.ai import ProviderError
from bot.services.analysis import PromptService, closest_aspect_ratio, get_image_size
from bot.services.db import Database, msk_day
from bot.services.formatting import (
    MODEL_KEYS,
    format_bundle,
    model_keyboard,
    start_keyboard,
)
from bot.services.schema import PromptParseError

logger = logging.getLogger(__name__)
router = Router()

MAX_IMAGE_BYTES = 10 * 1024 * 1024


def start_text(limit: int, is_demo: bool) -> str:
    demo = (
        "\n\nСейчас включён демо-режим: бот показывает пример ответа. "
        "Для настоящего разбора добавь ключ Gemini в .env."
        if is_demo
        else ""
    )
    return (
        "<b>Re:Prompt</b>\n"
        "Пришли фото-референс, а я разберу кадр и соберу промпт для Midjourney, "
        "Flux или Kling.\n\n"
        "<b>Что получишь</b>\n"
        "• короткое описание того, что я увидел;\n"
        "• готовый промпт на английском;\n"
        "• переключение между тремя моделями.\n\n"
        f"Лимит: {limit} разборов в день. Фото не сохраняется в боте."
        f"{demo}"
    )


def help_text(limit: int, is_demo: bool) -> str:
    demo = (
        "\n\nСейчас включён демо-режим: вместо анализа фото показывается пример. "
        "Добавь GEMINI_API_KEY в .env, чтобы включить настоящую модель."
        if is_demo
        else ""
    )
    return (
        "<b>Как это работает</b>\n"
        "1. Пришли фото: товар, портрет, интерьер или кадр из фильма.\n"
        "2. Бот анализирует сцену, свет, ракурс и стиль.\n"
        "3. Выбери модель кнопкой под ответом.\n"
        "4. Скопируй промпт из блока и вставь в генератор.\n\n"
        "<b>Команды</b>\n"
        "/start — начать\n"
        "/help — эта справка\n"
        "/history — последние разборы\n"
        "/stats — статистика для администратора\n\n"
        f"Лимит: {limit} фото в день. Фото отправляется в Gemini для анализа и не "
        "сохраняется ботом."
        f"{demo}"
    )


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    db: Database,
    settings: Settings,
    service: PromptService,
) -> None:
    if message.from_user:
        await db.upsert_user(
            message.from_user.id,
            message.from_user.username,
            message.from_user.first_name,
        )
    await message.answer(
        start_text(settings.daily_limit, service.is_demo),
        reply_markup=start_keyboard(),
    )


@router.message(Command("help"))
async def cmd_help(
    message: Message,
    settings: Settings,
    service: PromptService,
) -> None:
    await message.answer(help_text(settings.daily_limit, service.is_demo))


@router.callback_query(F.data == "help:how")
async def help_callback(
    callback: CallbackQuery,
    settings: Settings,
    service: PromptService,
) -> None:
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    await callback.message.answer(help_text(settings.daily_limit, service.is_demo))


@router.message(Command("history"))
async def cmd_history(message: Message, db: Database) -> None:
    if not message.from_user:
        return
    records = await db.history(message.from_user.id, limit=5)
    if not records:
        await message.answer("Пока нет разборов. Пришли первое фото.")
        return

    lines = ["<b>Последние разборы</b>"]
    for index, record in enumerate(records, start=1):
        created = datetime.fromisoformat(record.created_at).strftime("%d.%m %H:%M")
        lines.append(
            f"{index}. {created} — {_escape(record.bundle.summary_ru)} "
            f"({record.aspect_ratio})"
        )
    await message.answer("\n".join(lines))


@router.message(Command("stats"))
async def cmd_stats(message: Message, db: Database, settings: Settings) -> None:
    if not message.from_user:
        return
    if message.from_user.id not in settings.admins:
        await message.answer("Команда доступна только администратору.")
        return

    stats = await db.stats(msk_day())
    switches = ", ".join(
        f"{model}: {count}" for model, count in stats["model_switches"].items()
    )
    await message.answer(
        "<b>Статистика</b>\n"
        f"Пользователей всего: {stats['users_total']}\n"
        f"Активных сегодня: {stats['active_today']}\n"
        f"Разборов сегодня: {stats['prompts_today']} "
        f"(из них демо: {stats['demo_today']})\n"
        f"Разборов всего: {stats['prompts_total']}\n"
        f"Переключений моделей сегодня: {switches or 'нет'}"
    )


@router.message(F.photo)
async def photo_handler(
    message: Message,
    bot: Bot,
    db: Database,
    settings: Settings,
    service: PromptService,
) -> None:
    if not message.from_user:
        return
    photo = message.photo[-1]
    await _process_image(
        message=message,
        bot=bot,
        db=db,
        settings=settings,
        service=service,
        file_id=photo.file_id,
        mime_type="image/jpeg",
        file_size=photo.file_size or 0,
    )


@router.message(F.document)
async def document_handler(
    message: Message,
    bot: Bot,
    db: Database,
    settings: Settings,
    service: PromptService,
) -> None:
    if not message.from_user or not message.document:
        return
    document = message.document
    mime_type = document.mime_type or mimetypes.guess_type(document.file_name or "")[0] or ""
    if not mime_type.startswith("image/"):
        await message.answer("Нужен файл-изображение: JPEG, PNG или WebP.")
        return
    await _process_image(
        message=message,
        bot=bot,
        db=db,
        settings=settings,
        service=service,
        file_id=document.file_id,
        mime_type=mime_type,
        file_size=document.file_size or 0,
    )


async def _process_image(
    *,
    message: Message,
    bot: Bot,
    db: Database,
    settings: Settings,
    service: PromptService,
    file_id: str,
    mime_type: str,
    file_size: int,
) -> None:
    user = message.from_user
    if user is None:
        return

    if file_size > MAX_IMAGE_BYTES:
        await message.answer("Файл слишком большой. Пришли изображение до 10 МБ.")
        return

    try:
        buffer = await bot.download(file_id)
        image = buffer.getvalue() if hasattr(buffer, "getvalue") else buffer.read()
    except Exception:
        logger.exception("Telegram file download failed")
        await message.answer("Не получилось скачать файл. Попробуй ещё раз.")
        return

    try:
        width, height = get_image_size(image)
    except Exception:
        await message.answer("Не смог открыть этот файл. Пришли JPEG, PNG или WebP.")
        return

    await db.upsert_user(user.id, user.username, user.first_name)
    day = msk_day()
    allowed, used = await db.reserve_usage(user.id, settings.daily_limit, day)
    if not allowed:
        await db.log_event(user.id, "limit_reached")
        await message.answer(
            f"На сегодня лимит исчерпан: {settings.daily_limit} фото в день. "
            "Новые разборы будут доступны после полуночи по Москве."
        )
        return

    placeholder = await message.answer("Разбираю кадр…")
    await bot.send_chat_action(message.chat.id, "typing")

    try:
        bundle = await service.analyze(image, mime_type)
        aspect_ratio = closest_aspect_ratio(width, height)
        prompt_id = await db.save_prompt(
            user.id,
            bundle,
            aspect_ratio,
            is_demo=service.is_demo,
        )
        remaining = max(settings.daily_limit - used, 0)
        text = format_bundle(
            bundle,
            "midjourney",
            aspect_ratio,
            is_demo=service.is_demo,
            footer=f"Осталось сегодня: {remaining}.",
        )
        await placeholder.edit_text(
            text,
            reply_markup=model_keyboard(prompt_id, "midjourney"),
            parse_mode=ParseMode.HTML,
        )
        await db.log_event(
            user.id,
            "prompt_generated",
            {"is_demo": service.is_demo, "aspect_ratio": aspect_ratio},
        )
    except (ProviderError, PromptParseError, TimeoutError) as exc:
        await db.refund_usage(user.id, day)
        await db.log_event(user.id, "generation_failed", {"error": type(exc).__name__})
        logger.exception("Image analysis failed")
        await _replace_placeholder(
            placeholder,
            "Не получилось разобрать это фото. Попробуй другой кадр или чуть позже.",
        )
    except Exception:
        await db.refund_usage(user.id, day)
        await db.log_event(user.id, "generation_failed", {"error": "unexpected"})
        logger.exception("Unexpected image analysis error")
        await _replace_placeholder(
            placeholder,
            "Что-то пошло не так. Попробуй ещё раз.",
        )


async def _replace_placeholder(message: Message, text: str) -> None:
    try:
        await message.edit_text(text)
    except TelegramBadRequest:
        await message.answer(text)


@router.callback_query(F.data.startswith("model:"))
async def model_callback(callback: CallbackQuery, db: Database) -> None:
    data = callback.data or ""
    parts = data.split(":")
    if len(parts) != 3:
        await callback.answer("Некорректная кнопка.", show_alert=True)
        return

    _, prompt_id, model = parts
    if model not in MODEL_KEYS:
        await callback.answer("Неизвестная модель.", show_alert=True)
        return

    record = await db.get_prompt(prompt_id, callback.from_user.id)
    if record is None:
        await callback.answer("Не нашёл этот разбор. Пришли фото заново.", show_alert=True)
        return

    if not isinstance(callback.message, Message):
        await callback.answer("Сообщение устарело. Пришли фото заново.", show_alert=True)
        return

    try:
        await callback.message.edit_text(
            format_bundle(
                record.bundle,
                model,
                record.aspect_ratio,
                is_demo=record.is_demo,
            ),
            reply_markup=model_keyboard(prompt_id, model),
            parse_mode=ParseMode.HTML,
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            logger.warning("Could not edit prompt message: %s", exc)
    await callback.answer()
    await db.log_event(callback.from_user.id, "model_switch", {"model": model})


@router.message()
async def fallback_handler(message: Message) -> None:
    await message.answer("Пришли фото-референс — я разберу кадр и соберу промпт.")


def _escape(text: str) -> str:
    from html import escape

    return escape(text)
