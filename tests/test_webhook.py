"""Тесты webhook-сервера: aiohttp TestClient без сети, dp — заглушка (мок)."""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Update
from aiohttp.test_utils import TestClient, TestServer

from app.bot.webhook import WEBHOOK_PATH, create_app

SECRET = "test-secret"
_HEADERS = {"X-Telegram-Bot-Api-Secret-Token": SECRET}

# Минимальный валидный апдейт Telegram Bot API: сообщение с текстом /start.
UPDATE_DATA = {
    "update_id": 1,
    "message": {
        "message_id": 1,
        "date": 1730000000,
        "from": {"id": 42, "is_bot": False, "first_name": "Тест"},
        "chat": {"id": 42, "type": "private", "first_name": "Тест"},
        "text": "/start",
    },
}


@pytest.fixture
async def webhook_client(monkeypatch):
    """Клиент к create_app с моком dp.feed_webhook_update (без обращений к Telegram)."""
    monkeypatch.setenv("WEBHOOK_SECRET", SECRET)
    from app.config import get_settings

    get_settings.cache_clear()
    bot = Bot("123456:TEST-TOKEN")
    dp = Dispatcher()
    feed_mock = AsyncMock()
    dp.feed_webhook_update = feed_mock  # type: ignore[method-assign]
    async with TestClient(TestServer(create_app(bot, dp))) as client:
        yield client, bot, feed_mock
    get_settings.cache_clear()


async def test_healthz(webhook_client):
    client, _bot, feed_mock = webhook_client
    resp = await client.get("/healthz")
    assert resp.status == 200
    assert await resp.json() == {"status": "ok"}
    feed_mock.assert_not_awaited()


async def test_webhook_without_secret_header(webhook_client):
    client, _bot, feed_mock = webhook_client
    resp = await client.post(WEBHOOK_PATH, json=UPDATE_DATA)
    assert resp.status == 401
    feed_mock.assert_not_awaited()


async def test_webhook_wrong_secret(webhook_client):
    client, _bot, feed_mock = webhook_client
    resp = await client.post(
        WEBHOOK_PATH, json=UPDATE_DATA, headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"}
    )
    assert resp.status == 401
    feed_mock.assert_not_awaited()


async def test_webhook_valid_update(webhook_client):
    client, bot, feed_mock = webhook_client
    resp = await client.post(WEBHOOK_PATH, json=UPDATE_DATA, headers=_HEADERS)
    assert resp.status == 200
    assert await resp.json() == {"ok": True}
    feed_mock.assert_awaited_once()
    called_bot, called_update = feed_mock.await_args.args
    assert called_bot is bot
    assert isinstance(called_update, Update)
    assert called_update.update_id == 1
    assert called_update.message is not None
    assert called_update.message.text == "/start"


async def test_webhook_invalid_json(webhook_client):
    client, _bot, feed_mock = webhook_client
    resp = await client.post(WEBHOOK_PATH, data="not-json", headers=_HEADERS)
    assert resp.status == 400
    feed_mock.assert_not_awaited()
