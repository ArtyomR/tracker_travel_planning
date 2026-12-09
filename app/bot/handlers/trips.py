"""«Мои поездки»: список сохранённых, просмотр маршрута, удаление (§4.4 spec.md).

Список — только status='saved' (черновики из незавершённых сессий не показываем).
Просмотр открывает тот же обработчик маршрута (навигация и редактирование
работают), см. app.bot.handlers.itinerary.open_trip.
"""
from __future__ import annotations

import contextlib
import html
import json

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app.bot import common, keyboards, keyboards_trip
from app.bot.handlers import itinerary
from app.bot.keyboards_trip import TripCb
from app.db import repos
from app.services import survey_service as ss

router = Router(name="trips")

_DATE_FMT = "%d.%m.%Y"
_MAX_LIST = 20  # демо: не плодим километровый список


# --- Отрисовка списка ---------------------------------------------------------------


def _render_list(trips: list) -> tuple[str, InlineKeyboardMarkup]:
    """Текст и клавиатура списка поездок (пустой список → приглашение к планированию)."""
    if not trips:
        text = (
            "📂 <b>Мои поездки</b>\n\n"
            "Пока пусто 🙈\n\n"
            "Составьте маршрут и нажмите «💾 Сохранить поездку» — она появится здесь."
        )
        return text, keyboards_trip.trips_empty_kb()

    lines = ["📂 <b>Мои поездки</b>", ""]
    for trip in trips[:_MAX_LIST]:
        created = trip.created_at.strftime(_DATE_FMT) if trip.created_at else "—"
        lines.append(f"📄 <b>{html.escape(trip.title)}</b> — {html.escape(trip.destination)} ({created})")
    if len(trips) > _MAX_LIST:
        lines.append(f"\n<i>…и ещё {len(trips) - _MAX_LIST} — покажите через /mytrips позже.</i>")
    lines.append("")
    lines.append("Нажмите на поездку, чтобы открыть маршрут.")
    return "\n".join(lines), keyboards_trip.trips_list_kb(trips[:_MAX_LIST])


async def show_trips(message: Message, state: FSMContext, *, edit: bool = False, username: str | None = None) -> None:
    """/mytrips и кнопка меню «📂 Мои поездки» (§4.4)."""
    await state.clear()  # поездки — вне сценариев, FSM прерываем
    user = await repos.get_or_create_user(message.chat.id, username)
    trips = await repos.list_trips(user.id, only_saved=True)
    text, kb = _render_list(trips)
    if edit:
        await common.safe_edit(message, text, reply_markup=kb)
    else:
        await message.answer(text, reply_markup=kb)


@router.message(Command("mytrips"), StateFilter("*"))
async def cmd_mytrips(message: Message, state: FSMContext) -> None:
    """/mytrips: список сохранённых поездок."""
    tg_user = message.from_user
    await show_trips(message, state, username=tg_user.username if tg_user else None)


# --- Кнопки списка --------------------------------------------------------------------


async def _own_trip(cb: CallbackQuery, trip_id: int):
    """Поездка пользователя (проверка владельца); (trip, user) или (None, None)."""
    user = await repos.get_or_create_user(cb.from_user.id, cb.from_user.username)
    trip = await repos.get_trip(trip_id)
    if trip is None or trip.user_id != user.id:
        await cb.answer("Поездка не найдена", show_alert=True)
        return None, None
    return trip, user


async def _answers_for_trip(trip) -> dict:
    """Ответы анкеты поездки (по survey_id); если анкета недоступна — пустой каркас."""
    if trip.survey_id:
        survey = await repos.get_survey(trip.survey_id)
        if survey is not None:
            with contextlib.suppress(ValueError):
                return json.loads(survey.answers_json)
    return ss.initial_answers()


def _concept_from_trip(trip) -> dict:
    """Концепция из метаданных поездки — для «♻️ Весь маршрут заново»."""
    return {
        "title": trip.title,
        "destination": trip.destination,
        "why_fit": trip.summary or "",
        "budget_estimate": trip.budget_estimate or "",
        "best_season": "",
    }


@router.callback_query(TripCb.filter(F.action == "view"))
async def cb_view(cb: CallbackQuery, callback_data: TripCb, state: FSMContext) -> None:
    """«Смотреть маршрут»: открыть просмотр дня 1 (навигация/редактирование работают)."""
    if cb.message is None:
        await cb.answer()
        return
    trip, user = await _own_trip(cb, callback_data.trip_id)
    if trip is None:
        return
    days = repos.parse_trip_days(trip)
    if not days:
        await cb.answer("У поездки пустой маршрут", show_alert=True)
        return
    await cb.answer()
    await state.clear()
    await itinerary.open_trip(
        cb.message,
        state,
        edit=True,
        trip_id=trip.id,
        db_user_id=user.id,
        survey_id=trip.survey_id,
        answers=await _answers_for_trip(trip),
        concept=_concept_from_trip(trip),
        days=days,
        day=1,
    )


@router.callback_query(TripCb.filter(F.action.in_({"del_ask", "list"})))
async def cb_list_or_del_ask(cb: CallbackQuery, callback_data: TripCb, state: FSMContext) -> None:
    """«🗑» — подтверждение удаления; «❌ Отмена» / возврат — перерисовать список."""
    if cb.message is None:
        await cb.answer()
        return
    user = await repos.get_or_create_user(cb.from_user.id, cb.from_user.username)
    trips = await repos.list_trips(user.id, only_saved=True)

    if callback_data.action == "list":
        await cb.answer()
        text, kb = _render_list(trips)
        await common.safe_edit(cb.message, text, reply_markup=kb)
        return

    trip = next((t for t in trips if t.id == callback_data.trip_id), None)
    if trip is None:
        await cb.answer("Поездка не найдена", show_alert=True)
        return
    await cb.answer()
    await common.safe_edit(
        cb.message,
        f"🗑 <b>Удалить поездку «{html.escape(trip.title)}»?</b>\n\n"
        "Действие необратимо: маршрут будет удалён физически (§4.4).",
        reply_markup=keyboards_trip.trip_delete_kb(trip.id),
    )


@router.callback_query(TripCb.filter(F.action == "del_ok"))
async def cb_delete(cb: CallbackQuery, callback_data: TripCb, state: FSMContext) -> None:
    """«✅ Да, удалить»: физическое удаление и возврат к списку."""
    if cb.message is None:
        await cb.answer()
        return
    trip, user = await _own_trip(cb, callback_data.trip_id)
    if trip is None:
        return
    await repos.delete_trip(trip.id)
    await cb.answer("🗑 Поездка удалена")
    trips = await repos.list_trips(user.id, only_saved=True)
    text, kb = _render_list(trips)
    await common.safe_edit(cb.message, text, reply_markup=kb)


@router.callback_query(TripCb.filter(F.action == "menu"))
async def cb_menu(cb: CallbackQuery, callback_data: TripCb, state: FSMContext) -> None:
    """«⬅️ В меню»: главное меню в том же сообщении."""
    await state.clear()
    if cb.message is None:
        await cb.answer()
        return
    await cb.answer()
    await common.safe_edit(cb.message, "Главное меню 👇", reply_markup=keyboards.main_menu_kb())
