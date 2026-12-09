"""Тесты pydantic-схем ИИ-ответов (§5.4 spec.md): валидные/невалидные JSON."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.ai.schemas import DayPlan, DayPlanResult, ItemAlternative, ItineraryResult, SelectionResult


def _concept(title: str = "Побережье Испании") -> dict:
    return {
        "title": title,
        "destination": "Испания, Андалусия",
        "why_fit": "Подходит по бюджету и интересам к морю и кухне.",
        "budget_estimate": "~70–90 тыс ₽ на человека (ориентировочно)",
        "best_season": "май–июнь",
    }


def _slot(title: str = "Старый город") -> dict:
    return {"title": title, "description": "Прогулка по центру.", "cost": "~0 ₽"}


def _day(day_number: int = 1) -> dict:
    return {
        "day_number": day_number,
        "title": "Знакомство с городом",
        "slots": {"morning": _slot(), "afternoon": _slot("Пляж"), "evening": _slot("Набережная")},
        "day_budget_note": "ориентировочно 3000 ₽",
    }


# --- SelectionResult --------------------------------------------------------


def test_selection_valid_two_concepts() -> None:
    result = SelectionResult.model_validate({"concepts": [_concept(), _concept("Острова Греции")]})
    assert len(result.concepts) == 2
    assert result.concepts[0].destination == "Испания, Андалусия"


def test_selection_valid_three_concepts() -> None:
    result = SelectionResult.model_validate({"concepts": [_concept(), _concept("B"), _concept("C")]})
    assert len(result.concepts) == 3


def test_selection_rejects_one_concept() -> None:
    with pytest.raises(ValidationError):
        SelectionResult.model_validate({"concepts": [_concept()]})


def test_selection_rejects_four_concepts() -> None:
    with pytest.raises(ValidationError):
        SelectionResult.model_validate({"concepts": [_concept(), _concept("B"), _concept("C"), _concept("D")]})


def test_selection_rejects_extra_top_level_key() -> None:
    with pytest.raises(ValidationError):
        SelectionResult.model_validate({"concepts": [_concept(), _concept("B")], "summary": "лишнее"})


def test_selection_rejects_extra_concept_key() -> None:
    bad = _concept() | {"rating": 5}
    with pytest.raises(ValidationError):
        SelectionResult.model_validate({"concepts": [bad, _concept("B")]})


def test_selection_rejects_missing_field() -> None:
    bad = {k: v for k, v in _concept().items() if k != "best_season"}
    with pytest.raises(ValidationError):
        SelectionResult.model_validate({"concepts": [bad, _concept("B")]})


# --- ItineraryResult / DayPlan ----------------------------------------------


def test_itinerary_valid_one_day() -> None:
    result = ItineraryResult.model_validate({"days": [_day()]})
    assert result.days[0].day_number == 1
    assert result.days[0].slots["morning"].cost == "~0 ₽"


def test_itinerary_rejects_empty_days() -> None:
    with pytest.raises(ValidationError):
        ItineraryResult.model_validate({"days": []})


def test_day_rejects_missing_slot_key() -> None:
    bad = _day()
    del bad["slots"]["evening"]
    with pytest.raises(ValidationError):
        DayPlan.model_validate(bad)


def test_day_rejects_extra_slot_key() -> None:
    bad = _day() | {"slots": {**_day()["slots"], "night": _slot("Бар")}}
    with pytest.raises(ValidationError):
        DayPlan.model_validate(bad)


def test_day_rejects_extra_top_level_key() -> None:
    with pytest.raises(ValidationError):
        DayPlan.model_validate(_day() | {"weather": "солнечно"})


# --- DayPlanResult / ItemAlternative ----------------------------------------


def test_day_plan_result_wraps_day() -> None:
    result = DayPlanResult.model_validate({"day": _day(3)})
    assert result.day.day_number == 3


def test_item_alternative_default_rationale() -> None:
    result = ItemAlternative.model_validate({"item": _slot()})
    assert result.rationale == ""


def test_item_alternative_rejects_extra_key() -> None:
    with pytest.raises(ValidationError):
        ItemAlternative.model_validate({"item": _slot(), "rationale": "ок", "score": 1})
