"""Промпты для ИИ-запросов (§5.3, §5.4 spec.md).

Чистые функции без сети: собирают список сообщений в формате OpenAI
([{"role": ..., "content": ...}]). JSON-схемы в тексте — дословно из §5.4 spec.md
(комментарии-пояснения нужны самой модели).
"""
from __future__ import annotations

import json

# Единый системный промпт (§5.3 spec.md).
SYSTEM_PROMPT = (
    "Ты — персональный планировщик путешествий. Помогаешь пользователю выбрать "
    "направление и составить маршрут по его анкете.\n"
    "Правила:\n"
    "1. География не ограничена: весь мир открыт для подбора, выбирай лучшее под запрос.\n"
    "2. Называй только реально существующие места, районы, достопримечательности "
    "и активности. Выдумывать места и названия запрещено.\n"
    "3. Цены и бюджет указывай только ориентировочными диапазонами и обязательно "
    "помечай приблизительность (например: «~», «ориентировочно», «цены могут "
    "меняться»). Точные цены запрещены.\n"
    "4. Отвечай всегда на русском языке.\n"
    "5. Твой ответ — ТОЛЬКО валидный JSON по схеме из запроса пользователя. "
    "Без markdown, без ограждений кода, без пояснений до или после JSON.\n"
    "6. Если пользователь путешествует семьёй с детьми — все предложения должны "
    "быть kid-friendly: безопасно, удобно и интересно детям.\n"
    "7. Если темп поездки «спокойный» — в каждом слоте дня (утро/день/вечер) "
    "закладывай не более 2 пунктов программы.\n"
    "8. «Особые пожелания» пользователя учитывай дословно."
)

# Схемы ответа — дословно из §5.4 spec.md (jsonc-комментарии — пояснения для модели).
_SELECTION_SCHEMA = """{
  "concepts": [
    {
      "title": "string",
      "destination": "string",           // страна/город(а)
      "why_fit": "string",               // 2–3 предложения
      "budget_estimate": "string",       // диапазон, напр. «70–90 тыс ₽ на человека»
      "best_season": "string"
    }
  ]                                      // ровно 2–3 элемента
}"""

_ITINERARY_SCHEMA = """{
  "days": [
    {
      "day_number": 1,
      "title": "string",
      "slots": {
        "morning":   { "title": "string", "description": "string", "cost": "string" },
        "afternoon": { "title": "string", "description": "string", "cost": "string" },
        "evening":   { "title": "string", "description": "string", "cost": "string" }
      },
      "day_budget_note": "string"        // ориентировочные расходы за день
    }
  ]
}"""

# Схемы частичных операций — в стиле §5.4 (spec их не фиксирует).
_REGEN_DAY_SCHEMA = """{
  "day": {
    "day_number": 1,
    "title": "string",
    "slots": {
      "morning":   { "title": "string", "description": "string", "cost": "string" },
      "afternoon": { "title": "string", "description": "string", "cost": "string" },
      "evening":   { "title": "string", "description": "string", "cost": "string" }
    },
    "day_budget_note": "string"          // ориентировочные расходы за день
  }
}"""

_REPLACE_ITEM_SCHEMA = """{
  "item": { "title": "string", "description": "string", "cost": "string" },
  "rationale": "string"                  // 1–2 предложения: почему замена подходит
}"""

_SLOT_LABELS = {"morning": "утро", "afternoon": "день", "evening": "вечер"}
_ALLOWED_SLOTS = tuple(_SLOT_LABELS)

_DESTINATION_MODES = {"specific": "конкретное направление", "suggest": "предложить варианты"}
_BUDGETS = {
    "lt50k": "до 50 тыс ₽ на человека",
    "50-100k": "50–100 тыс ₽ на человека",
    "100-200k": "100–200 тыс ₽ на человека",
    "unlimited": "без ограничений",
}
_COMPOSITIONS = {
    "solo": "один путешественник",
    "couple": "пара",
    "family": "семья с детьми",
    "group": "компания друзей",
}
_INTERESTS = {
    "beach": "пляжи",
    "nature": "природа",
    "architecture": "архитектура",
    "museums": "музеи",
    "food": "гастрономия",
    "active": "активный отдых",
    "shopping": "шопинг",
    "nightlife": "ночная жизнь",
}
_PACES = {"intense": "насыщенный", "moderate": "умеренный", "relaxed": "спокойный"}


def _answers_to_text(answers: dict) -> str:
    """Русская сериализация анкеты для пользовательского промпта (§5.3)."""
    mode = _DESTINATION_MODES.get(str(answers.get("destination_mode", "")), "не указано")
    if answers.get("destination_mode") == "specific" and answers.get("destination"):
        destination = str(answers["destination"])
    else:
        destination = "предложить варианты (подбери за меня)"
    region = str(answers.get("region") or "").strip()
    if not region or region == "any":
        region = "не важно (любой регион мира)"
    try:
        duration = int(answers.get("duration_days"))
    except (TypeError, ValueError):
        duration = 0
    budget = _BUDGETS.get(str(answers.get("budget", "")), "не указан")
    composition = _COMPOSITIONS.get(str(answers.get("composition", "")), "не указан")
    interests_raw = answers.get("interests") or []
    interests = ", ".join(_INTERESTS.get(str(i), str(i)) for i in interests_raw) or "не указаны"
    pace = _PACES.get(str(answers.get("pace", "")), "не указан")
    wishes = str(answers.get("wishes") or "").strip() or "нет"
    return (
        f"Режим направления: {mode}\n"
        f"Направление: {destination}\n"
        f"Регион: {region}\n"
        f"Длительность: {duration} дн.\n"
        f"Бюджет: {budget}\n"
        f"Состав: {composition}\n"
        f"Интересы: {interests}\n"
        f"Темп: {pace}\n"
        f"Особые пожелания: {wishes}"
    )


def _messages(user_content: str) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def selection_messages(answers: dict) -> list[dict]:
    """Промпт подбора: 2–3 концепции путешествия (схема §5.4)."""
    user = (
        "Тип запроса: selection — подбор концепций путешествия.\n\n"
        f"Анкета пользователя:\n{_answers_to_text(answers)}\n\n"
        "Задача: предложи ровно 2–3 максимально подходящие концепции путешествия. "
        "Концепции должны заметно различаться направлением или стилем отдыха.\n\n"
        "Формат ответа (строго по схеме):\n"
        f"{_SELECTION_SCHEMA}"
    )
    return _messages(user)


def itinerary_messages(answers: dict, concept: dict, days: int) -> list[dict]:
    """Промпт маршрута: подробный план на `days` дней по выбранной концепции."""
    concept_text = json.dumps(concept, ensure_ascii=False, indent=2)
    user = (
        f"Тип запроса: itinerary — подробный маршрут на {days} дн.\n\n"
        f"Анкета пользователя:\n{_answers_to_text(answers)}\n\n"
        f"Выбранная концепция:\n{concept_text}\n\n"
        f"Задача: составь маршрут ровно на {days} дн. по выбранной концепции. "
        f"day_number — последовательные числа от 1 до {days}. В каждом слоте — "
        "конкретные существующие места с ориентировочной стоимостью.\n\n"
        "Формат ответа (строго по схеме):\n"
        f"{_ITINERARY_SCHEMA}"
    )
    return _messages(user)


def regen_day_messages(answers: dict, days: list[dict], day_number: int) -> list[dict]:
    """Промпт перегенерации одного дня: контекст всего маршрута + анкета."""
    days_text = json.dumps(days, ensure_ascii=False, indent=2)
    user = (
        f"Тип запроса: regen_day — перегенерация дня {day_number} маршрута.\n\n"
        f"Анкета пользователя:\n{_answers_to_text(answers)}\n\n"
        f"Текущий маршрут целиком (контекст):\n{days_text}\n\n"
        f"Задача: придумай день {day_number} заново — принципиально другой план, "
        f"в стиле остального маршрута и по анкете. day_number в ответе должен быть "
        f"равен {day_number}.\n\n"
        "Формат ответа (строго по схеме):\n"
        f"{_REGEN_DAY_SCHEMA}"
    )
    return _messages(user)


def replace_item_messages(answers: dict, days: list[dict], day_number: int, slot: str) -> list[dict]:
    """Промпт замены одного пункта: одна альтернатива слота дня."""
    if slot not in _ALLOWED_SLOTS:
        raise ValueError(f"slot должен быть одним из {_ALLOWED_SLOTS}, получен: {slot!r}")
    days_text = json.dumps(days, ensure_ascii=False, indent=2)
    label = _SLOT_LABELS[slot]
    user = (
        f"Тип запроса: replace_item — замена одного пункта дня.\n\n"
        f"Анкета пользователя:\n{_answers_to_text(answers)}\n\n"
        f"Текущий маршрут целиком (контекст):\n{days_text}\n\n"
        f"Задача: предложи ОДНУ альтернативу вместо текущего пункта слота "
        f"«{label}» (slot: {slot}) дня {day_number}. Альтернатива должна быть "
        "другим реально существующим местом того же типа (смотреться уместно в "
        "этот слот и этот день).\n\n"
        "Формат ответа (строго по схеме):\n"
        f"{_REPLACE_ITEM_SCHEMA}"
    )
    return _messages(user)


def repair_messages(messages: list[dict], raw_output: str) -> list[dict]:
    """Промпт «ремонта» JSON: тот же диалог + показанный ответ + требование исправить."""
    return [
        *messages,
        {"role": "assistant", "content": raw_output},
        {
            "role": "user",
            "content": (
                "Твой ответ не является валидным JSON по схеме. "
                "Верни ТОЛЬКО исправленный валидный JSON без пояснений."
            ),
        },
    ]
