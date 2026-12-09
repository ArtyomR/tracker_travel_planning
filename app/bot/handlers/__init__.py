"""Хендлеры бота: сборка роутеров этапов 1 и 3 (start, survey, selection, itinerary, trips)."""
from __future__ import annotations

from aiogram import Router

from app.bot.handlers import itinerary, selection, start, survey, trips


def get_routers() -> list[Router]:
    """Список роутеров для dp (порядок важен: команды — раньше сценариев)."""
    return [
        start.router,
        survey.router,
        selection.router,
        itinerary.router,
        trips.router,
    ]
