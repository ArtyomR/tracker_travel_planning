"""Тесты фолбэк-цепочки на фейковом клиенте (без реальной сети, паузы замоканы)."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.ai.fallback import AllModelsFailedError, FallbackChain
from app.ai.openrouter_client import ChatOutcome, OpenRouterError
from app.ai.prompts import repair_messages, selection_messages
from app.ai.schemas import SelectionResult

_MODELS = ["m1", "m2"]
_MESSAGES = selection_messages(
    {"destination_mode": "suggest", "duration_days": 5, "composition": "couple"}
)


def _valid_selection_raw() -> str:
    return json.dumps(
        {
            "concepts": [
                {
                    "title": "Пляжи Турции",
                    "destination": "Турция, Анталья",
                    "why_fit": "Тепло и бюджетно.",
                    "budget_estimate": "~60–80 тыс ₽ (ориентировочно)",
                    "best_season": "май–сентябрь",
                },
                {
                    "title": "Острова Греции",
                    "destination": "Греция, Крит",
                    "why_fit": "Море и кухня.",
                    "budget_estimate": "~90–110 тыс ₽ (ориентировочно)",
                    "best_season": "июнь–сентябрь",
                },
            ]
        },
        ensure_ascii=False,
    )


class FakeClient:
    """Фейковый клиент: на каждый chat() выдаёт следующую заготовку по модели."""

    def __init__(self, script: dict[str, list]) -> None:
        self.script = script
        self.calls: list[tuple[str, list[dict]]] = []

    async def chat(self, model, messages, timeout_s, max_tokens=2000, temperature=0.7):
        self.calls.append((model, messages))
        item = self.script[model].pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture(autouse=True)
def delays(monkeypatch):
    """Замоканный asyncio.sleep: бэкофф мгновенный, но паузы фиксируются."""
    recorded: list[float] = []

    async def fake_sleep(delay: float) -> None:
        recorded.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    return recorded


# --- сценарий (a): 429 → сразу следующая модель -------------------------------


async def test_429_moves_to_next_model_without_retry(delays) -> None:
    client = FakeClient(
        {
            "m1": [OpenRouterError("rate limited", status_code=429)],
            "m2": [ChatOutcome(_valid_selection_raw(), "m2", 11, 22, 120)],
        }
    )
    result = await FallbackChain(client, _MODELS).run("selection", _MESSAGES, SelectionResult, timeout_s=10)
    assert isinstance(result, SelectionResult)
    assert result.concepts[1].title == "Острова Греции"
    assert [m for m, _ in client.calls] == ["m1", "m2"]  # 429 — без повтора
    assert delays == []


# --- сценарий (b): retryable-сбой → 1 повтор → следующая модель ---------------


@pytest.mark.parametrize("status_code", [408, 500, 503, None])
async def test_retryable_then_retry_then_next_model(status_code, delays) -> None:
    client = FakeClient(
        {
            "m1": [
                OpenRouterError("fail", status_code=status_code),
                OpenRouterError("fail", status_code=status_code),
            ],
            "m2": [ChatOutcome(_valid_selection_raw(), "m2", 5, 6, 80)],
        }
    )
    result = await FallbackChain(client, _MODELS).run("selection", _MESSAGES, SelectionResult, timeout_s=10)
    assert isinstance(result, SelectionResult)
    assert [m for m, _ in client.calls] == ["m1", "m1", "m2"]  # повтор той же модели
    assert delays == [2.0]  # экспоненциальный бэкофф: 2 с → (4 с на второй повтор)


@pytest.mark.parametrize("status_code", [400, 401, 402, 403, 404])
async def test_client_errors_move_to_next_model_immediately(status_code, delays) -> None:
    client = FakeClient(
        {
            "m1": [OpenRouterError("client error", status_code=status_code)],
            "m2": [ChatOutcome(_valid_selection_raw(), "m2", 5, 6, 80)],
        }
    )
    result = await FallbackChain(client, _MODELS).run("selection", _MESSAGES, SelectionResult, timeout_s=10)
    assert isinstance(result, SelectionResult)
    assert [m for m, _ in client.calls] == ["m1", "m2"]  # не-retryable — без повтора
    assert delays == []


# --- сценарий (c): невалидный JSON → ремонт → успех ---------------------------


async def test_invalid_json_repaired_with_fence_stripped(delays) -> None:
    fenced = f"```json\n{_valid_selection_raw()}\n```"
    client = FakeClient(
        {
            "m1": [
                ChatOutcome("Это не JSON, просто текст.", "m1", 10, 10, 40),
                ChatOutcome(fenced, "m1", 12, 14, 55),  # ремонт вернул JSON в markdown
            ]
        }
    )
    result = await FallbackChain(client, ["m1"]).run("selection", _MESSAGES, SelectionResult, timeout_s=10)
    assert isinstance(result, SelectionResult)
    assert len(result.concepts) == 2
    # второй вызов — ремонт: assistant(raw_output) + инструкция
    assert client.calls[1][1] == repair_messages(_MESSAGES, "Это не JSON, просто текст.")


async def test_repair_failure_moves_to_next_model() -> None:
    client = FakeClient(
        {
            "m1": [
                ChatOutcome("мусор 1", "m1", 1, 1, 5),
                ChatOutcome("мусор 2", "m1", 1, 1, 5),  # ремонт тоже невалиден
            ],
            "m2": [ChatOutcome(_valid_selection_raw(), "m2", 11, 22, 120)],
        }
    )
    result = await FallbackChain(client, _MODELS).run("selection", _MESSAGES, SelectionResult, timeout_s=10)
    assert isinstance(result, SelectionResult)
    assert [m for m, _ in client.calls] == ["m1", "m1", "m2"]


# --- сценарий (d): все модели исчерпаны ---------------------------------------


async def test_all_models_failed_raises_with_summary() -> None:
    client = FakeClient(
        {
            "m1": [OpenRouterError("client error", status_code=400)],
            "m2": [ChatOutcome("мусор 1", "m2", 1, 1, 5), ChatOutcome("мусор 2", "m2", 1, 1, 5)],
        }
    )
    with pytest.raises(AllModelsFailedError) as exc_info:
        await FallbackChain(client, _MODELS).run("selection", _MESSAGES, SelectionResult, timeout_s=10)
    assert "m1" in exc_info.value.summary
    assert "m2" in exc_info.value.summary
    assert [m for m, _ in client.calls] == ["m1", "m2", "m2"]


async def test_empty_models_chain_raises() -> None:
    client = FakeClient({})
    with pytest.raises(AllModelsFailedError):
        await FallbackChain(client, []).run("selection", _MESSAGES, SelectionResult, timeout_s=10)
    assert client.calls == []


# --- сценарий (e): колбэк on_attempt -----------------------------------------


async def test_on_attempt_statuses_and_numbers(delays) -> None:
    events: list[tuple[str, str, str, int, int, int]] = []

    def on_attempt(call_type, model, status, latency_ms, prompt_tokens, completion_tokens) -> None:
        events.append((call_type, model, status, latency_ms, prompt_tokens, completion_tokens))

    client = FakeClient(
        {
            "m1": [
                ChatOutcome("не JSON", "m1", 7, 8, 40),       # невалидный JSON
                OpenRouterError("boom", status_code=500),     # ремонт: 5xx
                OpenRouterError("boom", status_code=500),     # повтор: снова 5xx
            ],
            "m2": [ChatOutcome(_valid_selection_raw(), "m2", 11, 22, 120)],
        }
    )
    chain = FallbackChain(client, _MODELS, on_attempt=on_attempt)
    result = await chain.run("selection", _MESSAGES, SelectionResult, timeout_s=10)
    assert isinstance(result, SelectionResult)
    assert [e[:3] for e in events] == [
        ("selection", "m1", "error"),  # невалидный JSON
        ("selection", "m1", "error"),  # ремонт: 5xx
        ("selection", "m1", "error"),  # повтор: снова 5xx
        ("selection", "m2", "ok"),     # итоговый успех
    ]
    # у невалидного JSON известны латентность и токены ответа
    assert events[0][3:] == (40, 7, 8)
    # у итогового успеха — данные успешного вызова
    assert events[-1][3:] == (120, 11, 22)
    assert delays == [2.0]


async def test_on_attempt_exceptions_are_swallowed(delays) -> None:
    def boom(*args) -> None:
        raise RuntimeError("callback crashed")

    client = FakeClient({"m1": [ChatOutcome(_valid_selection_raw(), "m1", 1, 1, 5)]})
    result = await FallbackChain(client, ["m1"], on_attempt=boom).run(
        "selection", _MESSAGES, SelectionResult, timeout_s=10
    )
    assert isinstance(result, SelectionResult)  # колбэк не сломал цепочку
