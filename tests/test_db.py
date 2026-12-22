import asyncio
from pathlib import Path

from bot.services.ai import DEMO_BUNDLE
from bot.services.db import Database, msk_day
from bot.services.schema import PromptBundle

BUNDLE = PromptBundle.model_validate(DEMO_BUNDLE)


async def test_usage_limit_and_refund(tmp_path: Path) -> None:
    async with Database(tmp_path / "bot.sqlite3") as db:
        day = "2026-12-22"
        assert await db.reserve_usage(1, 2, day) == (True, 1)
        assert await db.reserve_usage(1, 2, day) == (True, 2)
        assert await db.reserve_usage(1, 2, day) == (False, 2)

        await db.refund_usage(1, day)
        assert await db.reserve_usage(1, 2, day) == (True, 2)
        assert await db.reserve_usage(2, 2, day) == (True, 1)


async def test_prompt_roundtrip_and_user_isolation(tmp_path: Path) -> None:
    async with Database(tmp_path / "bot.sqlite3") as db:
        prompt_id = await db.save_prompt(1, BUNDLE, "4:5", is_demo=True)

        record = await db.get_prompt(prompt_id, 1)
        assert record is not None
        assert record.bundle == BUNDLE
        assert record.aspect_ratio == "4:5"
        assert record.is_demo is True
        assert record.user_id == 1

        assert await db.get_prompt(prompt_id, 2) is None


async def test_history_is_ordered_and_isolated(tmp_path: Path) -> None:
    async with Database(tmp_path / "bot.sqlite3") as db:
        first = await db.save_prompt(1, BUNDLE, "1:1", is_demo=False)
        await asyncio.sleep(0.01)
        second = await db.save_prompt(1, BUNDLE, "4:5", is_demo=False)
        await db.save_prompt(2, BUNDLE, "9:16", is_demo=False)

        history = await db.history(1, limit=5)
        assert [item.id for item in history] == [second, first]


async def test_stats_counts_events_and_prompts(tmp_path: Path) -> None:
    async with Database(tmp_path / "bot.sqlite3") as db:
        await db.upsert_user(1, "tester", "Tester")
        await db.reserve_usage(1, 5, msk_day())
        await db.save_prompt(1, BUNDLE, "4:5", is_demo=True)
        await db.log_event(1, "model_switch", {"model": "flux"})

        stats = await db.stats(msk_day())
        assert stats["users_total"] == 1
        assert stats["active_today"] == 1
        assert stats["prompts_total"] == 1
        assert stats["prompts_today"] == 1
        assert stats["demo_today"] == 1
        assert stats["model_switches"] == {"flux": 1}
