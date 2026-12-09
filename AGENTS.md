# AGENTS.md — правила работы в этом репозитории

## О проекте

Telegram-бот с ИИ для планирования путешествий, демоверсия. Единственная
спецификация — `spec.md` (принята заказчиком). Тексты для пользователя — на
русском. Комментарии/докстринги — на русском, лаконичные.

## Python on this machine (Windows) — не переустанавливать

Состояние: 2026-11-20, после чистки PATH.

- `python` и `python3` → Python 3.14.6 (Python Install Manager; shim `C:\Users\MSI\AppData\Local\Python\bin`). При ошибках вызова сначала проверяй `python -c "import sys; print(sys.executable)"` — не предлагай переустановку Python.
- Если `python` не находится — попробуй `py` (менеджер версий). Python из Microsoft Store не ставить (заглушки Store удалены намеренно).
- `pip` вызывай только как `python -m pip` — голый `pip` может ссылаться на остатки старого Python 3.11.
- В этом проекте — виртуальное окружение: `.venv\Scripts\python.exe` (Windows: `Scripts\`, не `bin\`); активация в Git Bash: `source .venv/Scripts/activate`.
- Зависимости ставить через uv: `uv pip install -r requirements-dev.txt` (или `uv venv` для нового окружения).

## Структура и контракты

- Слой хендлеров не содержит бизнес-логики — только aiogram и вызовы `app/services/*`.
- Вся работа с ИИ — только через `app/services/ai_service.py` (квоты §5.6 spec.md, журнал `ai_calls`).
- Конфиг — только через `app.config.get_settings()`; секреты в репозиторий не попадают.
- Схема БД — `app/db/models.py` (§7 spec.md); менять только вместе со spec.md.
- Тесты: `tests/`, запуск — `.venv/Scripts/python.exe -m pytest -q`; стиль — ruff (`uv run ruff check .` из корня).

## Запуск и проверка

- Локально: `RUN_MODE=polling`, нужен `BOT_TOKEN` в `.env` (будет предоставлен позже).
- Без токена допустимы: `.venv/Scripts/python.exe -m compileall -q app tests` и pytest.
