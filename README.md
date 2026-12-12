# Travel Planning Bot — Telegram-бот с ИИ для планирования путешествий (демоверсия)

Telegram-бот, который через адаптивную пошаговую анкету собирает предпочтения
путешественника, с помощью языковой модели (OpenRouter, бесплатные модели)
подбирает 2–3 концепта поездки и генерирует маршрут по дням с редактированием
и ориентировочным бюджетом. Разворачивается в облаке Railway.

Полная спецификация — [`spec.md`](spec.md) (функциональные требования §4, ИИ-логика §5,
архитектура §6, инфраструктура §8, чек-лист приёмки §9).

## Возможности демоверсии

- Адаптивная пошаговая анкета на inline-кнопках (FSM aiogram 3), шаг «Назад», прерывание командами.
- ИИ-подбор: 2–3 концепта поездки (направление, «почему подходит вам», ориентировочный бюджет, сезон).
- Маршрут по дням (утро/день/вечер): генерация, навигация по дням, перегенерация дня,
  замена пункта, заметки, полный перезапуск, сохранение поездки.
- Сохранённые поездки: `/mytrips` — список, просмотр, удаление.
- Надёжность ИИ: фолбэк-цепочка бесплатных моделей OpenRouter (429/5xx/таймаут → следующая модель).
- Хранение: SQLite (локально `data/bot.db`, на Railway — volume `/data/bot.db`).
- Инфраструктура: локально — long polling; на Railway — webhook + healthcheck `/healthz`.
- Прототип Telegram Mini App — статичный HTML (`miniapp/`, открывается в браузере; §10 spec.md).
  Дополнение (по решению разработчика, вне §10): прототип также открывается прямо из бота —
  кнопка «📱 Демо Mini App» в главном меню (задаётся переменной `MINIAPP_URL`) и кнопка чата;
  данные макета захардкожены, функциональный Mini App — этап 4 (§11).

## Как это выглядит

Скриншоты работающей демоверсии (деплой на Railway, реальные ответы ИИ).

**Сбор анкеты** — пошаговая, на inline-кнопках: прогресс «Шаг N из M»,
«⬅️ Назад», адаптивные шаги — шаг региона появляется только в режиме
«Предложи варианты» (§4.1 spec.md):

| Шаг 2 из 8: регион (адаптивный) | Шаг 6 из 8: мультивыбор интересов |
|---|---|
| ![Анкета: шаг 2 — климат или регион](docs/screenshots/survey-1.png) | ![Анкета: шаг 6 — мультивыбор интересов](docs/screenshots/survey-2.png) |

После последнего шага — сводка ответов и 2–3 концепта от ИИ (направление,
«почему подходит вам», ориентировочный бюджет, лучший сезон):

![Сводка анкеты и варианты от ИИ](docs/screenshots/survey-3.png)

**Маршрут по дням** — слоты «Утро / День / Вечер», стоимость пунктов и
ориентировочный бюджет за день; под сообщением — навигация ◀ ▶, перегенерация
дня, замена пункта, заметка, сохранение поездки (§4.3 spec.md):

| День 1 из 7 | День 2 из 7 — навигация ◀ ▶ |
|---|---|
| ![План: день 1 из 7](docs/screenshots/plan-day-1.png) | ![План: день 2 из 7 — навигация](docs/screenshots/plan-day-2.png) |

**Mini App (прототип)** — статичный HTML (`miniapp/`), открывается в браузере
или прямо из бота — кнопка «📱 Демо Mini App» в главном меню; данные макета
захардкожены (§10 spec.md):

| Главный экран: поездки-заглушки | Новая поездка: шаг 1 из 7 |
|---|---|
| ![Mini App: главный экран](docs/screenshots/mini-app-1.png) | ![Mini App: новая поездка, шаг 1 из 7](docs/screenshots/mini-app-2.png) |

## Структура проекта

```
tracker_travel_planning/
├── app/
│   ├── ai/                  # клиент OpenRouter, фолбэк-цепочка, промпты, pydantic-схемы
│   ├── bot/
│   │   ├── handlers/        # роутеры aiogram: start, survey, …
│   │   ├── keyboards.py     # inline-клавиатуры
│   │   └── webhook.py       # aiohttp-сервер webhook + GET /healthz (Railway)
│   ├── db/                  # модели SQLAlchemy, движок, репозитории
│   ├── services/            # бизнес-логика: анкета, ИИ (квоты §5.6), поездки
│   ├── config.py            # pydantic-settings: переменные окружения
│   └── main.py              # точка входа: polling (локально) / webhook (Railway)
├── miniapp/                 # статичный HTML-прототип Mini App
├── tests/                   # pytest (юнит-тесты без сети)
├── Dockerfile               # образ для Railway (python:3.13-slim)
├── .dockerignore
├── requirements.txt         # прод-зависимости
├── requirements-dev.txt     # + pytest, pytest-asyncio, ruff
├── pyproject.toml
├── .env.example             # шаблон переменных окружения
└── spec.md                  # спецификация (единственный источник требований)
```

## Локальный запуск (Windows)

Нужен Python 3.12+ и [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
# 1. Виртуальное окружение
uv venv

# 2. Активация
source .venv/Scripts/activate        # Git Bash
# PowerShell: .venv\Scripts\Activate.ps1
# cmd:        .venv\Scripts\activate.bat

# 3. Зависимости
uv pip install -r requirements-dev.txt

# 4. Переменные окружения
copy .env.example .env               # PowerShell: Copy-Item .env.example .env
#    и заполните BOT_TOKEN и OPENROUTER_API_KEY (см. ниже)

# 5. Запуск (режим polling — по умолчанию)
.venv\Scripts\python.exe -m app.main
```

Где взять ключи:

| Что | Где |
|---|---|
| `BOT_TOKEN` | Telegram → [@BotFather](https://t.me/BotFather) → `/newbot` → токен в ответном сообщении |
| `OPENROUTER_API_KEY` | [openrouter.ai](https://openrouter.ai) → регистрация → Keys → Create Key. Бесплатный план, депозит не требуется |

База данных SQLite создаётся автоматически при старте (`data/bot.db`, путь из `DB_PATH`).

Локально используется режим **polling** (`RUN_MODE=polling`) — webhook не нужен.
Режим `webhook` предназначен для Railway: Telegram требует публичный HTTPS-домен,
поэтому локально он используется только для проверки HTTP-сервера.

## Команды бота и лимиты демо

| Команда | Действие |
|---|---|
| `/start` | Приветствие, главное меню (начало новой сессии) |
| `/newtrip` | Новая анкета |
| `/mytrips` | Список сохранённых поездок |
| `/cancel` | Прервать текущий сценарий |
| `/help` | Справка (включая напоминание о лимите) |

Лимиты демоверсии (spec.md §5.6):

- **10 ИИ-запросов на сессию** (сессия начинается с `/start`, завершается при неактивности
  свыше 6 часов; новый `/start` обнуляет счётчик). Ретраи и переходы по фолбэк-цепочке
  считаются одним запросом; сбой ИИ лимит не расходует.
- Защитный **суточный потолок — 30 ИИ-запросов** на пользователя (`AI_DAILY_LIMIT`).
- При исчерпании лимита функции без ИИ (просмотр поездок, заметки, навигация) продолжают работать.

> Внимание: демоверсия использует только бесплатные модели OpenRouter с суффиксом `:free`.
> Состав бесплатных моделей у OpenRouter **меняется** — перед запуском сверьте цепочку
> `AI_MODELS` со страницей <https://openrouter.ai/models> (фильтр по «:free»).
> Бесплатный план: ~50 запросов/сутки на аккаунт (проверить при настройке).

## Тесты

```bash
.venv\Scripts\python.exe -m pytest -q   # или: uv run pytest -q
uv run ruff check .                     # стиль кода
```

Тесты не обращаются к сети: OpenRouter и Telegram замоканы, БД — временный файл.

## Деплой на Railway

Спецификация §8.2: webhook-режим, healthcheck `/healthz`, SQLite на volume `/data`.

### Вариант А — через сайт (рекомендуется)

1. **Репозиторий.** Загрузите код в GitHub.

2. **Проект.** [railway.app](https://railway.app) → New Project → **Deploy from GitHub repo**
   → выберите репозиторий. Railway обнаружит `Dockerfile` и соберёт образ.

3. **Volume (обязательно, персистентность данных).**
   В карточке сервиса откройте вкладку **Data** → **Create Volume** →
   mount path: **`/data`**. Иначе все поездки пропадут при рестарте.

4. **Variables** (вкладка Variables сервиса) — минимум для запуска:

   | Переменная | Значение на Railway | Комментарий |
   |---|---|---|
   | `BOT_TOKEN` | токен от @BotFather | |
   | `OPENROUTER_API_KEY` | ключ OpenRouter | |
   | `AI_MODELS` | цепочка `:free`-моделей, через запятую | скопируйте из `.env.example`, сверьте с openrouter.ai/models |
   | `DB_PATH` | `sqlite+aiosqlite:////data/bot.db` | **4 слэша** = абсолютный путь `/data/bot.db` на volume |
   | `RUN_MODE` | `webhook` | |
   | `WEBHOOK_URL` | `https://<домен>.up.railway.app` | домен из шага 5 |
   | `WEBHOOK_SECRET` | произвольная случайная строка | проверяется в заголовке `X-Telegram-Bot-Api-Secret-Token` |
   | `AI_SESSION_LIMIT` | `10` | лимит демо, §5.6 |
   | `AI_DAILY_LIMIT` | `30` | суточный потолок |
   | `MINIAPP_URL` (опц.) | `https://<user>.github.io/<repo>/miniapp/` | URL прототипа Mini App; кнопка «📱 Демо Mini App» в меню. Пусто = скрыта |

5. **Публичный домен.** Settings → Networking → **Generate Domain**
   (Railway привяжет домен к порту из `EXPOSE`/`PORT`). Скопируйте домен в `WEBHOOK_URL` (шаг 4).

6. **Healthcheck.** Settings → Healthcheck → путь **`/healthz`**
   (Railway будет считать деплой успешным только при `200` от этого эндпоинта).

7. **Рестарт сервиса** (Deploy → Restart) — сервис поднимется уже со всеми переменными.
   В логах ожидаемо:
   ```
   INFO app.bot.webhook: Webhook установлен: https://<домен>.up.railway.app/webhook
   INFO app.bot.webhook: HTTP-сервер слушает 0.0.0.0:<PORT> (webhook /webhook, healthz /healthz)
   ```

8. **Проверка (критерий приёмки, spec.md §9):**
   - открыть `https://<домен>.up.railway.app/healthz` → `{"status": "ok"}`;
   - в боте: `/start` → анкета → подбор → сохранить поездку;
   - нажать **Restart** у сервиса → после подъёма `/mytrips` → поездка на месте
     (персистентность на volume).

### Вариант Б — Railway CLI

```bash
npm i -g @railway/cli
railway login
railway init                    # связать каталог с проектом
railway up                      # сборка и деплой (Dockerfile)
railway variables --set "BOT_TOKEN=..." "DB_PATH=sqlite+aiosqlite:////data/bot.db" \
    "RUN_MODE=webhook" "WEBHOOK_SECRET=..." ...
# volume (/data), публичный домен и healthcheck удобнее настроить в интерфейсе (шаги 3, 5, 6 выше)
railway domain                  # сгенерировать домен для WEBHOOK_URL
```

### Стоимость

Тариф Hobby ≈ $5/мес + volume ~$0.25/ГБ/мес; ИИ-токены — 0 ₽ (только `:free`-модели).
Прототип `miniapp/` при желании размещается отдельным Static Site на том же тарифе (§8.2).

## Переменные окружения

Все переменные задаются в `.env` локально (шаблон — `.env.example`) или в
Railway Variables; секреты в репозиторий не попадают (`.env` в `.gitignore`).

| Переменная | По умолчанию | Описание |
|---|---|---|
| `BOT_TOKEN` | — (обязателен) | Токен бота от @BotFather |
| `OPENROUTER_API_KEY` | — | Ключ API OpenRouter (обязателен для ИИ-функций) |
| `AI_MODELS` | 5 `:free`-моделей (см. `.env.example`) | Цепочка моделей с фолбэком, через запятую; порядок = порядок перебора (§5.2) |
| `DB_PATH` | `sqlite+aiosqlite:///data/bot.db` | Строка подключения SQLAlchemy (SQLite). На Railway — `sqlite+aiosqlite:////data/bot.db` (volume `/data`) |
| `RUN_MODE` | `polling` | `polling` — локально; `webhook` — Railway |
| `WEBHOOK_URL` | пусто | Публичный URL бота, только для `RUN_MODE=webhook` (например `https://<домен>.up.railway.app`) |
| `WEBHOOK_SECRET` | `change-me` | Секрет проверки запросов Telegram к webhook (произвольная строка) |
| `AI_SESSION_LIMIT` | `10` | Лимит ИИ-запросов на сессию пользователя (§5.6) |
| `AI_DAILY_LIMIT` | `30` | Защитный суточный потолок ИИ-запросов на пользователя (§5.6) |
| `AI_TIMEOUT_SELECTION` | `60` | Таймаут запроса подбора концептов, сек (§5.5) |
| `AI_TIMEOUT_ITINERARY` | `90` | Таймаут запроса маршрута, сек (§5.5) |
| `AI_TOTAL_SLA` | `120` | Общий SLA ответа пользователю, сек (§5.5) |
| `MINIAPP_URL` | пусто | Публичный URL прототипа Mini App (§10); если задан — в главном меню появляется кнопка «📱 Демо Mini App» |
| `LOG_LEVEL` | `INFO` | Уровень логирования (stdout) |
| `PORT` | `8080` | Порт HTTP-сервера webhook; на Railway задаётся автоматически |

## Дальнейшее развитие

Этапы после демоверсии — в spec.md §11: модуль бюджета и туристические API (этап 2),
ИИ-помощник с контекстом поездки и экспорт (этап 3), функциональный Mini App и
продакшн-стек (Postgres, CI/CD, мониторинг) (этап 4).
