"""Хендлеры /start, /help, /cancel и главное меню (сценарий A, §3 spec.md).

Логики здесь минимум: пользователь и сессия — через repos, анкета — через survey-роутер.
"""
from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.handlers.survey import start_survey
from app.bot.handlers.trips import show_trips
from app.bot.keyboards import SurveyCb, main_menu_kb
from app.config import get_settings
from app.db import repos

router = Router(name="start")


def _help_text() -> str:
    """Краткая справка: команды + лимит демо (§4.5, §5.6)."""
    limit = get_settings().ai_session_limit
    return (
        "ℹ️ <b>Справка</b>\n\n"
        "Я помогаю планировать путешествия: короткая анкета → ИИ-подбор концептов → маршрут по дням.\n\n"
        "<b>Команды</b>\n"
        "• /start — главное меню (начинает новую сессию)\n"
        "• /newtrip — новая анкета поездки\n"
        "• /mytrips — список сохранённых поездок\n"
        "• /cancel — прервать текущий сценарий\n"
        "• /help — эта справка\n\n"
        "Планирование начинается кнопкой «🎯 Спланировать поездку».\n\n"
        f"⚠️ Лимит демоверсии: <b>до {limit} ИИ-запросов на сессию</b> (сбрасывается по /start)."
    )


@router.message(CommandStart(), StateFilter("*"))
async def cmd_start(message: Message, state: FSMContext) -> None:
    """/start: приветствие + главное меню; начало новой сессии (§5.6)."""
    await state.clear()  # команды прерывают анкету (§4.1)
    tg_user = message.from_user
    tg_id = tg_user.id if tg_user else message.chat.id
    username = tg_user.username if tg_user else None
    user = await repos.get_or_create_user(tg_id, username)
    await repos.log_session_reset(user.id)  # новая сессия: сброс счётчика ИИ-запросов

    name = html.escape(tg_user.first_name) if tg_user and tg_user.first_name else "путешественник"
    greeting = (
        f"👋 Привет, <b>{name}</b>!\n\n"
        "Я — ИИ-помощник для планирования путешествий:\n"
        "🎯 подберу концепт поездки по короткой анкете\n"
        "📅 составлю маршрут по дням\n"
        "💰 оценю ориентировочный бюджет\n\n"
        "Выберите действие 👇"
    )
    await message.answer(greeting, reply_markup=main_menu_kb())


@router.message(Command("help"), StateFilter("*"))
async def cmd_help(message: Message) -> None:
    """/help: краткая справка с командами и лимитом демо."""
    await message.answer(_help_text())


@router.message(Command("newtrip"), StateFilter("*"))
async def cmd_newtrip(message: Message, state: FSMContext) -> None:
    """/newtrip: новая анкета (как кнопка «🎯 Спланировать поездку», §4.5)."""
    await state.clear()
    await start_survey(message, state)


@router.message(Command("cancel"), StateFilter("*"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    """/cancel: очистить FSM и вернуться в главное меню."""
    await state.clear()
    await message.answer("✅ Действие отменено.", reply_markup=main_menu_kb())


@router.callback_query(SurveyCb.filter(F.action == "menu"))
async def cb_menu(cb: CallbackQuery, callback_data: SurveyCb, state: FSMContext) -> None:
    """Кнопки главного меню: планирование, поездки, справка."""
    if cb.message is None:
        await cb.answer()
        return
    if callback_data.value == "plan":
        await cb.answer()
        await start_survey(cb.message, state, edit=True)  # запускаем анкету с первого шага
    elif callback_data.value == "trips":
        await cb.answer()
        await show_trips(cb.message, state, edit=True, username=cb.from_user.username)
    elif callback_data.value == "help":
        await cb.answer()
        await cb.message.answer(_help_text())
    else:
        await cb.answer()
