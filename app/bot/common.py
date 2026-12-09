"""Общие ресурсы бота: единственный AiService + защита от флуда (§5.5 spec.md).

- Не более 1 активного ИИ-запроса на пользователя (in-memory set + asyncio.Lock).
- «🎲 Другие варианты» / «♻️ Весь маршрут заново» — не чаще 1 раза в 60 с
  (per-user per-action timestamp).
- Удержание action=typing на время запроса (§4.2).
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator
from typing import Any

from aiogram import Bot

from app.services.ai_service import AiService

#: Кулдаун «массовых» ИИ-запросов, секунд (§5.5).
COOLDOWN_SECONDS = 60

_ai_instance: AiService | None = None


def get_ai() -> AiService:
    """Ленивый синглтон AiService (настройки читаются при первом вызове)."""
    global _ai_instance
    if _ai_instance is None:
        _ai_instance = AiService()
    return _ai_instance


# --- Не более 1 активного ИИ-запроса на пользователя (§5.5) -----------------------

_active_lock = asyncio.Lock()
_active: set[int] = set()

# Последние «массовые» запросы: (tg_id, action) → monotonic time.
_last_bulk: dict[tuple[int, str], float] = {}


async def try_acquire(tg_id: int) -> bool:
    """Захватить слот активного ИИ-запроса; False — у пользователя уже есть активный."""
    async with _active_lock:
        if tg_id in _active:
            return False
        _active.add(tg_id)
        return True


def release(tg_id: int) -> None:
    """Освободить слот активного запроса (вызывать в finally)."""
    _active.discard(tg_id)


def cooldown_left(tg_id: int, action: str) -> int:
    """Сколько секунд осталось до следующего «массового» запроса (0 — можно)."""
    last = _last_bulk.get((tg_id, action), 0.0)
    return max(0, int(COOLDOWN_SECONDS - (time.monotonic() - last)))


def mark_cooldown(tg_id: int, action: str) -> None:
    """Отметить момент «массового» запроса («🎲» / «♻️ весь маршрут», §5.5)."""
    _last_bulk[(tg_id, action)] = time.monotonic()


# --- Удержание typing на время запроса (§4.2) --------------------------------------


@contextlib.asynccontextmanager
async def typing(bot: Bot, chat_id: int) -> AsyncIterator[None]:
    """Посылает action=typing каждые ~4 с, пока выполняется запрос."""
    stop = asyncio.Event()

    async def _beat() -> None:
        while not stop.is_set():
            with contextlib.suppress(Exception):
                await bot.send_chat_action(chat_id, "typing")
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=4.0)

    task = asyncio.create_task(_beat())
    try:
        yield
    finally:
        stop.set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


async def safe_edit(message: Any, text: str, reply_markup: Any = None) -> None:
    """edit_text без падений («message is not modified» и т.п.)."""
    with contextlib.suppress(Exception):
        await message.edit_text(text, reply_markup=reply_markup)
