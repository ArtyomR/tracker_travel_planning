"""Фасад ИИ-сервисов: квоты сессии/суток (§5.6 spec.md) + фолбэк-цепочка + журнал ai_calls.

Вся работа с ИИ из хендлеров — только через AiService.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from app.ai.fallback import AllModelsFailedError, AttemptCallback, FallbackChain
from app.ai.openrouter_client import OpenRouterClient
from app.ai.prompts import (
    itinerary_messages,
    regen_day_messages,
    replace_item_messages,
    selection_messages,
)
from app.ai.schemas import (
    DayPlan,
    DayPlanResult,
    ItemAlternative,
    ItineraryResult,
    SelectionResult,
)
from app.config import Settings, get_settings
from app.db import repos

_UNAVAILABLE_MESSAGE = "⚠️ Сервис ИИ временно перегружен, попробуйте через пару минут"


class QuotaExceededError(Exception):
    """Лимит ИИ-запросов исчерпан (сессия или сутки, §5.6)."""

    def __init__(self, user_message: str) -> None:
        super().__init__(user_message)
        self.user_message = user_message


class AiUnavailableError(Exception):
    """Все модели цепочки недоступны."""

    def __init__(self, user_message: str = _UNAVAILABLE_MESSAGE) -> None:
        super().__init__(user_message)
        self.user_message = user_message


def _quota_message(limit: int) -> str:
    return (
        f"⚠️ Лимит ИИ-запросов демоверсии исчерпан ({limit} на сессию). "
        "Запустите /start для новой сессии."
    )


def build_chain(settings: Settings | None = None, on_attempt: AttemptCallback | None = None) -> FallbackChain:
    """Собирает FallbackChain из настроек (модели — settings.ai_models_list)."""
    settings = settings or get_settings()
    client = OpenRouterClient(api_key=settings.openrouter_api_key)
    return FallbackChain(client, settings.ai_models_list, on_attempt=on_attempt)


class AiService:
    """Единая точка входа для ИИ-операций с проверкой квот (§5.6)."""

    def __init__(self, chain: FallbackChain | None = None) -> None:
        self._chain = chain if chain is not None else build_chain()

    async def reset_session(self, db_user_id: int) -> None:
        """Открывает новую сессию: счётчик сессии обнуляется (§5.6)."""
        await repos.log_session_reset(db_user_id)

    async def select_concepts(self, db_user_id: int, answers: dict[str, Any]) -> SelectionResult:
        """Подбор 2–3 концепций по анкете."""
        settings = get_settings()
        messages = selection_messages(answers)
        return await self._execute(
            db_user_id,
            "selection",
            messages,
            SelectionResult,
            timeout_s=settings.ai_timeout_selection,
            max_tokens=1500,
        )

    async def generate_itinerary(
        self,
        db_user_id: int,
        answers: dict[str, Any],
        concept: dict,
        days: int,
    ) -> ItineraryResult:
        """Маршрут на `days` дней по выбранной концепции."""
        settings = get_settings()
        messages = itinerary_messages(answers, concept, days)
        return await self._execute(
            db_user_id,
            "itinerary",
            messages,
            ItineraryResult,
            timeout_s=settings.ai_timeout_itinerary,
            max_tokens=3500,
        )

    async def regenerate_day(
        self,
        db_user_id: int,
        answers: dict[str, Any],
        days: list[dict],
        day_number: int,
    ) -> DayPlan:
        """Перегенерация одного дня маршрута."""
        messages = regen_day_messages(answers, days, day_number)
        result = await self._execute(
            db_user_id,
            "regen_day",
            messages,
            DayPlanResult,
            timeout_s=get_settings().ai_timeout_itinerary,
            max_tokens=1500,
        )
        return result.day

    async def replace_item(
        self,
        db_user_id: int,
        answers: dict[str, Any],
        days: list[dict],
        day_number: int,
        slot: str,
    ) -> ItemAlternative:
        """Одна альтернатива вместо пункта слота (morning/afternoon/evening)."""
        messages = replace_item_messages(answers, days, day_number, slot)
        return await self._execute(
            db_user_id,
            "replace_item",
            messages,
            ItemAlternative,
            timeout_s=get_settings().ai_timeout_itinerary,
            max_tokens=800,
        )

    async def _execute[B: BaseModel](
        self,
        db_user_id: int,
        call_type: str,
        messages: list[dict],
        schema: type[B],
        *,
        timeout_s: int,
        max_tokens: int,
    ) -> B:
        """Проверка квот (§5.6) → вызов цепочки → запись в журнал ai_calls.

        Метаданные успешной попытки собираются в локальном колбэке этой
        операции — без общего состояния, безопасно при параллельных запросах.
        """
        settings = get_settings()
        session_used, day_used = await repos.quota_usage(db_user_id)
        if session_used >= settings.ai_session_limit or day_used >= settings.ai_daily_limit:
            raise QuotaExceededError(_quota_message(settings.ai_session_limit))

        info: dict[str, Any] = {}

        def _on_attempt(cb_call_type: str, model: str, status: str, latency_ms: int, prompt_tokens: int, completion_tokens: int) -> None:
            if status == "ok" and cb_call_type == call_type:
                info.update(
                    model=model,
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )

        try:
            result = await self._chain.run(
                call_type,
                messages,
                schema,
                timeout_s=timeout_s,
                max_tokens=max_tokens,
                on_attempt=_on_attempt,
            )
        except AllModelsFailedError as exc:
            await repos.log_ai_call(db_user_id, call_type, model="-", status="error")
            raise AiUnavailableError() from exc

        await repos.log_ai_call(
            db_user_id,
            call_type,
            model=str(info.get("model", "-")),
            status="ok",
            latency_ms=int(info.get("latency_ms", 0)),
            prompt_tokens=int(info.get("prompt_tokens", 0)),
            completion_tokens=int(info.get("completion_tokens", 0)),
        )
        return result
