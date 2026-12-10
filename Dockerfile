# Образ демоверсии для деплоя на Railway (spec.md §8.2).
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080

WORKDIR /app

# Слой с зависимостями — отдельно, для кэширования сборки
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Код приложения (без тестов/секретов — см. .dockerignore)
COPY app/ ./app/
COPY miniapp/ ./miniapp/

# /data — точка монтирования Railway Volume (SQLite). Контейнер работает от
# root: Railway монтирует volume с владельцем root, и non-root пользователь
# не может создать файл БД (sqlite3.OperationalError: unable to open database file).
RUN mkdir -p /data

EXPOSE 8080

CMD ["python", "-m", "app.main"]
