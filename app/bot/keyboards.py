"""Клавиатуры бота: главное меню и все шаги анкеты.

Тексты кнопок — по таблице §4.1 spec.md. Логика шагов — в app.services.survey_service.
"""
from __future__ import annotations

from typing import Any

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from app.config import get_settings
from app.services import survey_service as ss


class SurveyCb(CallbackData, prefix="srv"):
    """Callback-фабрика анкеты и главного меню.

    action: answer | toggle | done | skip | custom_duration | back | menu
    step — шаг анкеты, к которому относится кнопка (для защиты от устаревших
    кнопок в старых сообщениях; у пунктов главного меню пустой).
    """

    action: str
    value: str = ""
    step: str = ""


# --- Подписи кнопок (§4.1, таблица шагов) -------------------------------------

REGION_BUTTONS: dict[str, str] = {
    "warm": "🏖 Тёплые моря",
    "mountains": "🏔 Горы",
    "city": "🏙 Города и культура",
    "nature": "🌲 Природа",
    "any": "🤷 НЕ важно",
}

DURATION_LABELS: dict[str, str] = {
    "3-5": "3–5 дней",
    "7": "7 дней",
    "10-14": "10–14 дней",
}

BUDGET_BUTTONS: dict[str, str] = {
    "lt50k": "До 50 тыс ₽",
    "50-100k": "50–100 тыс ₽",
    "100-200k": "100–200 тыс ₽",
    "unlimited": "Не ограничен",
}

COMPOSITION_BUTTONS: dict[str, str] = {
    "solo": "🧍 Один",
    "couple": "👫 Пара",
    "family": "👨‍👩‍👧 Семья с детьми",
    "group": "👯 Компания",
}

INTEREST_BUTTONS: dict[str, str] = {
    "beach": "🏖 Пляж",
    "nature": "🌲 Природа/хайкинг",
    "architecture": "🏛 Архитектура",
    "museums": "🖼 Музеи",
    "food": "🍜 Гастрономия",
    "active": "🚴 Активный отдых",
    "shopping": "🛍 Шопинг",
    "nightlife": "🌃 Ночная жизнь",
}

PACE_BUTTONS: dict[str, str] = {
    "intense": "🔥 Насыщенный",
    "moderate": "🚶 Умеренный",
    "relaxed": "😌 Спокойный",
}

# --- Вспомогательные -----------------------------------------------------------


def _btn(text: str, action: str, value: str = "", step: str = "") -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=SurveyCb(action=action, value=value, step=step).pack())


def _back_button(label: str = "⬅️ Назад", step: str = "") -> InlineKeyboardButton:
    return _btn(label, "back", step=step)


def _mark(text: str, selected: bool) -> str:
    """Отметка ранее выбранного варианта (✅) — для «Назад» с сохранёнными значениями."""
    return ("✅ " if selected else "") + text


def back_kb() -> InlineKeyboardMarkup:
    """Только «⬅️ Назад» (например, для режима ввода числа дней)."""
    return InlineKeyboardMarkup(inline_keyboard=[[_back_button(step=ss.STEP_DURATION)]])


# --- Главное меню ----------------------------------------------------------------


def main_menu_kb() -> InlineKeyboardMarkup:
    """Главное меню (/start): планирование, поездки, справка, демо Mini App."""
    rows: list[list[InlineKeyboardButton]] = [
        [_btn("🎯 Спланировать поездку", "menu", "plan")],
        [_btn("📂 Мои поездки", "menu", "trips")],
        [_btn("ℹ️ Справка", "menu", "help")],
    ]
    # Кнопка открытия прототипа Mini App (§10) — только если задан MINIAPP_URL
    miniapp_url = get_settings().miniapp_url.strip()
    if miniapp_url:
        rows.append([InlineKeyboardButton(text="📱 Демо Mini App", web_app=WebAppInfo(url=miniapp_url))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# --- Шаги анкеты -----------------------------------------------------------------


def destination_kb() -> InlineKeyboardMarkup:
    """Шаг 1: предложить варианты / свой текст + «В меню»."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("🌍 Предложи варианты", "answer", ss.MODE_SUGGEST, ss.STEP_DESTINATION)],
            [_back_button("⬅️ В меню", ss.STEP_DESTINATION)],
        ]
    )


def region_kb(answers: dict[str, Any]) -> InlineKeyboardMarkup:
    """Шаг 1а (адаптивный): климат/регион; ранее выбранный отмечен ✅."""
    rows = [
        [_btn(_mark(REGION_BUTTONS[value], answers.get("region") == value), "answer", value, ss.STEP_REGION)]
        for value in ss.REGION_VALUES
    ]
    rows.append([_back_button(step=ss.STEP_REGION)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def duration_kb(answers: dict[str, Any]) -> InlineKeyboardMarkup:
    """Шаг 2: длительность + «своё число» (свободный ввод 1–30)."""
    days = answers.get("duration_days")
    rows = [
        [
            _btn(
                _mark(DURATION_LABELS[value], days == ss.DURATION_PRESETS[value]),
                "answer",
                value,
                ss.STEP_DURATION,
            )
        ]
        for value in DURATION_LABELS
    ]
    rows.append([_btn("✍️ Своё число", "custom_duration", step=ss.STEP_DURATION)])
    rows.append([_back_button(step=ss.STEP_DURATION)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def budget_kb(answers: dict[str, Any]) -> InlineKeyboardMarkup:
    """Шаг 3: бюджет на человека без билетов."""
    rows = [
        [_btn(_mark(BUDGET_BUTTONS[value], answers.get("budget") == value), "answer", value, ss.STEP_BUDGET)]
        for value in ss.BUDGET_VALUES
    ]
    rows.append([_back_button(step=ss.STEP_BUDGET)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def composition_kb(answers: dict[str, Any]) -> InlineKeyboardMarkup:
    """Шаг 4: состав путешественников."""
    rows = [
        [
            _btn(
                _mark(COMPOSITION_BUTTONS[value], answers.get("composition") == value),
                "answer",
                value,
                ss.STEP_COMPOSITION,
            )
        ]
        for value in ss.COMPOSITION_VALUES
    ]
    rows.append([_back_button(step=ss.STEP_COMPOSITION)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def interests_kb(answers: dict[str, Any]) -> InlineKeyboardMarkup:
    """Шаг 5: мультивыбор интересов (toggle, ✅ = выбрано); «Готово» — при ≥1 выбранном."""
    picked: list[str] = answers.get("interests") or []
    rows = [
        [_btn(_mark(INTEREST_BUTTONS[value], value in picked), "toggle", value, ss.STEP_INTERESTS)]
        for value in ss.ALLOWED_INTERESTS
    ]
    if picked:
        rows.append([_btn("✅ Готово", "done", step=ss.STEP_INTERESTS)])
    rows.append([_back_button(step=ss.STEP_INTERESTS)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pace_kb(answers: dict[str, Any]) -> InlineKeyboardMarkup:
    """Шаг 6: темп отдыха."""
    rows = [
        [_btn(_mark(PACE_BUTTONS[value], answers.get("pace") == value), "answer", value, ss.STEP_PACE)]
        for value in ss.PACE_VALUES
    ]
    rows.append([_back_button(step=ss.STEP_PACE)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def wishes_kb() -> InlineKeyboardMarkup:
    """Шаг 7: пожелания — свободный текст или «Пропустить»."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("⏭ Пропустить", "skip", step=ss.STEP_WISHES)],
            [_back_button(step=ss.STEP_WISHES)],
        ]
    )


def survey_kb(step: str, answers: dict[str, Any]) -> InlineKeyboardMarkup:
    """Диспетчер: клавиатура для шага анкеты по его имени."""
    if step == ss.STEP_DESTINATION:
        return destination_kb()
    if step == ss.STEP_REGION:
        return region_kb(answers)
    if step == ss.STEP_DURATION:
        return duration_kb(answers)
    if step == ss.STEP_BUDGET:
        return budget_kb(answers)
    if step == ss.STEP_COMPOSITION:
        return composition_kb(answers)
    if step == ss.STEP_INTERESTS:
        return interests_kb(answers)
    if step == ss.STEP_PACE:
        return pace_kb(answers)
    if step == ss.STEP_WISHES:
        return wishes_kb()
    return main_menu_kb()
