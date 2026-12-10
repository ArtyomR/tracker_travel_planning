"""Тесты клавиатур: кнопка демо Mini App в главном меню (MINIAPP_URL)."""
from __future__ import annotations

import pytest

from app.bot.keyboards import main_menu_kb


def _button_texts(kb) -> list[str]:
    return [btn.text for row in kb.inline_keyboard for btn in row]


@pytest.mark.parametrize("env_url, expected", [("", 3), ("https://example.example/app/", 4)])
def test_main_menu_miniapp_button(monkeypatch, env_url, expected):
    """MINIAPP_URL пуст → кнопки нет; задан → web_app-кнопка последней строкой."""
    monkeypatch.setenv("MINIAPP_URL", env_url)  # приоритет выше .env — тест детерминирован
    kb = main_menu_kb()

    assert len(kb.inline_keyboard) == expected
    if env_url:
        last = kb.inline_keyboard[-1][0]
        assert last.text == "📱 Демо Mini App"
        assert last.web_app is not None and last.web_app.url == env_url
    else:
        assert "📱 Демо Mini App" not in _button_texts(kb)
