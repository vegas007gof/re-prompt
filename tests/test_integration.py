from io import BytesIO
from pathlib import Path

import pytest
from aiogram import Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.test import Blueprint, detach_router
from aiogram.types import PhotoSize
from PIL import Image

from bot.config import Settings
from bot.handlers import router
from bot.services.ai import MockProvider
from bot.services.analysis import PromptService
from bot.services.db import Database

PHOTO_ID = "incoming-photo"
USER_ID = 1001


def make_image() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (64, 64), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


def photo_fields() -> dict:
    return {
        "photo": [
            PhotoSize(
                file_id=PHOTO_ID,
                file_unique_id="unique-photo",
                width=64,
                height=64,
                file_size=1024,
            )
        ]
    }


def make_settings(daily_limit: int = 5) -> Settings:
    return Settings(
        bot_token="test-token",
        daily_limit=daily_limit,
        admin_ids=str(USER_ID),
    )


@pytest.fixture
def bot_blueprint() -> Blueprint:
    blueprint = Blueprint(default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    alice = blueprint.add_user("Alice", username="alice", id=USER_ID)
    blueprint.add_private_chat(alice)
    blueprint.add_file(PHOTO_ID, make_image())
    return blueprint


@pytest.fixture
def bot_dispatcher() -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher.include_router(detach_router(router))
    return dispatcher


async def test_start_and_help(bot_user, bot_chat, tmp_path: Path) -> None:
    async with Database(tmp_path / "bot.sqlite3") as db:
        settings = make_settings()
        service = PromptService(MockProvider())

        await bot_user.send(
            "/start",
            db=db,
            settings=settings,
            service=service,
        )
        start = bot_chat.messages[-1]
        assert start.text is not None
        assert "Пришли фото-референс" in start.text
        assert start.reply_markup is not None

        await bot_user.send("/help", settings=settings, service=service)
        help_message = bot_chat.messages[-1]
        assert help_message.text is not None
        assert "Как это работает" in help_message.text


async def test_photo_then_switch_model_and_history(
    bot_user,
    bot_chat,
    tmp_path: Path,
) -> None:
    async with Database(tmp_path / "bot.sqlite3") as db:
        settings = make_settings()
        service = PromptService(MockProvider())

        await bot_user.send(
            fields=photo_fields(),
            db=db,
            settings=settings,
            service=service,
        )

        message = bot_chat.messages[-1]
        assert message.text is not None
        assert "Промпт для Midjourney" in message.text
        assert "Демо-режим" in message.text
        assert message.reply_markup is not None

        buttons = [
            button
            for row in message.reply_markup.inline_keyboard
            for button in row
        ]
        flux_button = next(button for button in buttons if "Flux" in button.text)
        assert flux_button.callback_data is not None

        await bot_user.click(flux_button.callback_data, db=db)
        message = bot_chat.messages[-1]
        assert message.text is not None
        assert "Negative prompt" in message.text

        await bot_user.send("/history", db=db)
        history = bot_chat.messages[-1]
        assert history.text is not None
        assert "Последние разборы" in history.text


async def test_daily_limit(bot_user, bot_chat, tmp_path: Path) -> None:
    async with Database(tmp_path / "bot.sqlite3") as db:
        settings = make_settings(daily_limit=1)
        service = PromptService(MockProvider())

        await bot_user.send(
            fields=photo_fields(),
            db=db,
            settings=settings,
            service=service,
        )
        await bot_user.send(
            fields=photo_fields(),
            db=db,
            settings=settings,
            service=service,
        )

        message = bot_chat.messages[-1]
        assert message.text is not None
        assert "лимит" in message.text.lower()


async def test_admin_stats(bot_user, bot_chat, tmp_path: Path) -> None:
    async with Database(tmp_path / "bot.sqlite3") as db:
        settings = make_settings()
        service = PromptService(MockProvider())

        await bot_user.send(
            fields=photo_fields(),
            db=db,
            settings=settings,
            service=service,
        )
        await bot_user.send("/stats", db=db, settings=settings)

        message = bot_chat.messages[-1]
        assert message.text is not None
        assert "Статистика" in message.text
        assert "Разборов сегодня: 1" in message.text
