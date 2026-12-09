"""Общие фикстуры тестов: временная БД на каждый тест, сброс кэша конфига."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("DB_PATH", f"sqlite+aiosqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("BOT_TOKEN", "123456:TEST-TOKEN")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    from app.config import get_settings
    from app.db.database import reset_db

    get_settings.cache_clear()
    reset_db()
    yield
    get_settings.cache_clear()
    reset_db()


@pytest.fixture
async def initialized_db():
    from app.db.database import init_db

    await init_db()
    return None
