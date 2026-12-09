"""ИИ-подбор концепций: сшивка анкеты с ИИ (§4.2 spec.md).

Точка входа — start_selection(), вызывается из survey._finish (шов этапа 3):
«✨ Подбираю варианты…» (typing) → карточки концептов + кнопки. Выбор концепта →
генерация маршрута по дням и черновик поездки (см. app.bot.handlers.itinerary).
"""
from __future__ import annotations

import contextlib

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import common, keyboards_trip
from app.bot.handlers import itinerary
from app.bot.handlers.survey import start_survey
from app.bot.keyboards_trip import SelCb
from app.db import repos
from app.services import trip_service as ts
from app.services.ai_service import AiUnavailableError, QuotaExceededError

router = Router(name="selection")

_BUSY_TEXT = "⏳ Обрабатываю предыдущий запрос…"
_STALE_TEXT = "⚠️ Сессия устарела — заполните анкету заново (/start)."


async def start_selection(
    message: Message,
    state: FSMContext,
    *,
    answers: dict,
    db_user_id: int,
    survey_id: int | None,
) -> None:
    """Запуск подбора после завершения анкеты (единая точка для этапа 3)."""
    await state.update_data(
        answers=answers,
        db_user_id=db_user_id,
        survey_id=survey_id,
        concepts=[],
        concept=None,
        trip_id=None,
    )
    await _run_selection(message, state, progress_text="✨ Подбираю варианты…")


async def _run_selection(message: Message, state: FSMContext, *, progress_text: str) -> None:
    """Запрос select_concepts + показ карточек (используется и для «🎲 Другие варианты»)."""
    data = await state.get_data()
    answers = data.get("answers")
    db_user_id = data.get("db_user_id")
    if not answers or db_user_id is None:
        await message.answer(_STALE_TEXT)
        return

    tg_id = message.chat.id
    if not await common.try_acquire(tg_id):
        await message.answer(_BUSY_TEXT)
        return
    progress = await message.answer(progress_text)
    try:
        async with common.typing(message.bot, tg_id):
            result = await common.get_ai().select_concepts(db_user_id, answers)
    except (QuotaExceededError, AiUnavailableError) as e:
        await common.safe_edit(progress, e.user_message, reply_markup=keyboards_trip.selection_error_kb())
        return
    finally:
        common.release(tg_id)

    concepts = [c.model_dump() for c in result.concepts]
    await state.update_data(concepts=concepts)
    text = f"✨ <b>Варианты для вас</b>\n\n{ts.format_concepts(result)}"
    await common.safe_edit(progress, text, reply_markup=keyboards_trip.selection_kb(len(concepts)))


# --- Кнопки подбора --------------------------------------------------------------


@router.callback_query(SelCb.filter(F.action == "more"))
async def cb_more(cb: CallbackQuery, callback_data: SelCb, state: FSMContext) -> None:
    """«🎲 Другие варианты»: повторный подбор с теми же ответами (не чаще 1 раза в 60 с)."""
    if cb.message is None:
        await cb.answer()
        return
    data = await state.get_data()
    if not data.get("answers"):
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    left = common.cooldown_left(cb.from_user.id, "more")
    if left:
        await cb.answer(f"⏳ Подождите {left} с", show_alert=True)
        return
    await cb.answer()
    common.mark_cooldown(cb.from_user.id, "more")
    await _run_selection(cb.message, state, progress_text="🎲 Ищу другие варианты…")


@router.callback_query(SelCb.filter(F.action == "detail"))
async def cb_detail(cb: CallbackQuery, callback_data: SelCb, state: FSMContext) -> None:
    """«Подробнее: концепт N» — карточка концепта с переходом к маршруту."""
    if cb.message is None:
        await cb.answer()
        return
    concepts = (await state.get_data()).get("concepts") or []
    index = callback_data.index
    if not (1 <= index <= len(concepts)):
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await cb.answer()
    card = ts.format_concept_card(concepts[index - 1], index)
    await common.safe_edit(cb.message, f"✨ <b>Концепция {index}</b>\n\n{card}", reply_markup=keyboards_trip.concept_kb(index))


@router.callback_query(SelCb.filter(F.action == "list"))
async def cb_list(cb: CallbackQuery, callback_data: SelCb, state: FSMContext) -> None:
    """«⬅️ К вариантам» — перерисовать список концептов из FSM."""
    if cb.message is None:
        await cb.answer()
        return
    concepts = (await state.get_data()).get("concepts") or []
    if not concepts:
        await cb.answer(_STALE_TEXT, show_alert=True)
        return
    await cb.answer()
    text = f"✨ <b>Варианты для вас</b>\n\n{ts.format_concept_cards(concepts)}"
    await common.safe_edit(cb.message, text, reply_markup=keyboards_trip.selection_kb(len(concepts)))


@router.callback_query(SelCb.filter(F.action == "resurvey"))
async def cb_resurvey(cb: CallbackQuery, callback_data: SelCb, state: FSMContext) -> None:
    """«♻️ Изменить анкету» — перезапуск анкеты с первого шага."""
    if cb.message is None:
        await cb.answer()
        return
    await cb.answer()
    await state.clear()
    await start_survey(cb.message, state, edit=True)


@router.callback_query(SelCb.filter(F.action == "route"))
async def cb_route(cb: CallbackQuery, callback_data: SelCb, state: FSMContext) -> None:
    """«📅 Маршрут по дням»: generate_itinerary → черновик поездки → просмотр дня 1."""
    msg = cb.message
    if msg is None:
        await cb.answer()
        return
    data = await state.get_data()
    answers = data.get("answers")
    db_user_id = data.get("db_user_id")
    concepts = data.get("concepts") or []
    index = callback_data.index
    if not answers or db_user_id is None or not (1 <= index <= len(concepts)):
        await cb.answer(_STALE_TEXT, show_alert=True)
        return

    concept = concepts[index - 1]
    survey_id = data.get("survey_id")
    days_n = int(answers.get("duration_days") or 1)
    tg_id = cb.from_user.id
    if not await common.try_acquire(tg_id):
        await cb.answer(_BUSY_TEXT, show_alert=True)
        return
    await cb.answer()
    progress = await msg.answer(f"📅 Составляю маршрут на {days_n} дн.…")
    try:
        async with common.typing(msg.bot, msg.chat.id):
            result = await common.get_ai().generate_itinerary(db_user_id, answers, concept, days_n)
    except (QuotaExceededError, AiUnavailableError) as e:
        await common.safe_edit(progress, e.user_message, reply_markup=keyboards_trip.route_error_kb(index))
        return
    finally:
        common.release(tg_id)

    days = [d.model_dump() for d in result.days]
    trip = await repos.create_trip(
        db_user_id,
        survey_id,
        days=days,
        status="draft",
        **ts.trip_to_meta(answers, concept),
    )
    await state.update_data(concept=concept, trip_id=trip.id, days=days, day=1)
    with contextlib.suppress(Exception):
        await progress.delete()
    await itinerary.open_trip(
        msg,
        state,
        edit=False,
        trip_id=trip.id,
        db_user_id=db_user_id,
        survey_id=survey_id,
        answers=answers,
        concept=concept,
        days=days,
        day=1,
    )
