"""Чистая логика этапа 3: карточки концепций, дни маршрута, правки дней (§4.2–4.4).

Модуль не зависит от aiogram — только данные и функции. Структура дня — dict в
формате DayPlan.model_dump() (§5.4 spec.md); заметка пользователя хранится как
ключ "note" в словаре дня (ИИ её не трогает). Все данные ИИ/пользователя перед
вставкой в HTML-сообщения экранируются html.escape.
"""
from __future__ import annotations

import html
from typing import Any

from app.ai.schemas import SelectionResult

#: Практический лимит длины сообщения (Telegram — 4096, берём с запасом).
MAX_MESSAGE_LEN = 4000

#: Порядок и подписи слотов дня (§4.3).
SLOT_LABELS: dict[str, str] = {
    "morning": "🌅 Утро",
    "afternoon": "☀️ День",
    "evening": "🌙 Вечер",
}

_BUDGET_NOTE = "оценка приблизительная"
_TRUNCATED_NOTE = "\n\n<i>… Текст сокращён: сообщение слишком длинное.</i>"


# --- Вспомогательные ------------------------------------------------------------


def _truncate(text: str, limit: int = MAX_MESSAGE_LEN) -> str:
    """Обрезать сообщение до лимита Telegram по границе строки (теги построчные)."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    nl = cut.rfind("\n")
    if nl > limit // 2:  # не отрезаем слишком мало
        cut = cut[:nl]
    return cut.rstrip() + _TRUNCATED_NOTE


def _day_by_number(days: list[dict[str, Any]], day_number: int) -> dict[str, Any]:
    """Найти день по номеру; ValueError — если дня нет (вызывающий код проверяет границы)."""
    for day in days:
        if day.get("day_number") == day_number:
            return day
    raise ValueError(f"День {day_number} не найден в маршруте")


# --- Карточки концепций (§4.2) ---------------------------------------------------


def format_concept_card(concept: dict[str, Any], index: int) -> str:
    """Карточка одной концепции: название, направление, «почему подходит», бюджет, сезон."""
    title = html.escape(str(concept.get("title") or "Без названия"))
    destination = html.escape(str(concept.get("destination") or "—"))
    why_fit = html.escape(str(concept.get("why_fit") or ""))
    budget = html.escape(str(concept.get("budget_estimate") or "—"))
    season = html.escape(str(concept.get("best_season") or "—"))
    return (
        f"<b>{index}. {title}</b>\n"
        f"📍 {destination}\n\n"
        f"{why_fit}\n\n"
        f"💰 Бюджет: {budget} <i>({_BUDGET_NOTE})</i>\n"
        f"🗓 Лучший сезон: {season}"
    )


def format_concept_cards(concepts: list[dict[str, Any]]) -> str:
    """Все карточки одним сообщением (данные — dicts); с обрезкой под лимит Telegram."""
    cards = [format_concept_card(c, i) for i, c in enumerate(concepts, start=1)]
    parts: list[str] = []
    total = 0
    for card in cards:
        if parts and total + len(card) + 2 > MAX_MESSAGE_LEN:
            parts.append("<i>… Остальные карточки не поместились, уточните анкету.</i>")
            break
        parts.append(card)
        total += len(card) + 2
    return "\n\n".join(parts)


def format_concepts(result: SelectionResult) -> str:
    """Все карточки подбора одним сообщением (формат ИИ-ответа SelectionResult)."""
    return format_concept_cards([c.model_dump() for c in result.concepts])


# --- Просмотр дня (§4.3) ---------------------------------------------------------


def format_day(days: list[dict[str, Any]], day_number: int) -> str:
    """Текст одного дня: слоты Утро/День/Вечер, расходы, заметка пользователя."""
    day = _day_by_number(days, day_number)
    title = html.escape(str(day.get("title") or ""))
    lines = [f"📅 <b>День {day_number} из {len(days)} — {title}</b>", ""]

    slots = day.get("slots") or {}
    for slot, label in SLOT_LABELS.items():
        item = slots.get(slot) or {}
        item_title = html.escape(str(item.get("title") or "—"))
        lines.append(f"{label} — <b>{item_title}</b>")
        description = html.escape(str(item.get("description") or ""))
        if description:
            lines.append(description)
        cost = html.escape(str(item.get("cost") or ""))
        if cost:
            lines.append(f"💵 {cost}")
        lines.append("")

    budget_note = html.escape(str(day.get("day_budget_note") or "—"))
    lines.append(f"💰 Ориентировочные расходы за день: {budget_note} <i>({_BUDGET_NOTE})</i>")

    note = day.get("note")
    if note:
        lines.append(f"📝 Заметка: {html.escape(str(note))}")

    return _truncate("\n".join(lines))


def day_bounds(days: list[dict[str, Any]], day_number: int) -> tuple[int, int]:
    """(min, max) номеров дней маршрута — для навигации ◀ ▶.

    Для пустого маршрута возвращаем (day_number, day_number), чтобы навигация
    не падала; вызывающий код такие маршруты не допускает.
    """
    numbers = [d.get("day_number") for d in days if isinstance(d.get("day_number"), int)]
    if not numbers:
        return (day_number, day_number)
    return (min(numbers), max(numbers))


# --- Правки маршрута (иммутабельные, §4.3) ---------------------------------------


def _copy_days(days: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Глубокая копия дней (dict/list уровней структуры дня)."""
    return [
        {
            **day,
            "slots": {slot: dict(item) for slot, item in (day.get("slots") or {}).items()},
        }
        for day in days
    ]


def apply_note(days: list[dict[str, Any]], day_number: int, note: str) -> list[dict[str, Any]]:
    """Добавить/заменить заметку дня; возвращает НОВЫЙ список (исходный не меняется)."""
    result = _copy_days(days)
    day = _day_by_number(result, day_number)
    text = note.strip()
    if text:
        day["note"] = text
    else:
        day.pop("note", None)  # пустая заметка удаляет прежнюю
    return result


def replace_slot_item(
    days: list[dict[str, Any]],
    day_number: int,
    slot: str,
    new_item: dict[str, Any],
    rationale: str,
) -> list[dict[str, Any]]:
    """Заменить пункт слота дня (утро/день/вечер) на альтернативу от ИИ.

    rationale (объяснение замены) сохраняется в дне под ключом "replace_rationale".
    """
    if slot not in SLOT_LABELS:
        raise ValueError(f"slot должен быть одним из {tuple(SLOT_LABELS)}, получен: {slot!r}")
    result = _copy_days(days)
    day = _day_by_number(result, day_number)
    slots = dict(day.get("slots") or {})
    slots[slot] = {
        "title": str(new_item.get("title") or ""),
        "description": str(new_item.get("description") or ""),
        "cost": str(new_item.get("cost") or ""),
    }
    day["slots"] = slots
    if rationale:
        day["replace_rationale"] = str(rationale)
    else:
        day.pop("replace_rationale", None)
    return result


def replace_day(days: list[dict[str, Any]], new_day: dict[str, Any]) -> list[dict[str, Any]]:
    """Подменить день маршрута целиком по day_number нового дня."""
    result = _copy_days(days)
    number = new_day.get("day_number")
    for i, day in enumerate(result):
        if day.get("day_number") == number:
            # Заметка пользователя не переносится: день сгенерирован заново.
            result[i] = {
                **new_day,
                "slots": {slot: dict(item) for slot, item in (new_day.get("slots") or {}).items()},
            }
            return result
    raise ValueError(f"День {number} не найден в маршруте")


# --- Метаданные поездки (§4.2 → БД) -----------------------------------------------


def trip_to_meta(answers: dict[str, Any], concept: dict[str, Any]) -> dict[str, str]:
    """Мета для repos.create_trip/update_trip_meta: название, направление, резюме, бюджет."""
    return {
        "title": str(concept.get("title") or "Поездка"),
        "destination": str(concept.get("destination") or answers.get("destination") or ""),
        "summary": str(concept.get("why_fit") or ""),
        "budget_estimate": str(concept.get("budget_estimate") or ""),
    }
