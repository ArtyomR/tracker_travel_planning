"""Тесты слоя БД: пользователи, анкеты, поездки, квоты по ai_calls."""
from __future__ import annotations

from app.db import repos


async def test_user_get_or_create(initialized_db) -> None:
    user = await repos.get_or_create_user(100, "tester")
    again = await repos.get_or_create_user(100, "tester2")
    assert user.id == again.id
    assert again.username == "tester2"
    other = await repos.get_or_create_user(200)
    assert other.id != user.id


async def test_trip_crud_and_quota(initialized_db) -> None:
    user = await repos.get_or_create_user(42, "u")
    survey = await repos.save_survey(user.id, {"destination": "Япония"})
    trip = await repos.create_trip(
        user.id,
        survey.id,
        title="Токио",
        destination="Япония",
        summary="7 дней",
        budget_estimate="70–90 тыс ₽",
        days=[{"day_number": 1, "title": "Прибытие"}],
    )
    assert trip.status == "draft"

    trips = await repos.list_trips(user.id, only_saved=True)
    assert trips == []

    await repos.save_trip(trip.id)
    assert len(await repos.list_trips(user.id, only_saved=True)) == 1

    await repos.update_trip_days(trip.id, [{"day_number": 1, "title": "Обновлено"}])
    refreshed = await repos.get_trip(trip.id)
    assert repos.parse_trip_days(refreshed)[0]["title"] == "Обновлено"  # type: ignore[arg-type]

    await repos.log_ai_call(user.id, "selection", model="m1")
    await repos.log_ai_call(user.id, "itinerary", model="m2")
    await repos.log_ai_call(user.id, "selection", status="error")  # не считается
    await repos.log_session_reset(user.id)
    await repos.log_ai_call(user.id, "selection", model="m3")

    session_used, day_used = await repos.quota_usage(user.id)
    assert session_used == 1  # после сброса сессии только один успешный вызов
    assert day_used == 3  # суточная квота не сбрасывается session_reset (все 3 успешных сегодня)

    await repos.delete_trip(trip.id)
    assert await repos.get_trip(trip.id) is None
