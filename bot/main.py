from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, ErrorEvent

from bot.config import Settings
from bot.handlers import router
from bot.services.ai import build_provider
from bot.services.analysis import PromptService
from bot.services.db import Database

logger = logging.getLogger(__name__)


async def handle_error(event: ErrorEvent) -> None:
    logger.error("Unhandled update error", exc_info=event.exception)


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings()
    if not settings.bot_token:
        raise SystemExit(
            "Не найден BOT_TOKEN. Скопируй .env.example в .env и укажи токен из @BotFather."
        )

    db = Database(settings.db_path)
    await db.connect()
    await db.init()

    provider = build_provider(settings)
    service = PromptService(provider)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)
    dp.errors.register(handle_error)

    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Начать"),
            BotCommand(command="help", description="Как это работает"),
            BotCommand(command="history", description="Последние разборы"),
            BotCommand(command="stats", description="Статистика для админа"),
        ]
    )

    if service.is_demo:
        logger.warning(
            "Gemini не настроен: бот запущен в демо-режиме. "
            "Добавь GEMINI_API_KEY в .env для настоящего анализа."
        )
    logger.info("Re:Prompt запущен, провайдер: %s", provider.name)

    try:
        await dp.start_polling(
            bot,
            db=db,
            settings=settings,
            service=service,
        )
    finally:
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
