"""Demo authentication (plan 9.1): one shared passphrase plus a role, JWT in an httpOnly cookie."""

from datetime import UTC, datetime, timedelta
from hmac import compare_digest
from typing import Annotated, Literal
from uuid import uuid4

import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.audit import Event, record_event
from app.config import Settings
from app.db import get_session

COOKIE = "lm_session"
SESSION_LIFETIME = timedelta(hours=8)
MIN_SECRET_LENGTH = 32

Role = Literal["user", "superadmin"]


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"} or (
        origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}"
    ):
        raise HTTPException(403, "This operation requires a same-origin request")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(415, "This operation requires JSON")


class LoginRequest(BaseModel):
    passphrase: str = Field(max_length=200)
    role: Role


class SessionInfo(BaseModel):
    role: Role


class _Claims(SessionInfo):
    jti: str


def _secrets() -> tuple[str, str]:
    """(passphrase, JWT secret); authentication stays closed while either is not set up."""
    settings = Settings()
    passphrase = settings.demo_passphrase.get_secret_value()
    secret = settings.jwt_secret.get_secret_value()
    if not passphrase or len(secret) < MIN_SECRET_LENGTH:
        raise HTTPException(503, "Authentication is not configured")
    return passphrase, secret


def _decode(token: str | None) -> _Claims:
    _, secret = _secrets()
    try:
        payload = jwt.decode(
            token or "", secret, algorithms=["HS256"], options={"require": ["exp", "jti"]}
        )
        return _Claims.model_validate(payload)
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(401, "Not signed in") from None


def require_user(lm_session: Annotated[str | None, Cookie()] = None) -> SessionInfo:
    """Any signed-in operator, whatever the role."""
    return _decode(lm_session)


def require_superadmin(session: Annotated[SessionInfo, Depends(require_user)]) -> SessionInfo:
    if session.role != "superadmin":
        raise HTTPException(403, "Super admin only")
    return session


def _audit(action: str, role: Role, session_id: str) -> None:
    with get_session() as db:
        record_event(
            db, Event(actor_type="user", actor_role=role, action=action, entity_id=session_id)
        )
        db.commit()


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginRequest, response: Response) -> SessionInfo:
    # shortcut: no attempt limit, ports are bound to 127.0.0.1; add one before exposing the API.
    passphrase, secret = _secrets()
    if not compare_digest(body.passphrase.encode(), passphrase.encode()):
        raise HTTPException(401, "Wrong passphrase")
    session_id = str(uuid4())
    token = jwt.encode(
        {"role": body.role, "jti": session_id, "exp": datetime.now(UTC) + SESSION_LIFETIME},
        secret,
        algorithm="HS256",
    )
    _audit("session.signed_in", body.role, session_id)  # no session without its audit event
    # Not "secure": the DEV stack is plain HTTP.
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,
        samesite="lax",
    )
    return SessionInfo(role=body.role)


@router.get("/me")
def me(session: Annotated[SessionInfo, Depends(require_user)]) -> SessionInfo:
    return SessionInfo(role=session.role)


@router.post("/logout", status_code=204)
def logout(response: Response, lm_session: Annotated[str | None, Cookie()] = None) -> None:
    # shortcut: stateless token, a copied one stays valid until it expires; add a server-side
    # session list if that matters.
    response.delete_cookie(COOKIE, httponly=True, samesite="lax")
    try:
        claims = _decode(lm_session)
    except HTTPException:
        return  # nobody identified: just drop the cookie
    _audit("session.signed_out", claims.role, claims.jti)
