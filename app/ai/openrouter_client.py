"""HTTP-клиент OpenRouter (формат OpenAI Chat Completions, §5.1 spec.md)."""
from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from app.config import get_settings

_BASE_URL = "https://openrouter.ai/api/v1"
# Атрибуция вызова приложением — хорошая практика OpenRouter.
_REFERER = "https://github.com/travel-planning-bot"
_TITLE = "Travel Planning Bot (demo)"


@dataclass
class ChatOutcome:
    """Результат одного успешного вызова модели."""

    raw_content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


class OpenRouterError(Exception):
    """Ошибка вызова OpenRouter (HTTP-статус или транспортная проблема)."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        # 429/408/5xx и сетевые сбои (status_code=None) — повторяемы; прочие 4xx — нет.
        self.retryable = status_code is None or status_code in (408, 429) or status_code >= 500


class OpenRouterClient:
    """Асинхронный клиент /chat/completions; JSON-режим с откатом на обычный."""

    def __init__(self, api_key: str | None = None, *, base_url: str = _BASE_URL) -> None:
        key = api_key if api_key is not None else get_settings().openrouter_api_key
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "HTTP-Referer": _REFERER,
                "X-Title": _TITLE,
            },
        )

    async def aclose(self) -> None:
        """Закрывает HTTP-соединения (при остановке приложения)."""
        await self._client.aclose()

    async def chat(
        self,
        model: str,
        messages: list[dict],
        timeout_s: int,
        max_tokens: int = 2000,
        temperature: float = 0.7,
    ) -> ChatOutcome:
        """Один вызов модели: сначала response_format=json_object, при HTTP 400 —
        один повтор без него (не все :free-модели умеют JSON-режим)."""
        base = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        try:
            return await self._post({**base, "response_format": {"type": "json_object"}}, timeout_s)
        except OpenRouterError as exc:
            if exc.status_code != 400:
                raise
            return await self._post(base, timeout_s)

    async def _post(self, payload: dict, timeout_s: int) -> ChatOutcome:
        started = time.perf_counter()
        try:
            response = await self._client.post("/chat/completions", json=payload, timeout=timeout_s)
        except httpx.TimeoutException as exc:
            raise OpenRouterError(f"timeout: {exc}", status_code=None) from exc
        except httpx.HTTPError as exc:
            raise OpenRouterError(f"network error: {exc}", status_code=None) from exc
        latency_ms = int((time.perf_counter() - started) * 1000)

        if response.status_code >= 400:
            raise OpenRouterError(
                f"HTTP {response.status_code}: {response.text[:300]}",
                status_code=response.status_code,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise OpenRouterError(f"invalid response JSON: {exc}", status_code=None) from exc

        usage = data.get("usage") or {}
        choices = data.get("choices") or []
        content = ""
        if choices:
            content = (choices[0].get("message") or {}).get("content") or ""
        return ChatOutcome(
            raw_content=content,
            model=str(data.get("model") or payload["model"]),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=latency_ms,
        )
