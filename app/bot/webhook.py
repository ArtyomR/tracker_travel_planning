"""Webhook-режим: aiohttp-сервер для апдейтов Telegram и healthcheck (Railway).

Вызывается из app.main при RUN_MODE=webhook (spec.md §8.2):
- POST /webhook — апдейты Telegram с проверкой заголовка X-Telegram-Bot-Api-Secret-Token;
- GET /healthz — healthcheck Railway (200 {"status": "ok"}).
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal

from aiogram import Bot, Dispatcher
from aiogram.types import Update
from aiohttp import web

from app.config import get_settings

logger = logging.getLogger(__name__)

WEBHOOK_PATH = "/webhook"
DEFAULT_PORT = 8080
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"

# Типизированные ключи aiohttp App (вместо строковых — нет NotAppKeyWarning).
BOT_KEY = web.AppKey[Bot]("bot")
DP_KEY = web.AppKey[Dispatcher]("dp")
SECRET_KEY = web.AppKey[str]("webhook_secret")


def create_app(bot: Bot, dp: Dispatcher) -> web.Application:
    """Собирает aiohttp-приложение (вынесено отдельно — используется в тестах)."""
    settings = get_settings()
    app = web.Application()
    app[BOT_KEY] = bot
    app[DP_KEY] = dp
    app[SECRET_KEY] = settings.webhook_secret
    app.router.add_get("/healthz", healthz)
    app.router.add_post(WEBHOOK_PATH, telegram_webhook)
    return app


async def healthz(request: web.Request) -> web.Response:
    """Healthcheck для Railway (spec.md §8.2)."""
    return web.json_response({"status": "ok"})


async def telegram_webhook(request: web.Request) -> web.Response:
    """Приём апдейта от Telegram: проверка секрета → dp.feed_webhook_update."""
    secret = request.headers.get(SECRET_HEADER, "")
    if secret != request.app[SECRET_KEY]:
        logger.warning("Webhook: неверный/отсутствующий секрет-токен — 401")
        return web.json_response({"error": "unauthorized"}, status=401)
    try:
        update = Update.model_validate(await request.json())
    except ValueError:
        # Telegram шлёт корректный JSON; невалидное тело — наша защита от мусора.
        logger.warning("Webhook: невалидный JSON/апдейт — 400")
        return web.json_response({"error": "bad request"}, status=400)
    try:
        await request.app[DP_KEY].feed_webhook_update(request.app[BOT_KEY], update)
    except Exception:
        # Ошибка уже залогирована диспетчером; 200 — чтобы Telegram не ретраил бесконечно.
        logger.exception("Webhook: апдейт обработан с ошибкой")
    return web.json_response({"ok": True}, status=200)


async def run_webhook(bot: Bot, dp: Dispatcher) -> None:
    """Устанавливает webhook, поднимает aiohttp-сервер и работает до остановки."""
    settings = get_settings()
    if not settings.webhook_url:
        raise SystemExit(
            "WEBHOOK_URL не задан — для RUN_MODE=webhook укажите публичный URL бота "
            "(на Railway: https://<домен>.up.railway.app), см. README.md."
        )
    if settings.webhook_secret == "change-me":
        logger.warning("WEBHOOK_SECRET оставлен по умолчанию — задайте произвольную строку!")

    url = f"{settings.webhook_url.rstrip('/')}{WEBHOOK_PATH}"
    await bot.set_webhook(url, secret_token=settings.webhook_secret, drop_pending_updates=True)
    logger.info("Webhook установлен: %s", url)

    host = "0.0.0.0"
    port = _resolve_port()

    runner = web.AppRunner(create_app(bot, dp))
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    logger.info(
        "HTTP-сервер слушает %s:%s (webhook %s, healthz /healthz)", host, port, WEBHOOK_PATH
    )

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            # Windows: обработка остановки — на уровне процесса (Ctrl+C).
            pass

    try:
        await stop.wait()
    finally:
        await runner.cleanup()
        await bot.session.close()
        logger.info("Webhook-сервер остановлен, сессия бота закрыта")


def _resolve_port() -> int:
    """Порт из окружения (Railway задаёт PORT); по умолчанию 8080."""
    raw = os.getenv("PORT", str(DEFAULT_PORT))
    try:
        return int(raw)
    except ValueError:
        logger.warning("PORT=%r не число — используем %s", raw, DEFAULT_PORT)
        return DEFAULT_PORT
