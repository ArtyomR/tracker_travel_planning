"""Юнит-тесты чистой логики анкеты (app.services.survey_service)."""
from __future__ import annotations

from typing import Any

from app.services import survey_service as ss

# Ключи контракта answers (строго эти, порядок не важен).
CONTRACT_KEYS = {
    "destination_mode",
    "destination",
    "region",
    "duration_days",
    "budget",
    "composition",
    "interests",
    "pace",
    "wishes",
}


def full_answers(**overrides: Any) -> dict[str, Any]:
    """Полная валидная анкета с возможностью переопределить поля."""
    answers = ss.initial_answers()
    answers.update(
        {
            "destination_mode": "specific",
            "destination": "Токио",
            "duration_days": 7,
            "budget": "50-100k",
            "composition": "couple",
            "interests": ["food", "architecture"],
            "pace": "moderate",
            "wishes": None,
        }
    )
    answers.update(overrides)
    return answers


# --- Контракт и адаптивность ---------------------------------------------------


def test_initial_answers_contract() -> None:
    answers = ss.initial_answers()
    assert set(answers) == CONTRACT_KEYS
    assert answers["interests"] == []
    assert ss.validate(answers)  # пустая анкета содержит ошибки


def test_region_step_adaptive() -> None:
    suggest = {"destination_mode": "suggest"}
    specific = {"destination_mode": "specific"}
    assert ss.is_step_required("region", suggest)
    assert not ss.is_step_required("region", specific)
    # Остальные шаги обязательны в обоих режимах.
    for step in ("destination", "duration", "budget", "composition", "interests", "pace", "wishes"):
        assert ss.is_step_required(step, specific)


def test_visible_steps_adaptive() -> None:
    suggest = {"destination_mode": "suggest"}
    specific = {"destination_mode": "specific"}
    assert len(ss.visible_steps(suggest)) == 8
    assert len(ss.visible_steps(specific)) == 7


# --- Навигация next/prev --------------------------------------------------------


def test_next_step_adaptive() -> None:
    suggest = {"destination_mode": "suggest"}
    specific = {"destination_mode": "specific"}
    assert ss.next_step("destination", suggest) == "region"
    assert ss.next_step("destination", specific) == "duration"
    assert ss.next_step("region", suggest) == "duration"
    assert ss.next_step("wishes", suggest) is None  # конец анкеты
    assert ss.next_step("неизвестный_шаг", suggest) is None


def test_prev_step_adaptive() -> None:
    suggest = {"destination_mode": "suggest"}
    specific = {"destination_mode": "specific"}
    assert ss.prev_step("duration", suggest) == "region"
    assert ss.prev_step("duration", specific) == "destination"
    assert ss.prev_step("destination", suggest) is None  # первый шаг
    assert ss.prev_step("неизвестный_шаг", suggest) is None


def test_full_chain_suggest_mode() -> None:
    answers = {"destination_mode": "suggest"}
    chain = [
        "destination",
        "region",
        "duration",
        "budget",
        "composition",
        "interests",
        "pace",
        "wishes",
    ]
    step = "destination"
    for expected in chain[1:]:
        step = ss.next_step(step, answers)
        assert step == expected
    # Обратный проход по всей цепочке.
    for i in range(1, len(chain)):
        assert ss.prev_step(chain[i], answers) == chain[i - 1]


# --- apply_answer -----------------------------------------------------------------


def test_apply_destination_mode_and_region_reset() -> None:
    answers = ss.apply_answer(ss.initial_answers(), "destination", "suggest")
    assert answers["destination_mode"] == "suggest"
    assert answers["destination"] is None
    answers = ss.apply_answer(answers, "region", "warm")
    assert answers["region"] == "warm"
    # Смена режима на конкретное направление сбрасывает регион (он только для suggest).
    answers = ss.apply_answer(answers, "destination", "Париж")
    assert answers["destination_mode"] == "specific"
    assert answers["destination"] == "Париж"
    assert answers["region"] is None
    # Исходный словарь не мутирует.
    assert ss.apply_answer(answers, "destination", "Рим")["destination"] == "Рим"
    assert answers["destination"] == "Париж"


def test_apply_duration_presets_and_custom() -> None:
    answers = ss.initial_answers()
    assert ss.apply_answer(answers, "duration", "3-5")["duration_days"] == 4  # середина диапазона
    assert ss.apply_answer(answers, "duration", "7")["duration_days"] == 7
    assert ss.apply_answer(answers, "duration", "10-14")["duration_days"] == 12
    assert ss.apply_answer(answers, "duration", "9")["duration_days"] == 9
    assert ss.apply_answer(answers, "duration", "abc")["duration_days"] is None
    assert ss.apply_answer(answers, "duration", None)["duration_days"] is None


def test_apply_interests_toggle() -> None:
    answers = ss.initial_answers()
    answers = ss.apply_answer(answers, "interests", "food")
    answers = ss.apply_answer(answers, "interests", "beach")
    # Канонический порядок хранения: beach раньше food.
    assert answers["interests"] == ["beach", "food"]
    # Повторный клик снимает выбор.
    answers = ss.apply_answer(answers, "interests", "beach")
    assert answers["interests"] == ["food"]
    # Недопустимое значение игнорируется.
    answers = ss.apply_answer(answers, "interests", "космос")
    assert answers["interests"] == ["food"]


def test_apply_wishes_and_skip() -> None:
    answers = ss.apply_answer(ss.initial_answers(), "wishes", "  без ночных переездов ")
    assert answers["wishes"] == "без ночных переездов"  # текст обрезается
    answers = ss.apply_answer(answers, "wishes", "skip")
    assert answers["wishes"] is None
    answers = ss.apply_answer(answers, "wishes", "")
    assert answers["wishes"] is None


def test_apply_single_choice_values() -> None:
    answers = ss.initial_answers()
    assert ss.apply_answer(answers, "region", "mountains")["region"] == "mountains"
    assert ss.apply_answer(answers, "region", "плохое")["region"] is None
    assert ss.apply_answer(answers, "budget", "unlimited")["budget"] == "unlimited"
    assert ss.apply_answer(answers, "budget", "плохое")["budget"] is None
    assert ss.apply_answer(answers, "composition", "family")["composition"] == "family"
    assert ss.apply_answer(answers, "pace", "relaxed")["pace"] == "relaxed"
    assert ss.apply_answer(answers, "pace", "плохое")["pace"] is None


# --- validate ----------------------------------------------------------------------


def test_validate_incomplete_reports_errors() -> None:
    errors = ss.validate(ss.initial_answers())
    assert errors, "на пустой анкете должен быть непустой список ошибок"
    joined = " ".join(errors)
    assert "направление" in joined.lower()
    assert "длительность" in joined.lower()
    assert "бюджет" in joined.lower()
    assert "состав" in joined.lower()
    assert "интерес" in joined.lower()
    assert "темп" in joined.lower()


def test_validate_complete_ok() -> None:
    assert ss.validate(full_answers()) == []
    # suggest-режим без конкретного destination тоже валиден.
    suggest = full_answers(destination_mode="suggest", destination=None, region="any")
    assert ss.validate(suggest) == []


def test_validate_specific_mode_requires_destination() -> None:
    assert ss.validate(full_answers(destination="   "))  # пробелы — нет направления


def test_validate_duration_range() -> None:
    assert ss.validate(full_answers(duration_days=0))
    assert ss.validate(full_answers(duration_days=31))
    assert ss.validate(full_answers(duration_days=None))
    assert ss.validate(full_answers(duration_days=True))  # bool — не число дней
    assert ss.validate(full_answers(duration_days=1)) == []
    assert ss.validate(full_answers(duration_days=30)) == []


def test_validate_bad_interests() -> None:
    assert ss.validate(full_answers(interests=[]))
    assert ss.validate(full_answers(interests=["плохой"]))


# --- finalize / сериализация ---------------------------------------------------------


def test_finalize_contract() -> None:
    # region очищается вне suggest-режима; интересы приводятся к каноническому порядку.
    answers = full_answers(
        destination_mode="specific",
        region="warm",
        interests=["food", "beach", "плохой"],
        destination="  Рим  ",
        wishes="  без виз  ",
    )
    data = ss.finalize_answers(answers)
    assert set(data) == CONTRACT_KEYS
    assert data["region"] is None
    assert data["interests"] == ["beach", "food"]
    assert data["destination"] == "Рим"
    assert data["wishes"] == "без виз"
    # В suggest-режиме регион сохраняется.
    suggest = ss.finalize_answers(full_answers(destination_mode="suggest", destination=None, region="city"))
    assert suggest["region"] == "city"


# --- format_summary и русские подписи ---------------------------------------------------


def test_human_labels() -> None:
    assert ss.human_budget("lt50k") == "до 50 тыс ₽"
    assert ss.human_budget("unlimited") == "не ограничен"
    assert ss.human_budget(None) == "—"
    assert ss.human_composition("solo") == "Один"
    assert ss.human_composition("family") == "Семья с детьми"
    assert ss.human_composition("bad") == "—"
    assert ss.human_pace("intense") == "насыщенный"
    assert ss.human_pace("relaxed") == "спокойный"
    assert ss.human_pace(None) == "—"


def test_format_summary_specific() -> None:
    text = ss.format_summary(full_answers(wishes="без виз"))
    assert "Токио" in text
    assert "7" in text
    assert "50–100 тыс ₽" in text
    assert "Пара" in text
    assert "Гастрономия" in text
    assert "умеренный" in text
    assert "без виз" in text


def test_format_summary_suggest_mode() -> None:
    text = ss.format_summary(full_answers(destination_mode="suggest", destination=None, region="warm"))
    assert "предложим варианты" in text
    assert "Тёплые моря" in text


def test_format_summary_escapes_html() -> None:
    text = ss.format_summary(full_answers(destination="<b>XSS</b>", wishes="<i>теги</i>"))
    assert "<b>XSS</b>" not in text
    assert "<i>теги</i>" not in text
    assert "&lt;b&gt;XSS&lt;/b&gt;" in text
