"""Shared pieces of the Settings endpoints (super admin only)."""

from typing import Annotated

from fastapi import Depends, HTTPException
from pydantic import AfterValidator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import Event, record_event
from app.auth import SessionInfo, require_superadmin

MAX_NAME_LENGTH = 200

SuperAdmin = Annotated[SessionInfo, Depends(require_superadmin)]


def _clean_name(value: str) -> str:
    value = " ".join(value.split())
    if not value:
        raise ValueError("must not be blank")
    if len(value) > MAX_NAME_LENGTH:
        raise ValueError(f"must be at most {MAX_NAME_LENGTH} characters")
    if "\x00" in value:
        raise ValueError("must not contain null characters")
    return value


# Trimmed, single spaces, not blank.
Name = Annotated[str, AfterValidator(_clean_name)]


def flush_unique(db: Session, taken: str) -> None:
    """Flush, turning a duplicate name into 409."""
    try:
        db.flush()
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) != "23505":  # unique_violation
            raise
        raise HTTPException(409, taken) from None


def record_change(
    db: Session,
    role: str,
    action: str,
    entity_id: object,
    old: dict | None = None,
    new: dict | None = None,
) -> None:
    record_event(
        db,
        Event(
            actor_type="user",
            actor_role=role,
            action=action,
            entity_id=str(entity_id),
            old_value=old,
            new_value=new,
        ),
    )
