"""Чистая логика анкеты: шаги, адаптивность, валидация, сериализация (§4.1 spec.md).

Модуль не зависит от aiogram — только данные и функции. Ключи словаря answers —
контракт для БД и следующего этапа (ИИ-подбор), не менять.
"""
from __future__ import annotations

import html
from typing import Any

# --- Шаги анкеты -------------------------------------------------------------

STEP_DESTINATION = "destination"
STEP_REGION = "region"
STEP_DURATION = "duration"
STEP_BUDGET = "budget"
STEP_COMPOSITION = "composition"
STEP_INTERESTS = "interests"
STEP_PACE = "pace"
STEP_WISHES = "wishes"

#: Полный порядок шагов; шаг region включается адаптивно (см. is_step_required).
STEP_ORDER: tuple[str, ...] = (
    STEP_DESTINATION,
    STEP_REGION,
    STEP_DURATION,
    STEP_BUDGET,
    STEP_COMPOSITION,
    STEP_INTERESTS,
    STEP_PACE,
    STEP_WISHES,
)

# --- Допустимые значения (контракт answers) ----------------------------------

MODE_SUGGEST = "suggest"
MODE_SPECIFIC = "specific"

REGION_VALUES: tuple[str, ...] = ("warm", "mountains", "city", "nature", "any")
BUDGET_VALUES: tuple[str, ...] = ("lt50k", "50-100k", "100-200k", "unlimited")
COMPOSITION_VALUES: tuple[str, ...] = ("solo", "couple", "family", "group")
PACE_VALUES: tuple[str, ...] = ("intense", "moderate", "relaxed")
ALLOWED_INTERESTS: tuple[str, ...] = (
    "beach",
    "nature",
    "architecture",
    "museums",
    "food",
    "active",
    "shopping",
    "nightlife",
)

#: Пресеты длительности → число дней (§4.1; для диапазонов берём середину).
DURATION_PRESETS: dict[str, int] = {"3-5": 4, "7": 7, "10-14": 12}
DURATION_MIN = 1
DURATION_MAX = 30

# --- Вопросы шагов (тексты для пользователя) ---------------------------------

STEP_PROMPTS: dict[str, str] = {
    STEP_DESTINATION: (
        "🌍 <b>Куда хочется?</b>\n\n"
        "Нажмите «Предложи варианты» — подберу направление под ваши ответы, — "
        "или напишите страну/город текстом."
    ),
    STEP_REGION: "🗺 <b>Какой климат или регион ближе?</b>",
    STEP_DURATION: "📅 <b>Сколько дней планируете поездку?</b>",
    STEP_BUDGET: "💰 <b>Бюджет на человека</b> <i>(без учёта билетов)</i>",
    STEP_COMPOSITION: "👥 <b>Кто едет?</b>",
    STEP_INTERESTS: "✨ <b>Что вам интересно?</b>\n\nМожно выбрать несколько вариантов, затем — «Готово».",
    STEP_PACE: "⏱ <b>Какой темп отдыха предпочитаете?</b>",
    STEP_WISHES: (
        "📝 <b>Особые пожелания</b>\n\n"
        "Напишите свободным текстом (визы, дети, здоровье, «без ночных переездов» и т.п.) "
        "или нажмите «Пропустить»."
    ),
}

# --- Русские подписи (для резюме анкеты) --------------------------------------

_HUMAN_REGION: dict[str | None, str] = {
    "warm": "Тёплые моря",
    "mountains": "Горы",
    "city": "Города и культура",
    "nature": "Природа",
    "any": "не важно",
    None: "не важно",
}

HUMAN_INTERESTS: dict[str, str] = {
    "beach": "Пляж",
    "nature": "Природа/хайкинг",
    "architecture": "Архитектура",
    "museums": "Музеи",
    "food": "Гастрономия",
    "active": "Активный отдых",
    "shopping": "Шопинг",
    "nightlife": "Ночная жизнь",
}

_HUMAN_BUDGET: dict[str, str] = {
    "lt50k": "до 50 тыс ₽",
    "50-100k": "50–100 тыс ₽",
    "100-200k": "100–200 тыс ₽",
    "unlimited": "не ограничен",
}

_HUMAN_COMPOSITION: dict[str, str] = {
    "solo": "Один",
    "couple": "Пара",
    "family": "Семья с детьми",
    "group": "Компания",
}

_HUMAN_PACE: dict[str, str] = {
    "intense": "насыщенный",
    "moderate": "умеренный",
    "relaxed": "спокойный",
}


# --- Контракт: создание и навигация по шагам ----------------------------------


def initial_answers() -> dict[str, Any]:
    """Пустая анкета (ключи — контракт для сохранения и этапа 3)."""
    return {
        "destination_mode": None,
        "destination": None,
        "region": None,
        "duration_days": None,
        "budget": None,
        "composition": None,
        "interests": [],
        "pace": None,
        "wishes": None,
    }


def is_step_required(step: str, answers: dict[str, Any]) -> bool:
    """Адаптивность (§4.1): шаг региона — только в режиме «Предложи варианты»."""
    if step == STEP_REGION:
        return answers.get("destination_mode") == MODE_SUGGEST
    return step in STEP_ORDER


def visible_steps(answers: dict[str, Any]) -> list[str]:
    """Шаги, которые увидит пользователь с текущими ответами (для прогресса)."""
    return [s for s in STEP_ORDER if is_step_required(s, answers)]


def next_step(step: str, answers: dict[str, Any]) -> str | None:
    """Следующий шаг с учётом адаптивности; None — анкета завершена."""
    try:
        idx = STEP_ORDER.index(step)
    except ValueError:
        return None
    for candidate in STEP_ORDER[idx + 1 :]:
        if is_step_required(candidate, answers):
            return candidate
    return None


def prev_step(step: str, answers: dict[str, Any]) -> str | None:
    """Предыдущий шаг (для «⬅️ Назад»); None — это первый шаг."""
    try:
        idx = STEP_ORDER.index(step)
    except ValueError:
        return None
    for candidate in reversed(STEP_ORDER[:idx]):
        if is_step_required(candidate, answers):
            return candidate
    return None


# --- Контракт: применение ответа ----------------------------------------------


def apply_answer(answers: dict[str, Any], step: str, value: Any) -> dict[str, Any]:
    """Применить ответ шага; возвращает НОВЫЙ словарь (исходный не меняется)."""
    data = dict(answers)

    if step == STEP_DESTINATION:
        text = (str(value) if value is not None else "").strip()
        if text == MODE_SUGGEST:
            data["destination_mode"] = MODE_SUGGEST
            data["destination"] = None
        else:
            data["destination_mode"] = MODE_SPECIFIC
            data["destination"] = text or None
        # Регион имеет смысл только в режиме «предложи варианты» — сбрасываем.
        data["region"] = None

    elif step == STEP_REGION:
        data["region"] = value if value in REGION_VALUES else None

    elif step == STEP_DURATION:
        if value in DURATION_PRESETS:
            data["duration_days"] = DURATION_PRESETS[value]
        else:
            try:
                data["duration_days"] = int(str(value).strip())
            except (TypeError, ValueError):
                data["duration_days"] = None

    elif step == STEP_BUDGET:
        data["budget"] = value if value in BUDGET_VALUES else None

    elif step == STEP_COMPOSITION:
        data["composition"] = value if value in COMPOSITION_VALUES else None

    elif step == STEP_INTERESTS:
        # Toggle: клик по выбранному интересу снимает его.
        if value in ALLOWED_INTERESTS:
            picked = list(data.get("interests") or [])
            if value in picked:
                picked.remove(value)
            else:
                picked.append(value)
            # Храним в каноническом порядке — стабильная сериализация.
            data["interests"] = [i for i in ALLOWED_INTERESTS if i in picked]

    elif step == STEP_PACE:
        data["pace"] = value if value in PACE_VALUES else None

    elif step == STEP_WISHES:
        text = (str(value) if value is not None else "").strip()
        skipped = not text or text.lower() in {"skip", "пропустить"}
        data["wishes"] = None if skipped else text

    return data


# --- Контракт: валидация и сериализация ---------------------------------------


def validate(answers: dict[str, Any]) -> list[str]:
    """Список ошибок анкеты на русском; пустой список — анкета валидна."""
    errors: list[str] = []
    mode = answers.get("destination_mode")

    if mode not in (MODE_SPECIFIC, MODE_SUGGEST):
        errors.append("Не выбрано: конкретное направление или «Предложи варианты».")
    elif mode == MODE_SPECIFIC and not str(answers.get("destination") or "").strip():
        errors.append("Не указано направление (страна или город).")
    elif mode == MODE_SUGGEST:
        region = answers.get("region")
        if region is not None and region not in REGION_VALUES:
            errors.append("Некорректное значение региона.")

    days = answers.get("duration_days")
    if isinstance(days, bool) or not isinstance(days, int) or not (DURATION_MIN <= days <= DURATION_MAX):
        errors.append(f"Длительность должна быть числом от {DURATION_MIN} до {DURATION_MAX}.")

    if answers.get("budget") not in BUDGET_VALUES:
        errors.append("Не выбран бюджет.")
    if answers.get("composition") not in COMPOSITION_VALUES:
        errors.append("Не выбран состав путешественников.")

    interests = answers.get("interests") or []
    if not interests:
        errors.append("Выберите хотя бы один интерес.")
    elif any(i not in ALLOWED_INTERESTS for i in interests):
        errors.append("В интересах есть недопустимые значения.")

    if answers.get("pace") not in PACE_VALUES:
        errors.append("Не выбран темп.")

    wishes = answers.get("wishes")
    if wishes is not None and not str(wishes).strip():
        errors.append("Некорректный текст пожеланий.")

    return errors


def finalize_answers(answers: dict[str, Any]) -> dict[str, Any]:
    """Приводит анкету к контракту перед сохранением (сериализация)."""
    data = dict(answers)
    if data.get("destination_mode") != MODE_SUGGEST:
        data["region"] = None  # контракт: region заполняется только для «предложи варианты»
    picked = data.get("interests") or []
    data["interests"] = [i for i in ALLOWED_INTERESTS if i in picked]
    destination = data.get("destination")
    data["destination"] = str(destination).strip() if destination else None
    wishes = data.get("wishes")
    data["wishes"] = str(wishes).strip() if wishes else None
    return data


# --- Контракт: русские подписи и резюме ----------------------------------------


def human_budget(v: str | None) -> str:
    """Русская подпись бюджета."""
    return _HUMAN_BUDGET.get(v, "—")


def human_composition(v: str | None) -> str:
    """Русская подпись состава."""
    return _HUMAN_COMPOSITION.get(v, "—")


def human_pace(v: str | None) -> str:
    """Русская подпись темпа."""
    return _HUMAN_PACE.get(v, "—")


def human_region(v: str | None) -> str:
    """Русская подпись региона (служебная, для format_summary)."""
    return _HUMAN_REGION.get(v, "—")


def format_summary(answers: dict[str, Any]) -> str:
    """Резюме анкеты для сообщения (HTML; пользовательский ввод экранируется)."""
    if answers.get("destination_mode") == MODE_SPECIFIC:
        destination = html.escape(str(answers.get("destination") or "—"))
        destination_line = f"🌍 Направление: <b>{destination}</b>"
    else:
        destination_line = (
            f"🌍 Направление: <b>предложим варианты</b> (регион: {human_region(answers.get('region'))})"
        )

    interests = ", ".join(HUMAN_INTERESTS.get(i, i) for i in (answers.get("interests") or [])) or "—"
    wishes = answers.get("wishes")
    wishes_line = html.escape(str(wishes)) if wishes else "—"

    days = answers.get("duration_days")
    days_line = days if isinstance(days, int) and not isinstance(days, bool) else "—"

    return "\n".join(
        [
            "📋 <b>Ваша анкета</b>",
            "",
            destination_line,
            f"📅 Длительность: <b>{days_line}</b>",
            f"💰 Бюджет: {human_budget(answers.get('budget'))}",
            f"👥 Состав: {human_composition(answers.get('composition'))}",
            f"✨ Интересы: {interests}",
            f"⏱ Темп: {human_pace(answers.get('pace'))}",
            f"📝 Пожелания: {wishes_line}",
        ]
    )
