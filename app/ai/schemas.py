"""Pydantic-схемы структурированного вывода ИИ (§5.4 spec.md).

Строгие модели: лишние ключи в JSON отвергаются (extra="forbid").
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

_ALLOWED_SLOT_KEYS = frozenset({"morning", "afternoon", "evening"})


class Concept(BaseModel):
    """Концепция путешествия в подборке."""

    model_config = ConfigDict(extra="forbid")

    title: str
    destination: str
    why_fit: str
    budget_estimate: str
    best_season: str


class SelectionResult(BaseModel):
    """Результат подбора: ровно 2–3 концепции."""

    model_config = ConfigDict(extra="forbid")

    concepts: list[Concept] = Field(min_length=2, max_length=3)


class SlotItem(BaseModel):
    """Пункт программы внутри слота дня."""

    model_config = ConfigDict(extra="forbid")

    title: str
    description: str
    cost: str


class DayPlan(BaseModel):
    """Один день маршрута: слоты morning/afternoon/evening."""

    model_config = ConfigDict(extra="forbid")

    day_number: int
    title: str
    slots: dict[str, SlotItem]
    day_budget_note: str

    @field_validator("slots")
    @classmethod
    def _exact_slot_keys(cls, value: dict[str, SlotItem]) -> dict[str, SlotItem]:
        """Ровно три слота: morning, afternoon, evening."""
        if set(value) != _ALLOWED_SLOT_KEYS:
            raise ValueError("ключи slots должны быть ровно: morning, afternoon, evening")
        return value


class ItineraryResult(BaseModel):
    """Маршрут целиком: минимум один день."""

    model_config = ConfigDict(extra="forbid")

    days: list[DayPlan] = Field(min_length=1)


class DayPlanResult(BaseModel):
    """Результат перегенерации одного дня маршрута."""

    model_config = ConfigDict(extra="forbid")

    day: DayPlan


class ItemAlternative(BaseModel):
    """Альтернатива одного пункта слота."""

    model_config = ConfigDict(extra="forbid")

    item: SlotItem
    rationale: str = ""
