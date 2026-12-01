"""/api/v1/auth routes (AUTH-001..016)."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import AppSettings, Cipher, Mailer
from app.core.config import Settings
from app.core.errors import AppError, forbidden, not_found
from app.core.security import CSRF_COOKIE, SESSION_COOKIE
from app.modules.audit import service as audit
from app.modules.auth import service
from app.modules.auth.deps import (
    CurrentPrincipal,
    DbSession,
    Principal,
    client_ip,
    load_principal,
    needs_mfa_setup,
    viewing,
)
from app.modules.auth.models import User, UserSession
from app.modules.auth.security import new_token

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=10)


class ViewerOut(BaseModel):
    id: uuid.UUID
    display_name: str


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    roles: list[str]
    permissions: list[str]
    project_ids: list[uuid.UUID]
    mfa_enabled: bool
    # True when this account must set up two-step sign-in before anything else (D-106).
    mfa_setup_required: bool = False
    # Set while a Super Admin views the app as this user (D-100); everything is read-only then.
    viewer: ViewerOut | None = None
    # Minutes without using the app after which the session ends (D-122), so the page can warn.
    session_idle_minutes: int
    # The user's own phone seat and whether its password is saved (D-130); the password itself
    # comes only from GET /auth/phone-seat/password.
    telephony_agent_id: str | None = None
    telephony_has_password: bool = False


def me_from(p: Principal, settings: Settings) -> MeOut:
    return MeOut(
        id=p.user_id,
        email=p.email,
        display_name=p.display_name,
        roles=sorted(p.roles),
        permissions=sorted(p.permissions),
        project_ids=sorted(p.project_ids, key=str),
        mfa_enabled=p.mfa_enabled,
        mfa_setup_required=p.mfa_setup_required,
        viewer=ViewerOut(id=p.viewer_id, display_name=p.viewer_name or "") if p.viewer_id else None,
        session_idle_minutes=settings.session_idle_minutes,
        telephony_agent_id=p.telephony_agent_id,
        telephony_has_password=p.telephony_has_password,
    )


def _set_cookie(
    response: Response, settings: Settings, key: str, value: str, *, http_only: bool, max_age: int
) -> None:
    response.set_cookie(
        key,
        value,
        max_age=max_age,
        httponly=http_only,
        secure=settings.cookies_secure,
        samesite="strict",
        path="/",
    )


def _clear_cookies(response: Response, settings: Settings) -> None:
    for key in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(key, path="/", secure=settings.cookies_secure, samesite="strict")


@router.get("/csrf", status_code=204)
def csrf(request: Request, response: Response, settings: AppSettings) -> None:
    """Sets the CSRF cookie a browser needs before its first POST (e.g. sign-in)."""
    if not request.cookies.get(CSRF_COOKIE):
        _set_cookie(
            response, settings, CSRF_COOKIE, new_token(), http_only=False, max_age=12 * 3600
        )


@router.post("/login", response_model=MeOut)
def login(
    body: LoginBody,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    cipher: Cipher,
    mailer: Mailer,
) -> MeOut:
    result = service.login(
        db,
        settings,
        cipher,
        email=body.email,
        password=body.password,
        totp_code=body.totp_code,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        mailer=mailer,
    )
    max_age = settings.session_absolute_hours * 3600
    _set_cookie(response, settings, SESSION_COOKIE, result.token, http_only=True, max_age=max_age)
    _set_cookie(response, settings, CSRF_COOKIE, new_token(), http_only=False, max_age=max_age)
    principal = load_principal(db, result.user, result.session_id)
    # The page then goes straight to the set-up when this account's role needs it (D-106).
    return me_from(
        replace(principal, mfa_setup_required=needs_mfa_setup(settings, result.user)), settings
    )


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> None:
    # While viewing as someone (D-100), it is the Super Admin's own session that ends: the entry
    # names them, not the person whose view it was.
    who = principal.viewer_id or principal.user_id
    service.logout(db, principal.session_id, who, client_ip(request))
    _clear_cookies(response, settings)


@router.get("/me", response_model=MeOut)
def me(principal: CurrentPrincipal, settings: AppSettings) -> MeOut:
    return me_from(principal, settings)


class ViewAsBody(BaseModel):
    user_id: uuid.UUID


@router.post("/view-as", response_model=MeOut)
def start_view_as(
    body: ViewAsBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> MeOut:
    """Super Admin only (D-100): see the app exactly as another user does, read-only. Audited."""
    if not principal.is_super_admin:
        raise forbidden()
    target = db.get(User, body.user_id)
    if target is None or target.status != "ACTIVE":
        raise not_found("Active user")
    if target.id == principal.user_id:
        raise AppError(
            "Choose someone other than yourself", code="VALIDATION_ERROR", status_code=422
        )
    session = db.get(UserSession, principal.session_id)
    if session is None:
        raise AppError("Sign in again", code="UNAUTHENTICATED", status_code=401)
    session.view_as_user_id = target.id
    audit.record(
        db,
        action="auth.view_as_started",
        entity_type="user",
        entity_id=target.id,
        actor_id=principal.user_id,
        after={"viewed_user": target.email},
        ip=client_ip(request),
    )
    db.commit()
    real = db.get(User, principal.user_id)
    if real is None:
        raise AppError("Sign in again", code="UNAUTHENTICATED", status_code=401)
    return me_from(viewing(load_principal(db, target, session.id), real), settings)


@router.delete("/view-as", response_model=MeOut)
def stop_view_as(
    request: Request, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> MeOut:
    """Back to the Super Admin's own view (D-100)."""
    session = db.get(UserSession, principal.session_id)
    if session is None or principal.viewer_id is None:
        return me_from(principal, settings)
    session.view_as_user_id = None
    audit.record(
        db,
        action="auth.view_as_stopped",
        entity_type="user",
        entity_id=principal.user_id,
        actor_id=principal.viewer_id,
        ip=client_ip(request),
    )
    db.commit()
    real = db.get(User, principal.viewer_id)
    if real is None:
        raise AppError("Sign in again", code="UNAUTHENTICATED", status_code=401)
    return me_from(load_principal(db, real, session.id), settings)


class ForgotBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)


def _reset_in_background(app: object, email: str, ip: str | None) -> None:
    state = app.state  # type: ignore[attr-defined]
    with state.session_factory() as db:
        service.request_password_reset(db, state.settings, state.email_sender, email, ip)


@router.post("/password/forgot", status_code=202)
def forgot(body: ForgotBody, request: Request, background: BackgroundTasks) -> dict[str, str]:
    # The lookup, the token and the email all happen after the answer is sent, so the answer takes
    # the same time for every address and cannot tell an attacker which accounts exist.
    background.add_task(_reset_in_background, request.app, body.email, client_ip(request))
    return {"status": "If the address belongs to an active account, a reset link has been sent."}


class ResetBody(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=1, max_length=256)


@router.post("/password/reset", status_code=204)
def reset(body: ResetBody, request: Request, db: DbSession, settings: AppSettings) -> None:
    service.reset_password(db, settings, body.token, body.new_password, client_ip(request))


class ChangeBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


@router.post("/password/change", status_code=204)
def change(
    body: ChangeBody,
    request: Request,
    response: Response,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> None:
    # The session goes on under a new cookie; the old value stops working (D-163).
    token = service.change_password(
        db,
        settings,
        principal.user_id,
        principal.session_id,
        body.current_password,
        body.new_password,
        client_ip(request),
    )
    max_age = settings.session_absolute_hours * 3600
    _set_cookie(response, settings, SESSION_COOKIE, token, http_only=True, max_age=max_age)


class SessionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip: str | None
    user_agent: str | None
    current: bool


@router.get("/sessions", response_model=list[SessionOut])
def sessions(principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> list[SessionOut]:
    """The caller's sessions that still work (ended, expired and idle ones are left out)."""
    return [
        SessionOut(
            id=s.id,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            expires_at=s.expires_at,
            ip=s.ip,
            user_agent=s.user_agent,
            current=s.id == principal.session_id,
        )
        for s in service.list_sessions(db, principal.user_id, settings.session_idle_minutes)
    ]


@router.delete("/sessions/{session_id}", status_code=204)
def revoke_session(
    session_id: uuid.UUID, request: Request, principal: CurrentPrincipal, db: DbSession
) -> None:
    service.revoke_own_session(db, principal.user_id, session_id, client_ip(request))


class MfaEnrollOut(BaseModel):
    secret: str
    otpauth_uri: str


class MfaEnrollBody(BaseModel):
    password: str = Field(min_length=1, max_length=256)


@router.post("/mfa/enroll", response_model=MfaEnrollOut)
def mfa_enroll(
    body: MfaEnrollBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    cipher: Cipher,
) -> MfaEnrollOut:
    secret, uri = service.mfa_enroll(
        db, settings, cipher, principal.user_id, body.password, client_ip(request)
    )
    return MfaEnrollOut(secret=secret, otpauth_uri=uri)


class CodeBody(BaseModel):
    code: str = Field(min_length=6, max_length=10)


@router.post("/mfa/confirm", status_code=204)
def mfa_confirm(
    body: CodeBody, request: Request, principal: CurrentPrincipal, db: DbSession, cipher: Cipher
) -> None:
    """Turns two-step sign-in on; every other session of the account ends (D-106)."""
    service.mfa_confirm(
        db,
        cipher,
        principal.user_id,
        body.code,
        client_ip(request),
        session_id=principal.session_id,
    )


class MfaDisableBody(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=6, max_length=10)


@router.post("/mfa/disable", status_code=204)
def mfa_disable(
    body: MfaDisableBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    cipher: Cipher,
    settings: AppSettings,
) -> None:
    service.mfa_disable(
        db, settings, cipher, principal.user_id, body.password, body.code, client_ip(request)
    )
