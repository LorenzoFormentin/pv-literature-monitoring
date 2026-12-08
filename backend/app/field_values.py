"""Effective case-field values shared by clinical and comparison projections."""

from typing import Any

from sqlalchemy import case
from sqlalchemy.sql import ColumnElement

from app.models import CaseField, CorrectionState


def correction_state(state: CorrectionState | None, operator: Any) -> CorrectionState:
    if state is not None:
        return state
    return "inherit" if operator is None else "set"


def effective_value(state: CorrectionState | None, operator: Any, ai: Any) -> Any:
    match correction_state(state, operator):
        case "inherit":
            return ai
        case "set":
            return operator
        case _:
            return None


def effective_value_sql() -> ColumnElement[Any]:
    field = CaseField
    return case(
        (field.correction_state == "inherit", field.ai_value),
        (field.correction_state == "set", field.operator_value),
        (field.correction_state.is_not(None), None),
        (field.operator_value.is_not(None), field.operator_value),
        else_=field.ai_value,
    )
