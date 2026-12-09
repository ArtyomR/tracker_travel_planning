"""Тесты фасада AiService: квоты §5.6 на реальной tmp-БД, фейковая цепочка в инъекции."""
from __future__ import annotations

import pytest

from app.ai.fallback import AllModelsFailedError
from app.ai.schemas import DayPlan, DayPlanResult, ItemAlternative, ItineraryResult, SelectionResult
from app.config import get_settings
from app.db import repos
from app.services.ai_service import AiService, AiUnavailableError, QuotaExceededError


def _answers() -> dict:
    return {
        "destination_mode": "suggest",
        "destination": "",
        "region": "any",
        "duration_days": 7,
        "budget": "50-100k",
        "composition": "family",
        "interests": ["beach"],
        "pace": "relaxed",
        "wishes": None,
    }


def _concept(title: str = "Турция") -> dict:
    return {
        "title": title,
        "destination": "Турция, Анталья",
        "why_fit": "Тепло, бюджетно, много отелей all-inclusive.",
        "budget_estimate": "~60–80 тыс ₽ (ориентировочно)",
        "best_season": "май–сентябрь",
    }


def _slot(title: str = "Старый город") -> dict:
    return {"title": title, "description": "Прогулка по центру.", "cost": "~0 ₽"}


def _day(day_number: int = 1) -> dict:
    return {
        "day_number": day_number,
        "title": "Знакомство с городом",
        "slots": {"morning": _slot(), "afternoon": _slot("Пляж"), "evening": _slot("Набережная")},
        "day_budget_note": "ориентировочно 3000 ₽",
    }


class FakeChain:
    """Заглушка фолбэк-цепочки: возвращает валидный результат по вызываемой схеме."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict] = []

    async def run(self, call_type, messages, schema, timeout_s, max_tokens=2000, on_attempt=None):
        self.calls.append(
            {"call_type": call_type, "schema": schema, "timeout_s": timeout_s, "max_tokens": max_tokens}
        )
        if self.fail:
            raise AllModelsFailedError("все модели недоступны")
        payload = {
            SelectionResult: {"concepts": [_concept(), _concept("Греция")]},
            ItineraryResult: {"days": [_day(1)]},
            DayPlanResult: {"day": _day(3)},
            ItemAlternative: {"item": _slot("Ночной рынок"), "rationale": "Подходит лучше."},
        }[schema]
        return schema.model_validate(payload)


# --- сессионный лимит (10 запросов) ------------------------------------------


async def test_session_limit_10_then_quota_exceeded(initialized_db) -> None:
    user = await repos.get_or_create_user(1, "u")
    svc = AiService(chain=FakeChain())
    await svc.reset_session(user.id)

    for _ in range(10):
        result = await svc.select_concepts(user.id, _answers())
        assert isinstance(result, SelectionResult)

    session_used, _ = await repos.quota_usage(user.id)
    assert session_used == 10

    with pytest.raises(QuotaExceededError) as exc_info:
        await svc.select_concepts(user.id, _answers())
    assert "10 на сессию" in exc_info.value.user_message
    assert "/start" in exc_info.value.user_message
    # отклонённый вызов не расходует квоту
    session_used, _ = await repos.quota_usage(user.id)
    assert session_used == 10


# --- суточный лимит -----------------------------------------------------------


async def test_daily_limit_blocks_third_call(initialized_db, monkeypatch) -> None:
    monkeypatch.setenv("AI_DAILY_LIMIT", "2")
    from app.db.database import init_db, reset_db

    get_settings.cache_clear()
    reset_db()
    await init_db()

    user = await repos.get_or_create_user(3, "u")
    svc = AiService(chain=FakeChain())
    await svc.select_concepts(user.id, _answers())
    await svc.select_concepts(user.id, _answers())
    with pytest.raises(QuotaExceededError):
        await svc.select_concepts(user.id, _answers())

    get_settings.cache_clear()
    reset_db()


# --- сбой сервиса --------------------------------------------------------------


async def test_all_models_failed_maps_to_unavailable(initialized_db) -> None:
    user = await repos.get_or_create_user(2, "u")
    chain = FakeChain(fail=True)
    svc = AiService(chain=chain)
    await svc.reset_session(user.id)

    with pytest.raises(AiUnavailableError) as exc_info:
        await svc.select_concepts(user.id, _answers())
    assert exc_info.value.user_message == "⚠️ Сервис ИИ временно перегружен, попробуйте через пару минут"
    # сбой не расходует лимит пользователя (§5.6)
    session_used, _ = await repos.quota_usage(user.id)
    assert session_used == 0

    # после сбоя успешный вызов по-прежнему проходит
    chain.fail = False
    result = await svc.select_concepts(user.id, _answers())
    assert isinstance(result, SelectionResult)


# --- контракт вызовов для этапа 3 (хендлеров) ---------------------------------


async def test_call_types_limits_and_return_types(initialized_db) -> None:
    user = await repos.get_or_create_user(4, "u")
    chain = FakeChain()
    svc = AiService(chain=chain)
    await svc.reset_session(user.id)

    concepts = await svc.select_concepts(user.id, _answers())
    itinerary = await svc.generate_itinerary(user.id, _answers(), {"title": "Крит"}, 5)
    days = [_day(1), _day(2)]
    day = await svc.regenerate_day(user.id, _answers(), days, 2)
    alternative = await svc.replace_item(user.id, _answers(), days, 1, "evening")

    assert isinstance(concepts, SelectionResult) and isinstance(itinerary, ItineraryResult)
    assert isinstance(day, DayPlan) and day.day_number == 3
    assert isinstance(alternative, ItemAlternative) and alternative.item.title == "Ночной рынок"

    assert [c["call_type"] for c in chain.calls] == ["selection", "itinerary", "regen_day", "replace_item"]
    assert [c["max_tokens"] for c in chain.calls] == [1500, 3500, 1500, 800]
    assert [c["schema"] for c in chain.calls] == [SelectionResult, ItineraryResult, DayPlanResult, ItemAlternative]
    settings = get_settings()
    assert chain.calls[0]["timeout_s"] == settings.ai_timeout_selection
    assert chain.calls[1]["timeout_s"] == settings.ai_timeout_itinerary


# --- reset_session -------------------------------------------------------------


async def test_reset_session_resets_counter(initialized_db) -> None:
    user = await repos.get_or_create_user(5, "u")
    svc = AiService(chain=FakeChain())
    await svc.reset_session(user.id)
    await svc.select_concepts(user.id, _answers())
    await svc.reset_session(user.id)  # новая сессия — счётчик обнулён
    session_used, _ = await repos.quota_usage(user.id)
    assert session_used == 0
