"""Юнит-тесты чистой логики маршрутов/концепций (app.services.trip_service).

Данные — валидные DayPlan.model_dump() (§5.4 spec.md) + ключ "note" (заметка
пользователя, хендлеры этапа 3).
"""
from __future__ import annotations

from typing import Any

import pytest

from app.ai.schemas import DayPlan, SelectionResult
from app.services import trip_service as ts


def make_slot(title: str = "Эрмитаж", description: str = "Главная сокровищница.", cost: str = "~1 500 ₽") -> dict[str, Any]:
    return {"title": title, "description": description, "cost": cost}


def make_day(n: int = 1, title: str = "Знакомство с городом", **overrides: Any) -> dict[str, Any]:
    day = DayPlan(
        day_number=n,
        title=title,
        slots={"morning": make_slot(), "afternoon": make_slot(), "evening": make_slot()},
        day_budget_note="~4 500 ₽",
    ).model_dump()
    day.update(overrides)
    return day


def make_days(*numbers: int) -> list[dict[str, Any]]:
    return [make_day(n) for n in numbers]


def make_concept(**overrides: Any) -> dict[str, Any]:
    concept = {
        "title": "Путешествие по Китаю",
        "destination": "Китай: Пекин, Сиань",
        "why_fit": "Насыщенная культура и кухня.",
        "budget_estimate": "70–90 тыс ₽ на человека",
        "best_season": "апрель–октябрь",
    }
    concept.update(overrides)
    return concept


# --- format_day -------------------------------------------------------------------


def test_format_day_slots_and_budget() -> None:
    days = make_days(1, 2)
    text = ts.format_day(days, 2)
    assert "День 2 из 2" in text
    assert "🌅 Утро" in text
    assert "☀️ День" in text
    assert "🌙 Вечер" in text
    assert "Эрмитаж" in text
    assert "~1 500 ₽" in text
    assert "~4 500 ₽" in text
    assert "Ориентировочные расходы за день" in text
    assert "оценка приблизительная" in text


def test_format_day_note_shown_when_present() -> None:
    days = [make_day(1, note="Ужин с друзьями в 19:00")]
    text = ts.format_day(days, 1)
    assert "📝 Заметка: Ужин с друзьями в 19:00" in text

    days_without = [make_day(1)]
    assert "Заметка" not in ts.format_day(days_without, 1)


def test_format_day_escapes_html_in_ai_data() -> None:
    days = [make_day(1, title="<b>Опасный</b> заголовок & co", note="<i>заметка</i>")]
    text = ts.format_day(days, 1)
    assert "<b>Опасный</b>" not in text
    assert "&lt;b&gt;Опасный&lt;/b&gt;" in text
    assert "&amp; co" in text
    assert "&lt;i&gt;заметка&lt;/i&gt;" in text


def test_format_day_truncates_oversized() -> None:
    days = [make_day(1, title="Очень длинный день", slots={
        "morning": make_slot(description="х" * 6000),
        "afternoon": make_slot(),
        "evening": make_slot(),
    })]
    text = ts.format_day(days, 1)
    assert len(text) <= 4096
    assert "сокращён" in text


# --- day_bounds -------------------------------------------------------------------


def test_day_bounds() -> None:
    assert ts.day_bounds(make_days(1, 2, 3), 2) == (1, 3)
    assert ts.day_bounds(make_days(1), 1) == (1, 1)
    # Пустой маршрут — защита от падения навигации.
    assert ts.day_bounds([], 5) == (5, 5)


# --- apply_note -------------------------------------------------------------------


def test_apply_note_adds_and_replaces_immutably() -> None:
    days = make_days(1, 2)
    snapshot = [dict(d) for d in days]

    updated = ts.apply_note(days, 2, "  Взять зонтик  ")
    assert updated[2 - 1]["note"] == "Взять зонтик"  # заметка добавлена в день 2
    assert "note" not in updated[0]
    assert days == snapshot  # исходный список не изменён

    replaced = ts.apply_note(updated, 2, "Новый текст")
    assert replaced[1]["note"] == "Новый текст"
    assert updated[1]["note"] == "Взять зонтик"  # прежний список тоже не тронут

    cleared = ts.apply_note(replaced, 2, "   ")
    assert "note" not in cleared[1]


# --- replace_slot_item ------------------------------------------------------------


def test_replace_slot_item_replaces_only_target_slot() -> None:
    days = make_days(1, 2)
    new_item = {"title": "Парк Гуэля", "description": "Шедевр Гауди.", "cost": "~900 ₽"}

    updated = ts.replace_slot_item(days, 2, "afternoon", new_item, "Меньше очередей днём")

    assert updated[1]["slots"]["afternoon"]["title"] == "Парк Гуэля"
    assert updated[1]["replace_rationale"] == "Меньше очередей днём"
    # День 1 и остальные слоты дня 2 не тронуты.
    assert updated[0]["slots"]["afternoon"]["title"] == "Эрмитаж"
    assert updated[1]["slots"]["morning"]["title"] == "Эрмитаж"
    assert days[1]["slots"]["afternoon"]["title"] == "Эрмитаж"  # исходный не изменён


def test_replace_slot_item_rejects_bad_slot() -> None:
    with pytest.raises(ValueError):
        ts.replace_slot_item(make_days(1), 1, "night", make_slot(), "")


# --- replace_day ------------------------------------------------------------------


def test_replace_day_swaps_by_day_number() -> None:
    days = ts.apply_note(make_days(1, 2), 2, "старая заметка")
    fresh = make_day(2, title="Совершенно новый день")

    updated = ts.replace_day(days, fresh)
    assert updated[1]["title"] == "Совершенно новый день"
    assert updated[1]["day_number"] == 2
    assert "note" not in updated[1]  # заметка старого дня не переносится
    assert updated[0]["title"] == "Знакомство с городом"
    assert days[1]["title"] == "Знакомство с городом"  # исходный не изменён


def test_replace_day_unknown_number_raises() -> None:
    with pytest.raises(ValueError):
        ts.replace_day(make_days(1), make_day(9))


# --- trip_to_meta -----------------------------------------------------------------


def test_trip_to_meta() -> None:
    answers = {"destination": "Китай"}
    meta = ts.trip_to_meta(answers, make_concept())
    assert meta == {
        "title": "Путешествие по Китаю",
        "destination": "Китай: Пекин, Сиань",
        "summary": "Насыщенная культура и кухня.",
        "budget_estimate": "70–90 тыс ₽ на человека",
    }
    # Нет destination у концепта — берём из анкеты.
    meta2 = ts.trip_to_meta(answers, make_concept(destination=""))
    assert meta2["destination"] == "Китай"


# --- format_concepts / format_concept_card ----------------------------------------


def test_format_concept_card_contains_all_fields() -> None:
    text = ts.format_concept_card(make_concept(), 1)
    assert "1. Путешествие по Китаю" in text
    assert "📍 Китай: Пекин, Сиань" in text
    assert "Насыщенная культура и кухня." in text
    assert "70–90 тыс ₽ на человека" in text
    assert "оценка приблизительная" in text
    assert "апрель–октябрь" in text


def test_format_concepts_lists_all_cards_and_escapes() -> None:
    result = SelectionResult.model_validate(
        {"concepts": [make_concept(title="<Китай> & «Поднебесная»"), make_concept(title="Япония")]}
    )
    text = ts.format_concepts(result)
    assert "&lt;Китай&gt; &amp; «Поднебесная»" in text
    assert "<Китай>" not in text
    assert "Япония" in text
    assert "<b>1. " in text and "<b>2. " in text


def test_format_concepts_truncates_oversized() -> None:
    result = SelectionResult.model_validate(
        {"concepts": [make_concept(why_fit="х" * 3000) for _ in range(3)]}
    )
    text = ts.format_concepts(result)
    assert len(text) <= 4096
    assert "не поместились" in text
