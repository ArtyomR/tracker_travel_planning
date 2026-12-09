"""Клавиатуры этапа 3: ИИ-подбор (sel), маршрут (itn), «Мои поездки» (trip).

Фабрики CallbackData с новыми префиксами (prefix="srv" в app.bot.keyboards
не трогаем). Логика сценариев — в app.bot.handlers.selection/itinerary/trips.
"""
from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.keyboards import SurveyCb

#: Подписи слотов дня (кнопки «🔀 Заменить пункт»).
SLOT_BUTTONS: dict[str, str] = {
    "morning": "🌅 Утро",
    "afternoon": "☀️ День",
    "evening": "🌙 Вечер",
}


class SelCb(CallbackData, prefix="sel"):
    """Подбор концепций (§4.2).

    action: detail | list | route | more | resurvey; index — номер концепта (с 1).
    """

    action: str
    index: int = 0


class ItnCb(CallbackData, prefix="itn"):
    """Просмотр и редактирование маршрута (§4.3).

    action: prev | next | regen | replace | slot | note | note_cancel |
            redo | redo_ok | save | survey | back_day;
    value — слот (morning/afternoon/evening) для action="slot".
    """

    action: str
    value: str = ""


class TripCb(CallbackData, prefix="trip"):
    """«Мои поездки» (§4.4). action: view | del_ask | del_ok | menu; trip_id — поездка."""

    action: str
    trip_id: int = 0


# --- Вспомогательные ---------------------------------------------------------------


def _sel(text: str, action: str, index: int = 0) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=SelCb(action=action, index=index).pack())


def _itn(text: str, action: str, value: str = "") -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=ItnCb(action=action, value=value).pack())


def _trip(text: str, action: str, trip_id: int = 0) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=TripCb(action=action, trip_id=trip_id).pack())


# --- Подбор концепций (§4.2) --------------------------------------------------------


def selection_kb(n_concepts: int) -> InlineKeyboardMarkup:
    """Под карточками: «Подробнее: концепт N», «🎲 Другие варианты», «♻️ Изменить анкету»."""
    rows = [[_sel(f"Подробнее: концепт {i}", "detail", i)] for i in range(1, n_concepts + 1)]
    rows.append([_sel("🎲 Другие варианты", "more"), _sel("♻️ Изменить анкету", "resurvey")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def concept_kb(index: int) -> InlineKeyboardMarkup:
    """Подробная карточка концепта: переход к маршруту и назад к списку."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_sel("📅 Маршрут по дням", "route", index)],
            [_sel("⬅️ К вариантам", "list")],
        ]
    )


def route_error_kb(index: int) -> InlineKeyboardMarkup:
    """Ошибка при генерации маршрута: повторить / к вариантам / изменить анкету."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_sel("📅 Попробовать снова", "route", index)],
            [_sel("⬅️ К вариантам", "list"), _sel("♻️ Изменить анкету", "resurvey")],
            [_trip("⬅️ В меню", "menu")],
        ]
    )


def selection_error_kb() -> InlineKeyboardMarkup:
    """Ошибка/квота при подборе: «♻️ Изменить анкету» / «⬅️ В меню» (§4.2)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_sel("♻️ Изменить анкету", "resurvey")],
            [_trip("⬅️ В меню", "menu")],
        ]
    )


# --- Маршрут (§4.3) ------------------------------------------------------------------


def itinerary_kb(day: int, total: int) -> InlineKeyboardMarkup:
    """Просмотр дня: навигация ◀ ▶ + редактирование + сохранение."""
    nav: list[InlineKeyboardButton] = []
    if day > 1:
        nav.append(_itn("◀ Пред. день", "prev"))
    if day < total:
        nav.append(_itn("След. день ▶", "next"))
    rows: list[list[InlineKeyboardButton]] = [nav] if nav else []
    rows += [
        [_itn("🔄 Перегенерировать день", "regen"), _itn("🔀 Заменить пункт", "replace")],
        [_itn("✏️ Заметка", "note"), _itn("📋 Анкета поездки", "survey")],
        [_itn("♻️ Весь маршрут заново", "redo"), _itn("💾 Сохранить поездку", "save")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def slots_kb() -> InlineKeyboardMarkup:
    """Выбор слота для «🔀 Заменить пункт» + отмена."""
    rows = [[_itn(label, "slot", slot)] for slot, label in SLOT_BUTTONS.items()]
    rows.append([_itn("⬅️ Отмена", "back_day")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def note_kb() -> InlineKeyboardMarkup:
    """Режим ввода заметки: только отмена (текст пользователь шлёт сообщением)."""
    return InlineKeyboardMarkup(inline_keyboard=[[_itn("⬅️ Отмена", "note_cancel")]])


def redo_confirm_kb() -> InlineKeyboardMarkup:
    """Подтверждение «♻️ Весь маршрут заново» (§4.3)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_itn("✅ Да, составить заново", "redo_ok")],
            [_itn("❌ Отмена", "back_day")],
        ]
    )


def survey_back_kb() -> InlineKeyboardMarkup:
    """Экран «📋 Анкета поездки»: вернуться к маршруту."""
    return InlineKeyboardMarkup(inline_keyboard=[[_itn("⬅️ Назад к маршруту", "back_day")]])


# --- Мои поездки (§4.4) ---------------------------------------------------------------


def _short(text: str, limit: int = 40) -> str:
    """Обрезать название для кнопки (лимит Telegram — 64 символа)."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def trips_list_kb(trips: list) -> InlineKeyboardMarkup:
    """Список поездок: «📄 {название}» + «🗑 Удалить», ниже — «⬅️ В меню»."""
    rows: list[list[InlineKeyboardButton]] = []
    for trip in trips:
        rows.append([_trip(f"📄 {_short(trip.title)}", "view", trip.id), _trip("🗑", "del_ask", trip.id)])
    rows.append([_trip("⬅️ В меню", "menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def trips_empty_kb() -> InlineKeyboardMarkup:
    """Пустой список: сразу к планированию."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎯 Спланировать поездку", callback_data=SurveyCb(action="menu", value="plan").pack()
                )
            ]
        ]
    )


def trip_delete_kb(trip_id: int) -> InlineKeyboardMarkup:
    """Подтверждение удаления поездки (§4.4: удаление физическое)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_trip("✅ Да, удалить", "del_ok", trip_id)],
            [_trip("❌ Отмена", "list")],
        ]
    )
