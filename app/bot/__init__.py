"""Слой бота aiogram: регистрация роутеров.

Контракт: app.bot.handlers.get_routers() возвращает список Router
(этап 1 — реализация агентом хендлеров).
"""
from __future__ import annotations

from aiogram import Dispatcher


def register_handlers(dp: Dispatcher) -> None:
    from app.bot.handlers import get_routers

    for router in get_routers():
        dp.include_router(router)
