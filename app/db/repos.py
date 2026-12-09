"""Репозитории БД (демоверсия — тонкие функции над SQLAlchemy).

Все функции открывают собственную сессию через get_session().
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select

from app.db.database import get_session
from app.db.models import AiCall, Survey, Trip, User


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


# --- Пользователи / анкеты -------------------------------------------------


async def get_or_create_user(tg_id: int, username: str | None = None) -> User:
    async with get_session() as session:
        user = await session.scalar(select(User).where(User.tg_id == tg_id))
        if user is None:
            user = User(tg_id=tg_id, username=username)
            session.add(user)
            await session.commit()
            await session.refresh(user)
        elif username and username != user.username:
            user.username = username
            await session.commit()
        return user


async def save_survey(user_id: int, answers: dict[str, Any]) -> Survey:
    async with get_session() as session:
        survey = Survey(user_id=user_id, answers_json=json.dumps(answers, ensure_ascii=False))
        session.add(survey)
        await session.commit()
        await session.refresh(survey)
        return survey


async def get_survey(survey_id: int) -> Survey | None:
    async with get_session() as session:
        return await session.get(Survey, survey_id)


# --- Поездки ---------------------------------------------------------------


async def create_trip(
    user_id: int,
    survey_id: int | None,
    *,
    title: str,
    destination: str,
    summary: str = "",
    budget_estimate: str = "",
    days: list[dict[str, Any]] | None = None,
    status: str = "draft",
) -> Trip:
    async with get_session() as session:
        trip = Trip(
            user_id=user_id,
            survey_id=survey_id,
            title=title,
            destination=destination,
            summary=summary,
            budget_estimate=budget_estimate,
            days_json=json.dumps(days or [], ensure_ascii=False),
            status=status,
        )
        session.add(trip)
        await session.commit()
        await session.refresh(trip)
        return trip


async def list_trips(user_id: int, only_saved: bool = False) -> list[Trip]:
    async with get_session() as session:
        stmt = select(Trip).where(Trip.user_id == user_id)
        if only_saved:
            stmt = stmt.where(Trip.status == "saved")
        stmt = stmt.order_by(Trip.created_at.desc())
        return list((await session.scalars(stmt)).all())


async def get_trip(trip_id: int) -> Trip | None:
    async with get_session() as session:
        return await session.get(Trip, trip_id)


async def update_trip_days(trip_id: int, days: list[dict[str, Any]]) -> None:
    async with get_session() as session:
        trip = await session.get(Trip, trip_id)
        if trip is not None:
            trip.days_json = json.dumps(days, ensure_ascii=False)
            await session.commit()


async def update_trip_meta(
    trip_id: int,
    *,
    title: str | None = None,
    summary: str | None = None,
    budget_estimate: str | None = None,
) -> None:
    async with get_session() as session:
        trip = await session.get(Trip, trip_id)
        if trip is not None:
            if title is not None:
                trip.title = title
            if summary is not None:
                trip.summary = summary
            if budget_estimate is not None:
                trip.budget_estimate = budget_estimate
            await session.commit()


async def save_trip(trip_id: int) -> None:
    """Помечает поездку сохранённой (status='saved')."""
    async with get_session() as session:
        trip = await session.get(Trip, trip_id)
        if trip is not None:
            trip.status = "saved"
            await session.commit()


async def delete_trip(trip_id: int) -> None:
    async with get_session() as session:
        await session.execute(delete(Trip).where(Trip.id == trip_id))
        await session.commit()


def parse_trip_days(trip: Trip) -> list[dict[str, Any]]:
    return json.loads(trip.days_json or "[]")


# --- Журнал ИИ / квоты -----------------------------------------------------


async def log_ai_call(
    user_id: int | None,
    call_type: str,
    *,
    model: str = "-",
    status: str = "ok",
    latency_ms: int = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
) -> None:
    async with get_session() as session:
        session.add(
            AiCall(
                user_id=user_id,
                call_type=call_type,
                model=model,
                status=status,
                latency_ms=latency_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )
        )
        await session.commit()


async def log_session_reset(user_id: int) -> None:
    """Фиксирует начало новой сессии (сброс счётчика сессии, §5.6)."""
    await log_ai_call(user_id, "session_reset", status="reset")


async def quota_usage(user_id: int) -> tuple[int, int]:
    """Возвращает (использовано_в_сессии, использовано_за_сутки) по ai_calls.

    Учитываются только успешные генерации (status='ok'), session_reset не считается.
    """
    async with get_session() as session:
        rows = (
            (
                await session.execute(
                    select(AiCall.created_at, AiCall.call_type, AiCall.status)
                    .where(AiCall.user_id == user_id)
                    .order_by(AiCall.created_at, AiCall.id)
                )
            )
            .all()
        )
    session_start: datetime | None = None
    for created_at, call_type, _status in rows:
        if call_type == "session_reset":
            session_start = _as_utc(created_at)

    now = datetime.now(UTC).date()
    session_used = 0
    day_used = 0
    for created_at, call_type, status in rows:
        if status != "ok" or call_type == "session_reset":
            continue
        ts = _as_utc(created_at)
        if session_start is None or ts >= session_start:
            session_used += 1
        if ts.date() == now:
            day_used += 1
    return session_used, day_used
