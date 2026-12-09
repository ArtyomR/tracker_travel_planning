"""Фолбэк-цепочка моделей OpenRouter (§5.2 spec.md).

Алгоритм по каждой модели цепочки: при таймауте/5xx/сетевой ошибке — один повтор
той же модели с экспоненциальной паузой 2 с → 4 с; при 429 и не-retryable 4xx —
сразу следующая модель. Ответ получен, но JSON невалиден — одна попытка ремонта
той же моделью, затем следующая модель. Все исчерпаны — AllModelsFailedError.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable

from pydantic import BaseModel

from app.ai import prompts
from app.ai.openrouter_client import ChatOutcome, OpenRouterClient, OpenRouterError

logger = logging.getLogger(__name__)

# (call_type, model, status, latency_ms, prompt_tokens, completion_tokens)
AttemptCallback = Callable[[str, str, str, int, int, int], None]

_BACKOFF_DELAYS = (2.0, 4.0)  # экспоненциальная пауза перед повтором


class AllModelsFailedError(Exception):
    """Все модели цепочки исчерпаны; summary — человекочитаемая сводка попыток."""

    def __init__(self, summary: str) -> None:
        super().__init__(summary)
        self.summary = summary


def _strip_code_fence(text: str) -> str:
    """Вырезает markdown-ограждение ```json ... ```, если модель его добавила."""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    end = stripped.rfind("```")
    body = stripped[3:] if end <= 3 else stripped[3:end]
    parts = body.split("\n", 1)
    return parts[1].strip() if len(parts) > 1 else ""


def _parse[S: BaseModel](schema: type[S], raw: str) -> S | None:
    """JSON-парсинг + валидация схемой; при любой ошибке — None."""
    try:
        return schema.model_validate(json.loads(raw))
    except (TypeError, ValueError):
        return None


class FallbackChain:
    """Последовательный перебор моделей с ретраем и ремонтом JSON (§5.2)."""

    def __init__(
        self,
        client: OpenRouterClient,
        models: list[str],
        on_attempt: AttemptCallback | None = None,
    ) -> None:
        self._client = client
        self._models = list(models)
        self._on_attempt = on_attempt

    async def run[B: BaseModel](
        self,
        call_type: str,
        messages: list[dict],
        schema: type[B],
        timeout_s: int,
        max_tokens: int = 2000,
        on_attempt: AttemptCallback | None = None,
    ) -> B:
        """Возвращает валидированный схемой результат; все модели исчерпаны — исключение.

        on_attempt — колбэк этой конкретной операции (переопределяет колбэк
        экземпляра): безопасно при параллельных запросах разных пользователей.
        """
        callback = on_attempt if on_attempt is not None else self._on_attempt
        attempts: list[str] = []
        for model in self._models:
            outcome = await self._call_with_retry(
                call_type, model, messages, timeout_s, max_tokens, attempts, callback
            )
            if outcome is None:
                continue
            parsed = _parse(schema, _strip_code_fence(outcome.raw_content))
            if parsed is None:
                self._notify(callback, call_type, model, "error", outcome.latency_ms, outcome.prompt_tokens, outcome.completion_tokens)
                attempts.append(f"{model}: invalid JSON")
                # Одна попытка ремонта той же моделью (§5.4).
                repair = prompts.repair_messages(messages, outcome.raw_content)
                outcome = await self._call_with_retry(
                    call_type, model, repair, timeout_s, max_tokens, attempts, callback
                )
                if outcome is None:
                    continue
                parsed = _parse(schema, _strip_code_fence(outcome.raw_content))
                if parsed is None:
                    self._notify(callback, call_type, model, "error", outcome.latency_ms, outcome.prompt_tokens, outcome.completion_tokens)
                    attempts.append(f"{model}: invalid JSON после ремонта")
                    continue
            self._notify(callback, call_type, model, "ok", outcome.latency_ms, outcome.prompt_tokens, outcome.completion_tokens)
            return parsed
        raise AllModelsFailedError("; ".join(attempts) or "цепочка моделей пуста")

    async def _call_with_retry(
        self,
        call_type: str,
        model: str,
        messages: list[dict],
        timeout_s: int,
        max_tokens: int,
        attempts: list[str],
        callback: AttemptCallback | None,
    ) -> ChatOutcome | None:
        """Один вызов с одним повтором при таймауте/5xx/сети; None — модель не ответила."""
        delays = iter(_BACKOFF_DELAYS)
        for attempt_no in range(2):
            try:
                return await self._client.chat(model, messages, timeout_s=timeout_s, max_tokens=max_tokens)
            except OpenRouterError as exc:
                self._notify(callback, call_type, model, "error")
                attempts.append(f"{model}: {exc}")
                # 429 и не-retryable 4xx — сразу следующая модель, без повтора.
                if attempt_no == 1 or not exc.retryable or exc.status_code == 429:
                    return None
                await asyncio.sleep(next(delays, 4.0))

    def _notify(
        self,
        callback: AttemptCallback | None,
        call_type: str,
        model: str,
        status: str,
        latency_ms: int = 0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> None:
        """Колбэк каждой попытки; исключение колбэка не ломает цепочку."""
        if callback is None:
            return
        try:
            callback(call_type, model, status, latency_ms, prompt_tokens, completion_tokens)
        except Exception:
            logger.exception("on_attempt callback failed")
