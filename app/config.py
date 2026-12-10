"""Конфигурация приложения (pydantic-settings, чтение .env / окружения).

Единая точка доступа: get_settings() (кэшируется; в тестах — cache_clear + env).
"""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

# Цепочка бесплатных моделей с фолбэком по умолчанию (§5.2 spec.md).
# Состав :free-моделей OpenRouter меняется — сверять на момент запуска.
# ID сверены с каталогом OpenRouter 2026-12-09.
DEFAULT_AI_MODELS = (
    "google/gemma-4-26b-a4b-it:free,"
    "nvidia/nemotron-3-ultra-550b-a55b:free,"
    "google/gemma-4-31b-it:free"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    bot_token: str = ""
    openrouter_api_key: str = ""
    ai_models: str = DEFAULT_AI_MODELS
    db_path: str = "sqlite+aiosqlite:///data/bot.db"

    # polling (локально) | webhook (Railway)
    run_mode: str = "polling"
    webhook_url: str = ""
    webhook_secret: str = "change-me"

    # Публичный URL прототипа Mini App (§10); пусто = кнопка в меню скрыта
    miniapp_url: str = ""

    # Лимиты ИИ-запросов (§5.6 spec.md)
    ai_session_limit: int = 10
    ai_daily_limit: int = 30

    # Таймауты ИИ, секунды (§5.5 spec.md)
    ai_timeout_selection: int = 60
    ai_timeout_itinerary: int = 90
    ai_total_sla: int = 120

    log_level: str = "INFO"

    @property
    def ai_models_list(self) -> list[str]:
        return [m.strip() for m in self.ai_models.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
