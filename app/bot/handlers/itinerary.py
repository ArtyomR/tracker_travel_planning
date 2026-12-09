"""Просмотр и редактирование маршрута по дням (§4.3 spec.md).

Один день — одно сообщение: навигация ◀ ▶ перерисовывает его же; перегенерация
дня, замена пункта слота, заметка пользователя, «весь маршрут заново»,
сохранение поездки, просмотр анкеты. Каждая ИИ-операция расходует квоту (§5.6)
и защищена от флуда (§5.5).

FSM-данные (кладёт selection.start_selection / trips.cb_view / open_trip):
trip_id, db_user_id, survey_id, answers, concept, days, day,
day_chat_id/day_message_id — сообщение-просмотр дня (нужно в режиме заметки).
"""
from __future__ import annotations

import contextlib
import html

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.bot import common, keyboards_trip
from app.bot.keyboards_trip import ItnCb
from app.db import repos
from app.services import survey_service as ss
from app.services import trip_service as ts
from app.services.ai_service import AiUnavailableError, QuotaExceededError

router = Router(name="itinerary")

_BUSY_TEXT = "⏳ Обрабатываю предыдущий запрос…"
_STALE_TEXT = "⌛ Сессия устарела — откройте поездку заново через /mytrips"
_NOTE_MAX = 500


class ItineraryStates(StatesGroup):
    """Состояние ввода заметки к дню."""

    note = State()


async def _ctx(state: FSMContext) -> dict | None:
    """Контекст маршрута из FSM; None — сессия потеряна (перезапуск бота)."""
    data = await state.get_data()
    if not data.get("trip_id") or not data.get("days"):
        return None
    return data


async def open_trip(
    message: Message,
    state: FSMContext,
    *,
    edit: bool,
    trip_id: int,
    db_user_id: int,
    survey_id: int | None,
    answers: dict,
    concept: dict,
    days: list[dict],
    day: int = 1,
) -> None:
    """Открыть просмотр маршрута с дня `day` (из подбора или «Мои поездки»)."""
    await state.update_data(
        trip_id=trip_id,
        db_user_id=db_user_id,
        survey_id=survey_id,
        answers=answers,
        concept=concept,
        days=days,
        day=max(1, day),
    )
    await _show_day(message, state, edit=edit)


async def _show_day(message: Message, state: FSMContext, *, edit: bool = True, prefix: str = "") -> None:
    """Показать/перерисовать текущий день (текст — trip_service.format_day)."""
    data = await state.get_data()
    days = data["days"]
    day = int(data.get("day") or 1)
    _, total = ts.day_bounds(days, day)
    text = prefix + ts.format_day(days, day)
    kb = keyboards_trip.itinerary_kb(day, total)
    if edit:
        await common.safe_edit(message, text, reply_markup=kb)
        chat_id, message_id = message.chat.id, message.message_id
    else:
        msg = await message.answer(text, reply_markup=kb)
        chat_id, message_id = msg.chat.id, msg.message_id
    await state.update_data(day_chat_id=chat_id, day_message_id=message_id)


# --- Навигация ◀ ▶ ----------------------------------------------------------------


@router.callback_query(ItnCb.filter(F.action.in_({"prev", "next"})))
async def cb_nav(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """Переключение дней внутри одного сообщения (§4.3)."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    days = ctx["days"]
    day = int(ctx.get("day") or 1)
    lo, hi = ts.day_bounds(days, day)
    new_day = day - 1 if callback_data.action == "prev" else day + 1
    if new_day < lo:
        await cb.answer("Это первый день 🙂")
        return
    if new_day > hi:
        await cb.answer("Это последний день 🙂")
        return
    await state.update_data(day=new_day)
    await cb.answer()
    await _show_day(cb.message, state)


# --- Перегенерация дня ------------------------------------------------------------


@router.callback_query(ItnCb.filter(F.action == "regen"))
async def cb_regen(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """«🔄 Перегенерировать день»: новый ИИ-запрос только для этого дня."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    tg_id = cb.from_user.id
    if not await common.try_acquire(tg_id):
        await cb.answer(_BUSY_TEXT, show_alert=True)
        return
    await cb.answer()
    days = ctx["days"]
    day = int(ctx.get("day") or 1)
    await common.safe_edit(cb.message, f"🔄 Генерирую день {day}…", reply_markup=None)
    try:
        async with common.typing(cb.message.bot, cb.message.chat.id):
            new_day = await common.get_ai().regenerate_day(ctx["db_user_id"], ctx["answers"], days, day)
    except (QuotaExceededError, AiUnavailableError) as e:
        # Квота/сбой: маршрут не меняем (§4.3), просто показываем день с ошибкой.
        await _show_day(cb.message, state, prefix=f"⚠️ {e.user_message}\n\n")
        return
    finally:
        common.release(tg_id)

    dump = new_day.model_dump()
    dump["day_number"] = day  # защита от неверного day_number у модели
    days2 = ts.replace_day(days, dump)
    await repos.update_trip_days(ctx["trip_id"], days2)
    await state.update_data(days=days2)
    await _show_day(cb.message, state, prefix="✅ День обновлён\n\n")


# --- Замена пункта слота ------------------------------------------------------------


@router.callback_query(ItnCb.filter(F.action == "replace"))
async def cb_replace(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """«🔀 Заменить пункт»: показать выбор слота (утро/день/вечер)."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await cb.answer()
    day = int(ctx.get("day") or 1)
    await common.safe_edit(
        cb.message,
        f"🔀 <b>Какой пункт заменить в дне {day}?</b>\n\nИИ предложит одну альтернативу "
        "(расходует лимит ИИ-запросов).",
        reply_markup=keyboards_trip.slots_kb(),
    )


@router.callback_query(ItnCb.filter(F.action == "slot"))
async def cb_slot(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """Выбранный слот: replace_item → альтернатива вместо пункта."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    slot = callback_data.value
    if slot not in ts.SLOT_LABELS:
        await cb.answer()
        return
    tg_id = cb.from_user.id
    if not await common.try_acquire(tg_id):
        await cb.answer(_BUSY_TEXT, show_alert=True)
        return
    await cb.answer()
    days = ctx["days"]
    day = int(ctx.get("day") or 1)
    await common.safe_edit(cb.message, "🔀 Подбираю альтернативу…", reply_markup=None)
    try:
        async with common.typing(cb.message.bot, cb.message.chat.id):
            alt = await common.get_ai().replace_item(ctx["db_user_id"], ctx["answers"], days, day, slot)
    except (QuotaExceededError, AiUnavailableError) as e:
        await _show_day(cb.message, state, prefix=f"⚠️ {e.user_message}\n\n")
        return
    finally:
        common.release(tg_id)

    days2 = ts.replace_slot_item(days, day, slot, alt.item.model_dump(), alt.rationale)
    await repos.update_trip_days(ctx["trip_id"], days2)
    await state.update_data(days=days2)
    label = ts.SLOT_LABELS[slot]
    rationale = html.escape(str(alt.rationale or ""))
    tail = f"\n<i>{rationale}</i>" if rationale else ""
    await _show_day(cb.message, state, prefix=f"🔀 <b>Пункт «{label}» заменён</b>{tail}\n\n")


# --- Заметка пользователя -----------------------------------------------------------


@router.callback_query(ItnCb.filter(F.action == "note"))
async def cb_note(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """«✏️ Заметка»: ждём текст следующим сообщением (FSM)."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await state.set_state(ItineraryStates.note)
    await cb.answer()
    day = int(ctx.get("day") or 1)
    await common.safe_edit(
        cb.message,
        f"✍️ <b>Заметка к дню {day}</b>\n\n"
        f"Напишите её следующим сообщением (до {_NOTE_MAX} символов). "
        "Заметка видна при просмотре дня — ИИ её не меняет.\n\n<i>/cancel — выйти из режима заметки.</i>",
        reply_markup=keyboards_trip.note_kb(),
    )


@router.callback_query(ItnCb.filter(F.action == "note_cancel"))
async def cb_note_cancel(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """«⬅️ Отмена» в режиме заметки — вернуться к просмотру дня."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await state.set_state(None)
    await cb.answer()
    await _show_day(cb.message, state)


@router.message(StateFilter(ItineraryStates.note), F.text, ~F.text.startswith("/"))
async def txt_note(message: Message, state: FSMContext) -> None:
    """Текст заметки: сохранить в день (БД + FSM) и перерисовать просмотр дня."""
    text = (message.text or "").strip()
    ctx = await _ctx(state)
    if ctx is None:
        await state.set_state(None)
        await message.answer(_STALE_TEXT)
        return
    if not text:
        await message.answer("✍️ Напишите текст заметки или нажмите «Отмена» 👇")
        return

    day = int(ctx.get("day") or 1)
    days2 = ts.apply_note(ctx["days"], day, text[:_NOTE_MAX])
    await repos.update_trip_days(ctx["trip_id"], days2)
    await state.update_data(days=days2)
    await state.set_state(None)
    await message.answer(f"✅ Заметка сохранена (день {day}).")

    chat_id, message_id = ctx.get("day_chat_id"), ctx.get("day_message_id")
    if chat_id and message_id:
        _, total = ts.day_bounds(days2, day)
        with contextlib.suppress(Exception):
            await message.bot.edit_message_text(
                ts.format_day(days2, day),
                chat_id=int(chat_id),
                message_id=int(message_id),
                reply_markup=keyboards_trip.itinerary_kb(day, total),
            )


@router.message(StateFilter(ItineraryStates.note), ~F.text.startswith("/"))
async def txt_note_fallback(message: Message, state: FSMContext) -> None:
    """Не-текст (фото, стикер и т.п.) в режиме заметки — повторить подсказку.

    Команды («/cancel», «/mytrips», …) не перехватываем — они обрабатываются
    в start/trips и прерывают сценарий (§4.1, §4.5).
    """
    await message.answer("✍️ Я жду текст заметки. Либо нажмите «Отмена» 👇")


# --- Весь маршрут заново -------------------------------------------------------------


@router.callback_query(ItnCb.filter(F.action == "redo"))
async def cb_redo(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """«♻️ Весь маршрут заново»: подтверждение (§4.3)."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await cb.answer()
    await common.safe_edit(
        cb.message,
        "♻️ <b>Составить весь маршрут заново?</b>\n\n"
        "Текущие дни (и заметки к ним) будут заменены новым планом. "
        "Запрос расходует лимит ИИ-запросов демоверсии.",
        reply_markup=keyboards_trip.redo_confirm_kb(),
    )


@router.callback_query(ItnCb.filter(F.action == "redo_ok"))
async def cb_redo_ok(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """Подтверждённый полный перезапрос generate_itinerary (не чаще 1 раза в 60 с)."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    tg_id = cb.from_user.id
    left = common.cooldown_left(tg_id, "redo")
    if left:
        await cb.answer(f"⏳ Подождите {left} с", show_alert=True)
        return
    if not await common.try_acquire(tg_id):
        await cb.answer(_BUSY_TEXT, show_alert=True)
        return
    await cb.answer()
    common.mark_cooldown(tg_id, "redo")

    answers = ctx["answers"]
    concept = ctx.get("concept") or {}
    days_n = int(answers.get("duration_days") or len(ctx["days"]) or 1)
    await common.safe_edit(cb.message, f"♻️ Составляю маршрут на {days_n} дн. заново…", reply_markup=None)
    try:
        async with common.typing(cb.message.bot, cb.message.chat.id):
            result = await common.get_ai().generate_itinerary(ctx["db_user_id"], answers, concept, days_n)
    except (QuotaExceededError, AiUnavailableError) as e:
        await _show_day(cb.message, state, prefix=f"⚠️ {e.user_message}\n\n")
        return
    finally:
        common.release(tg_id)

    days2 = [d.model_dump() for d in result.days]
    await repos.update_trip_days(ctx["trip_id"], days2)
    if concept:
        await repos.update_trip_meta(ctx["trip_id"], **ts.trip_to_meta(answers, concept))
    await state.update_data(days=days2, day=1)
    await _show_day(cb.message, state, prefix="✅ Маршрут составлен заново\n\n")


# --- Сохранение и анкета поездки ------------------------------------------------------


@router.callback_query(ItnCb.filter(F.action == "save"))
async def cb_save(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """«💾 Сохранить поездку»: status='saved', доступна в /mytrips (§4.4)."""
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await repos.save_trip(ctx["trip_id"])
    await cb.answer("💾 Поездка сохранена! Доступна в /mytrips", show_alert=True)


@router.callback_query(ItnCb.filter(F.action == "survey"))
async def cb_survey_view(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """«📋 Анкета поездки»: резюме анкеты в том же сообщении + «⬅️ Назад»."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await cb.answer()
    await common.safe_edit(cb.message, ss.format_summary(ctx["answers"]), reply_markup=keyboards_trip.survey_back_kb())


@router.callback_query(ItnCb.filter(F.action == "back_day"))
async def cb_back_day(cb: CallbackQuery, callback_data: ItnCb, state: FSMContext) -> None:
    """«⬅️ Назад к маршруту» (и отмена выбора слота/подтверждений)."""
    if cb.message is None:
        await cb.answer()
        return
    ctx = await _ctx(state)
    if ctx is None:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await state.set_state(None)  # выходим из режима заметки, если мы в нём
    await cb.answer()
    await _show_day(cb.message, state)
