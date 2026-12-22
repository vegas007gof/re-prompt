from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from bot.services.schema import PromptBundle

MSK = timezone(timedelta(hours=3))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_usage (
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);

CREATE TABLE IF NOT EXISTS prompts (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    summary_ru TEXT NOT NULL,
    aspect_ratio TEXT NOT NULL,
    payload TEXT NOT NULL,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_prompts_user_created
    ON prompts(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    event TEXT NOT NULL,
    meta TEXT,
    created_at TEXT NOT NULL
);
"""


def now_msk() -> datetime:
    return datetime.now(MSK)


def msk_day() -> str:
    return now_msk().date().isoformat()


@dataclass(slots=True)
class PromptRecord:
    id: str
    user_id: int
    bundle: PromptBundle
    aspect_ratio: str
    is_demo: bool
    created_at: str


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def __aenter__(self) -> Database:
        await self.connect()
        await self.init()
        return self

    async def __aexit__(self, *_args: object) -> None:
        await self.close()

    async def connect(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def init(self) -> None:
        conn = self._require_conn()
        await conn.executescript(SCHEMA)
        await conn.commit()

    def _require_conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn

    async def _fetchone(self, query: str, params: tuple[Any, ...]) -> aiosqlite.Row | None:
        cursor = await self._require_conn().execute(query, params)
        return await cursor.fetchone()

    async def _fetchall(self, query: str, params: tuple[Any, ...]) -> list[aiosqlite.Row]:
        cursor = await self._require_conn().execute(query, params)
        return list(await cursor.fetchall())

    async def upsert_user(self, user_id: int, username: str | None, first_name: str | None) -> None:
        conn = self._require_conn()
        now = now_msk().isoformat()
        await conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, created_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                last_seen_at = excluded.last_seen_at
            """,
            (user_id, username, first_name, now, now),
        )
        await conn.commit()

    async def reserve_usage(self, user_id: int, limit: int, day: str) -> tuple[bool, int]:
        async with self._lock:
            conn = self._require_conn()
            row = await self._fetchone(
                "SELECT count FROM daily_usage WHERE user_id = ? AND day = ?",
                (user_id, day),
            )
            used = int(row["count"]) if row else 0
            if used >= limit:
                return False, used

            new_used = used + 1
            await conn.execute(
                """
                INSERT INTO daily_usage (user_id, day, count)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id, day) DO UPDATE SET count = excluded.count
                """,
                (user_id, day, new_used),
            )
            await conn.commit()
            return True, new_used

    async def refund_usage(self, user_id: int, day: str) -> None:
        async with self._lock:
            conn = self._require_conn()
            await conn.execute(
                """
                UPDATE daily_usage
                SET count = CASE WHEN count > 0 THEN count - 1 ELSE 0 END
                WHERE user_id = ? AND day = ?
                """,
                (user_id, day),
            )
            await conn.commit()

    async def save_prompt(
        self,
        user_id: int,
        bundle: PromptBundle,
        aspect_ratio: str,
        *,
        is_demo: bool,
    ) -> str:
        prompt_id = uuid.uuid4().hex[:12]
        await self._require_conn().execute(
            """
            INSERT INTO prompts (
                id, user_id, summary_ru, aspect_ratio, payload, is_demo, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                prompt_id,
                user_id,
                bundle.summary_ru,
                aspect_ratio,
                bundle.model_dump_json(),
                int(is_demo),
                now_msk().isoformat(),
            ),
        )
        await self._require_conn().commit()
        return prompt_id

    async def get_prompt(self, prompt_id: str, user_id: int) -> PromptRecord | None:
        row = await self._fetchone(
            "SELECT * FROM prompts WHERE id = ? AND user_id = ?",
            (prompt_id, user_id),
        )
        return self._row_to_prompt(row) if row else None

    async def history(self, user_id: int, limit: int = 5) -> list[PromptRecord]:
        rows = await self._fetchall(
            "SELECT * FROM prompts WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit),
        )
        records: list[PromptRecord] = []
        for row in rows:
            record = self._row_to_prompt(row)
            if record is not None:
                records.append(record)
        return records

    @staticmethod
    def _row_to_prompt(row: aiosqlite.Row) -> PromptRecord | None:
        try:
            bundle = PromptBundle.model_validate_json(row["payload"])
        except Exception:
            return None
        return PromptRecord(
            id=row["id"],
            user_id=int(row["user_id"]),
            bundle=bundle,
            aspect_ratio=row["aspect_ratio"],
            is_demo=bool(row["is_demo"]),
            created_at=row["created_at"],
        )

    async def log_event(
        self,
        user_id: int | None,
        event: str,
        meta: dict[str, Any] | None = None,
    ) -> None:
        conn = self._require_conn()
        await conn.execute(
            "INSERT INTO events (user_id, event, meta, created_at) VALUES (?, ?, ?, ?)",
            (
                user_id,
                event,
                json.dumps(meta, ensure_ascii=False) if meta is not None else None,
                now_msk().isoformat(),
            ),
        )
        await conn.commit()

    async def stats(self, day: str) -> dict[str, Any]:
        users_total = await self._fetchone("SELECT COUNT(*) AS n FROM users", ())
        prompts_total = await self._fetchone("SELECT COUNT(*) AS n FROM prompts", ())
        prompts_today = await self._fetchone(
            "SELECT COUNT(*) AS n FROM prompts WHERE substr(created_at, 1, 10) = ?",
            (day,),
        )
        demo_today = await self._fetchone(
            "SELECT COUNT(*) AS n FROM prompts WHERE substr(created_at, 1, 10) = ? AND is_demo = 1",
            (day,),
        )
        analyses_today = await self._fetchone(
            "SELECT COALESCE(SUM(count), 0) AS n FROM daily_usage WHERE day = ?",
            (day,),
        )
        active_today = await self._fetchone(
            "SELECT COUNT(*) AS n FROM daily_usage WHERE day = ?",
            (day,),
        )
        switch_rows = await self._fetchall(
            """
            SELECT meta, COUNT(*) AS n FROM events
            WHERE event = 'model_switch' AND substr(created_at, 1, 10) = ?
            GROUP BY meta
            """,
            (day,),
        )
        switches: dict[str, int] = {}
        for row in switch_rows:
            try:
                model = json.loads(row["meta"] or "{}").get("model", "unknown")
            except json.JSONDecodeError:
                model = "unknown"
            switches[model] = int(row["n"])

        return {
            "users_total": int(users_total["n"]) if users_total else 0,
            "prompts_total": int(prompts_total["n"]) if prompts_total else 0,
            "prompts_today": int(prompts_today["n"]) if prompts_today else 0,
            "demo_today": int(demo_today["n"]) if demo_today else 0,
            "analyses_today": int(analyses_today["n"]) if analyses_today else 0,
            "active_today": int(active_today["n"]) if active_today else 0,
            "model_switches": switches,
        }
