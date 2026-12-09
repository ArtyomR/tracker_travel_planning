"""Тесты промптов: сериализация анкеты, системные правила, схемы, ремонт JSON."""
from __future__ import annotations

import pytest

from app.ai import prompts


def _answers() -> dict:
    return {
        "destination_mode": "suggest",
        "destination": "",
        "region": "any",
        "duration_days": 7,
        "budget": "100-200k",
        "composition": "family",
        "interests": ["beach", "museums"],
        "pace": "relaxed",
        "wishes": "нужен отель у моря",
    }


# --- _answers_to_text --------------------------------------------------------


def test_answers_serialization_russian() -> None:
    text = prompts._answers_to_text(_answers())
    assert "семья с детьми" in text
    assert "7 дн." in text
    assert "100–200 тыс ₽" in text
    assert "пляжи" in text
    assert "музеи" in text
    assert "спокойный" in text
    assert "не важно" in text  # region=any
    assert "нужен отель у моря" in text  # wishes дословно
    assert "нет" not in text.split("Особые пожелания: ")[-1]  # пожелания не затёрты


def test_answers_specific_destination() -> None:
    answers = _answers() | {"destination_mode": "specific", "destination": "Токио"}
    text = prompts._answers_to_text(answers)
    assert "Токио" in text


def test_answers_unknown_values_safe() -> None:
    text = prompts._answers_to_text({})
    assert "не указан" in text or "не указано" in text


# --- системный промпт --------------------------------------------------------


def test_system_prompt_rules() -> None:
    system = prompts.SYSTEM_PROMPT
    assert "весь мир" in system  # подбор по всему миру
    assert "ТОЛЬКО валидный JSON" in system  # ответ только JSON
    assert "kid-friendly" in system  # family → kid-friendly
    assert "не более 2 пунктов" in system  # relaxed → ≤2 пунктов в слоте
    assert "существующ" in system  # только реально существующие места
    assert "ориентировочн" in system  # приблизительность цен/бюджета
    assert "русском языке" in system
    assert "дословно" in system  # пожелания дословно


# --- сообщения запросов -------------------------------------------------------


def test_selection_messages_structure_and_schema() -> None:
    msgs = prompts.selection_messages(_answers())
    assert [m["role"] for m in msgs] == ["system", "user"]
    user = msgs[1]["content"]
    assert "selection" in user
    assert '"concepts"' in user
    assert "budget_estimate" in user
    assert "2–3" in user
    # анкета присутствует в тексте промпта
    assert "семья с детьми" in user
    assert "нужен отель у моря" in user


def test_itinerary_messages_contains_concept_and_days() -> None:
    concept = {"title": "Крит с детьми"}
    msgs = prompts.itinerary_messages(_answers(), concept, 5)
    user = msgs[1]["content"]
    assert "itinerary" in user
    assert "5 дн." in user
    assert "Крит с детьми" in user
    assert '"days"' in user
    assert "day_budget_note" in user


def test_regen_day_messages_contains_route_context() -> None:
    days = [{"day_number": 1, "title": "Прибытие"}, {"day_number": 2, "title": "Аквапарк"}]
    msgs = prompts.regen_day_messages(_answers(), days, 2)
    user = msgs[1]["content"]
    assert "regen_day" in user
    assert "Прибытие" in user and "Аквапарк" in user  # весь маршрут как контекст
    assert "день 2" in user
    assert '"day"' in user


def test_replace_item_messages_contains_slot() -> None:
    days = [{"day_number": 1, "title": "Прибытие"}]
    msgs = prompts.replace_item_messages(_answers(), days, 1, "evening")
    user = msgs[1]["content"]
    assert "replace_item" in user
    assert "evening" in user and "вечер" in user
    assert '"item"' in user
    assert "rationale" in user


def test_replace_item_rejects_bad_slot() -> None:
    with pytest.raises(ValueError):
        prompts.replace_item_messages({}, [], 1, "night")


# --- repair_messages ---------------------------------------------------------


def test_repair_messages_appends_output_and_instruction() -> None:
    base = prompts.selection_messages(_answers())
    repair = prompts.repair_messages(base, "{broken json")
    assert len(repair) == len(base) + 2
    assert repair[: len(base)] == base
    assert repair[-2] == {"role": "assistant", "content": "{broken json"}
    assert repair[-1]["role"] == "user"
    assert "валидным JSON" in repair[-1]["content"]
