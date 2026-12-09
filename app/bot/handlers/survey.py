"""FSM-анкета (§4.1 spec.md): пошаговый диалог на inline-кнопках.

Здесь только aiogram: состояния, рендер, ввод. Логика шагов и адаптивность —
в app.services.survey_service; клавиатуры — в app.bot.keyboards.
"""
from __future__ import annotations

import re
from typing import Any

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, User

from app.bot import keyboards
from app.bot.keyboards import SurveyCb, main_menu_kb
from app.db import repos
from app.services import survey_service as ss

router = Router(name="survey")


class SurveyStates(StatesGroup):
    """Состояния анкеты (хранилище — MemoryStorage из dp)."""

    destination = State()
    region = State()
    duration = State()
    budget = State()
    composition = State()
    interests = State()
    pace = State()
    wishes = State()


_STATE_BY_STEP: dict[str, State] = {
    ss.STEP_DESTINATION: SurveyStates.destination,
    ss.STEP_REGION: SurveyStates.region,
    ss.STEP_DURATION: SurveyStates.duration,
    ss.STEP_BUDGET: SurveyStates.budget,
    ss.STEP_COMPOSITION: SurveyStates.composition,
    ss.STEP_INTERESTS: SurveyStates.interests,
    ss.STEP_PACE: SurveyStates.pace,
    ss.STEP_WISHES: SurveyStates.wishes,
}

_SURVEY_STATES = tuple(_STATE_BY_STEP.values())

_STALE_BUTTON = "Эта кнопка из другого шага — отвечайте на актуальном сообщении 👆"
_COMMANDS_HINT = "ℹ️ Доступные команды: /start — меню, /cancel — отмена, /help — справка."


# --- Служебные функции ---------------------------------------------------------


async def _get_answers(state: FSMContext) -> dict[str, Any]:
    """Текущие ответы анкеты из FSM-данных."""
    data = await state.get_data()
    return data.get("answers") or ss.initial_answers()


async def _set_answers(state: FSMContext, answers: dict[str, Any]) -> None:
    await state.update_data(answers=answers)


async def _current_step(state: FSMContext) -> str | None:
    """Имя шага из текущего состояния («SurveyStates:duration» → «duration»)."""
    raw = await state.get_state()
    return raw.split(":", 1)[-1] if raw else None


def _step_text(step: str, answers: dict[str, Any], hint: str | None = None) -> str:
    """Текст шага: прогресс + вопрос (+ подсказка при повторном показе)."""
    steps = ss.visible_steps(answers)
    progress = f"<i>Шаг {steps.index(step) + 1} из {len(steps)}</i>\n\n" if step in steps else ""
    text = progress + ss.STEP_PROMPTS[step]
    if hint:
        text += f"\n\n<i>{hint}</i>"
    return text


async def _render(message: Message, state: FSMContext, step: str, hint: str | None = None) -> None:
    """Показать шаг новым сообщением (после текстового ввода)."""
    answers = await _get_answers(state)
    await message.answer(_step_text(step, answers, hint), reply_markup=keyboards.survey_kb(step, answers))


async def _render_edit(message: Message, state: FSMContext, step: str, hint: str | None = None) -> None:
    """Перерисовать шаг в том же сообщении (после нажатия inline-кнопки)."""
    answers = await _get_answers(state)
    try:
        await message.edit_text(
            _step_text(step, answers, hint), reply_markup=keyboards.survey_kb(step, answers)
        )
    except TelegramBadRequest:
        pass  # например «message is not modified» при повторном клике по выбранному варианту


async def start_survey(message: Message, state: FSMContext, *, edit: bool = False) -> None:
    """Запуск анкеты с первого шага (используется и главным меню)."""
    await state.set_state(SurveyStates.destination)
    await state.set_data({"answers": ss.initial_answers()})
    if edit:
        await _render_edit(message, state, ss.STEP_DESTINATION)
    else:
        await _render(message, state, ss.STEP_DESTINATION)


async def _advance(cb: CallbackQuery, state: FSMContext, step: str, answers: dict[str, Any]) -> None:
    """Переход к следующему шагу или завершение анкеты."""
    if cb.message is None:
        await cb.answer()
        return
    target = ss.next_step(step, answers)
    if target is None:
        await _finish(cb.message, cb.from_user, state, answers)
        return
    await state.set_state(_STATE_BY_STEP[target])
    await _render_edit(cb.message, state, target)


async def _finish(message: Message, tg_user: User | None, state: FSMContext, answers: dict[str, Any]) -> None:
    """Завершение анкеты: сохранение в БД + резюме + запуск ИИ-подбора (§4.2)."""
    answers = ss.finalize_answers(answers)
    errors = ss.validate(answers)
    if errors:  # защита от нестандартных путей; в обычном потоке анкета всегда полная
        await message.answer("⚠️ Анкета неполная: " + errors[0])
        return

    tg_id = tg_user.id if tg_user else message.chat.id
    username = tg_user.username if tg_user else None
    user = await repos.get_or_create_user(tg_id, username)
    survey = await repos.save_survey(user.id, answers)

    await state.clear()

    await message.answer(ss.format_summary(answers))
    # ЭТАП 3: сшивка анкеты с ИИ-подбором (шов: survey → selection).
    from app.bot.handlers import selection  # локальный импорт: selection импортирует survey

    await selection.start_selection(
        message, state, answers=answers, db_user_id=user.id, survey_id=survey.id
    )


# --- Кнопки анкеты --------------------------------------------------------------


@router.callback_query(StateFilter(*_SURVEY_STATES), SurveyCb.filter())
async def cb_survey(cb: CallbackQuery, callback_data: SurveyCb, state: FSMContext) -> None:
    """Единая точка обработки inline-кнопок анкеты."""
    if cb.message is None:
        await cb.answer()
        return
    step = await _current_step(state)
    if step is None:
        await cb.answer()
        return
    # Защита от «устаревших» кнопок из чужого шага (старые сообщения).
    if callback_data.step and callback_data.step != step:
        await cb.answer(_STALE_BUTTON, show_alert=True)
        return

    message = cb.message
    action = callback_data.action
    answers = await _get_answers(state)

    if action == "back":
        data = await state.get_data()
        if step == ss.STEP_DURATION and data.get("custom_duration"):
            # «Назад» из режима ввода числа — к пресетам длительности.
            await state.update_data(custom_duration=False)
            await cb.answer()
            await _render_edit(message, state, ss.STEP_DURATION)
            return
        target = ss.prev_step(step, answers)
        if target is None:
            # Первый шаг: «Назад» закрывает анкету и возвращает в меню.
            await state.clear()
            await cb.answer()
            await message.edit_text("👌 Анкета закрыта. Нажмите /start для главного меню.", reply_markup=main_menu_kb())
            return
        await state.set_state(_STATE_BY_STEP[target])
        await cb.answer()
        # Ранее выбранные значения остаются отмеченными (✅) как значения по умолчанию.
        await _render_edit(message, state, target)
        return

    if action == "toggle":  # мультивыбор интересов: переключить вариант
        new_answers = ss.apply_answer(answers, ss.STEP_INTERESTS, callback_data.value)
        await _set_answers(state, new_answers)
        await cb.answer()
        await _render_edit(message, state, ss.STEP_INTERESTS)
        return

    if action == "done":  # «Готово» в интересах (доступна при ≥1 выбранном)
        if not answers.get("interests"):
            await cb.answer("Выберите хотя бы один интерес", show_alert=True)
            return
        await cb.answer()
        await _advance(cb, state, step, answers)
        return

    if action == "custom_duration":  # «своё число» — ждём числовой ввод
        await state.update_data(custom_duration=True)
        await cb.answer()
        await message.edit_text(
            "✍️ <b>Введите число дней</b> от 1 до 30 (например, 5).",
            reply_markup=keyboards.back_kb(),
        )
        return

    if action == "skip":  # «Пропустить» — только шаг пожеланий
        new_answers = ss.apply_answer(answers, ss.STEP_WISHES, "skip")
        await _set_answers(state, new_answers)
        await cb.answer()
        await _finish(message, cb.from_user, state, new_answers)
        return

    if action == "answer":  # обычный выбор варианта текущего шага
        new_answers = ss.apply_answer(answers, step, callback_data.value)
        await _set_answers(state, new_answers)
        await cb.answer()
        await _advance(cb, state, step, new_answers)
        return

    await cb.answer()


# --- Свободный ввод ---------------------------------------------------------------


@router.message(SurveyStates.destination, F.text)
async def txt_destination(message: Message, state: FSMContext) -> None:
    """Шаг 1: конкретная страна/город текстом."""
    text = (message.text or "").strip()
    if text.startswith("/"):
        await _render(message, state, ss.STEP_DESTINATION, hint="Напишите название или выберите кнопку 👇")
        return
    answers = ss.apply_answer(await _get_answers(state), ss.STEP_DESTINATION, text)
    if not answers.get("destination"):
        await _render(
            message,
            state,
            ss.STEP_DESTINATION,
            hint="Напишите название страны или города, либо нажмите «Предложи варианты».",
        )
        return
    await _set_answers(state, answers)
    target = ss.next_step(ss.STEP_DESTINATION, answers)
    if target is None:
        await _finish(message, message.from_user, state, answers)
        return
    await state.set_state(_STATE_BY_STEP[target])
    await _render(message, state, target)


@router.message(SurveyStates.duration, F.text)
async def txt_duration(message: Message, state: FSMContext) -> None:
    """Шаг 2: «своё число» дней (валидация 1–30) либо подсказка про кнопки."""
    raw = (message.text or "").strip()
    if raw.startswith("/"):
        await message.answer(_COMMANDS_HINT)
        return
    data = await state.get_data()
    if not data.get("custom_duration"):
        await _render(
            message, state, ss.STEP_DURATION, hint="Выберите вариант кнопкой 👇 или нажмите «✍️ Своё число»."
        )
        return
    match = re.search(r"\d+", raw)
    days = int(match.group()) if match else None
    if days is None or not (ss.DURATION_MIN <= days <= ss.DURATION_MAX):
        await message.answer(f"⚠️ Введите число от {ss.DURATION_MIN} до {ss.DURATION_MAX} (например, 5).")
        return
    answers = ss.apply_answer(await _get_answers(state), ss.STEP_DURATION, str(days))
    await state.update_data(custom_duration=False)
    await _set_answers(state, answers)
    target = ss.next_step(ss.STEP_DURATION, answers)
    await state.set_state(_STATE_BY_STEP[target])
    await _render(message, state, target)


@router.message(SurveyStates.wishes, F.text)
async def txt_wishes(message: Message, state: FSMContext) -> None:
    """Шаг 7: свободный текст пожеланий — финал анкеты."""
    text = (message.text or "").strip()
    if text.startswith("/"):
        await message.answer(_COMMANDS_HINT)
        return
    answers = ss.apply_answer(await _get_answers(state), ss.STEP_WISHES, text)
    await _finish(message, message.from_user, state, answers)


@router.message(StateFilter(*_SURVEY_STATES))
async def txt_fallback(message: Message, state: FSMContext) -> None:
    """Любое непредусмотренное сообщение (фото, стикер и т.п.) — повторить текущий шаг."""
    step = await _current_step(state)
    if step:
        await _render(message, state, step, hint="Я жду выбор кнопками 👇 или текст, если шаг текстовый.")
