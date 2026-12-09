"""Движок SQLAlchemy + фабрика сессий + инициализация БД (демоверсия:
CREATE TABLE IF NOT EXISTS при старте)."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db.models import Base

_engine = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def _ensure_sqlite_dir(db_path: str) -> None:
    """Создаёт каталог для файла SQLite (например data/ для data/bot.db)."""
    if db_path.startswith("sqlite"):
        db_file = db_path.split("///")[-1]
        if db_file and db_file != ":memory:":
            parent = Path(db_file).parent
            if str(parent) not in ("", "."):
                parent.mkdir(parents=True, exist_ok=True)


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _engine, _sessionmaker
    if _engine is None:
        settings = get_settings()
        _ensure_sqlite_dir(settings.db_path)
        _engine = create_async_engine(settings.db_path, echo=False)
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    assert _sessionmaker is not None
    return _sessionmaker


async def init_db() -> None:
    get_sessionmaker()
    async with _engine.begin() as conn:  # type: ignore[union-attr]
        await conn.run_sync(Base.metadata.create_all)


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        yield session


def reset_db() -> None:
    """Сброс кэша движка (для тестов: после смены DB_PATH в окружении)."""
    global _engine, _sessionmaker
    _engine = None
    _sessionmaker = None
