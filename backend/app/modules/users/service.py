"""User administration (USER-001..009). Every role and status change is audited."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.contact import clean_account_email
from app.core.csvio import read_rows, write_table
from app.core.email import EmailSender, one_line
from app.core.errors import AppError, not_found
from app.core.permissions import Role
from app.db.paging import paginate
from app.modules.audit import service as audit
from app.modules.auth import service as auth_service
from app.modules.auth.models import PasswordResetToken, RoleRecord, User, UserRole
from app.modules.participants.models import ParticipantProjectLink
from app.modules.tasks.models import ASSIGNMENT_ROLES, TaskAssignment

logger = logging.getLogger("app.users")

MAX_IMPORT_ROWS = 1000
IMPORT_COLUMNS = ("email", "display_name", "roles")
EXPORT_COLUMNS = ("email", "display_name", "status", "roles", "last_login_at", "created_at")
SEND_INVITATIONS_TASK = "users.send_invitations"


def _roles_by_code(db: Session, codes: list[str]) -> list[RoleRecord]:
    wanted = sorted(set(codes))
    if not wanted:
        raise AppError("At least one role is required", code="ROLE_REQUIRED", status_code=422)
    found = list(db.scalars(select(RoleRecord).where(RoleRecord.code.in_(wanted))).all())
    missing = set(wanted) - {r.code for r in found}
    if missing:
        raise AppError(
            f"Unknown role: {', '.join(sorted(missing))}", code="UNKNOWN_ROLE", status_code=422
        )
    return found


def get_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    return user


def display_names(db: Session, user_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """{id: display name} of these accounts (None is skipped), in one query."""
    ids = {u for u in user_ids if u is not None}
    if not ids:
        return {}
    return {
        uid: name
        for uid, name in db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))
    }


def list_users(
    db: Session,
    *,
    search: str | None,
    role: str | None,
    status: str | None,
    page: int,
    page_size: int,
) -> tuple[list[User], int]:
    query = select(User)
    if search and search.strip():
        term = search.strip()
        query = query.where(
            or_(
                User.email.icontains(term, autoescape=True),
                User.display_name.icontains(term, autoescape=True),
            )
        )
    if role:
        query = query.where(
            User.id.in_(
                select(UserRole.user_id)
                .join(RoleRecord, RoleRecord.id == UserRole.role_id)
                .where(RoleRecord.code == role)
            )
        )
    if status:
        query = query.where(User.status == status)
    return paginate(db, query.order_by(User.email), page, page_size)


def ensure_staff_capacity(db: Session, adding: int = 1) -> None:
    """Active accounts may not pass the capacity setting `capacity.staff_accounts` (O10); an
    administrator raises it in Settings, no deployment needed (CAP-002)."""
    from app.modules.settings.models import SystemSetting

    limit = db.scalar(
        select(SystemSetting.value_int).where(SystemSetting.key == "capacity.staff_accounts")
    )
    if limit is None:
        return
    active = db.scalar(select(func.count()).select_from(User).where(User.status == "ACTIVE")) or 0
    if active + adding > limit:
        raise AppError(
            f"The platform is set for {limit} active accounts and {active} are in use. "
            "Raise the limit under Settings (capacity targets) or disable an account first.",
            code="CAPACITY_REACHED",
            status_code=409,
            details=[{"limit": limit, "active": active, "adding": adding}],
        )


def create_user(
    db: Session,
    settings: Settings,
    sender: EmailSender,
    *,
    actor_id: uuid.UUID,
    email: str,
    display_name: str,
    roles: list[str],
    ip: str | None,
    invite: bool = True,
) -> tuple[User, bool]:
    """The new account, and whether its invitation email went out (`invite=False`: none is
    sent here; the caller sends it)."""
    email = clean_account_email(email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise AppError("A user with this email already exists", code="EMAIL_TAKEN", status_code=409)
    ensure_staff_capacity(db)
    role_records = _roles_by_code(db, roles)
    user = User(id=uuid.uuid4(), email=email, display_name=one_line(display_name), status="ACTIVE")
    user.roles = role_records
    db.add(user)
    audit.record(
        db,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        actor_id=actor_id,
        ip=ip,
        after={
            "email": email,
            "display_name": user.display_name,
            "roles": sorted(r.code for r in role_records),
        },
    )
    db.commit()
    if not invite:
        return user, False
    return user, auth_service.issue_password_link(db, settings, sender, user, purpose="INVITE")


def update_user(
    db: Session,
    *,
    actor_id: uuid.UUID,
    user_id: uuid.UUID,
    display_name: str | None,
    email: str | None,
    ip: str | None,
) -> User:
    user = get_user(db, user_id)
    before = {"email": user.email, "display_name": user.display_name}
    if email is not None:
        new_email = clean_account_email(email)
        if new_email != user.email and db.scalar(select(User.id).where(User.email == new_email)):
            raise AppError(
                "A user with this email already exists", code="EMAIL_TAKEN", status_code=409
            )
        if new_email != user.email:
            # Links already mailed to the old address must not work any more (review 2026-11-10).
            db.execute(
                update(PasswordResetToken)
                .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
                .values(used_at=datetime.now(UTC))
            )
        user.email = new_email
    if display_name is not None:
        user.display_name = one_line(display_name)
    after = {"email": user.email, "display_name": user.display_name}
    if after != before:
        audit.record(
            db,
            action="user.updated",
            entity_type="user",
            entity_id=user.id,
            actor_id=actor_id,
            ip=ip,
            before=before,
            after=after,
        )
    db.commit()
    return user


def set_status(
    db: Session, *, actor_id: uuid.UUID, user_id: uuid.UUID, active: bool, ip: str | None
) -> User:
    user = get_user(db, user_id)
    if user.id == actor_id and not active:
        raise AppError(
            "You cannot disable your own account", code="CANNOT_MODIFY_SELF", status_code=409
        )
    new_status = "ACTIVE" if active else "DISABLED"
    if active and user.status != "ACTIVE":
        ensure_staff_capacity(db)
    if user.status != new_status:
        before = user.status
        user.status = new_status
        revoked = 0 if active else auth_service.revoke_sessions(db, user.id)
        audit.record(
            db,
            action="user.enabled" if active else "user.disabled",
            entity_type="user",
            entity_id=user.id,
            actor_id=actor_id,
            ip=ip,
            before={"status": before},
            after={"status": new_status, "sessions_revoked": revoked},
        )
    db.commit()
    return user


def set_roles(
    db: Session, *, actor_id: uuid.UUID, user_id: uuid.UUID, roles: list[str], ip: str | None
) -> User:
    user = get_user(db, user_id)
    role_records = _roles_by_code(db, roles)
    new_codes = sorted(r.code for r in role_records)
    old_codes = sorted(r.code for r in user.roles)
    if (
        user.id == actor_id
        and Role.SUPER_ADMIN.value in old_codes
        and Role.SUPER_ADMIN.value not in new_codes
    ):
        raise AppError(
            "You cannot remove your own Super Admin role",
            code="CANNOT_MODIFY_SELF",
            status_code=409,
        )
    if new_codes != old_codes:
        user.roles = role_records
        # Task assignments belong to a role: a moderator moved to another role stops seeing the
        # tasks (and participant details) they were assigned (security review 2026-11-10).
        dropped = [c for c in ASSIGNMENT_ROLES if c in old_codes and c not in new_codes]
        ended = 0
        if dropped:
            ended = len(
                db.execute(
                    update(TaskAssignment)
                    .where(
                        TaskAssignment.user_id == user.id,
                        TaskAssignment.role_code.in_(dropped),
                        TaskAssignment.active.is_(True),
                    )
                    .values(active=False, ended_at=datetime.now(UTC), reason="Role removed")
                    .returning(TaskAssignment.id)
                ).all()
            )
        # So do the people a moderator added or was given (D-174, D-184): they go back to the
        # projects' admins, and the person no longer sees them, their bank details included
        # (security audit 2026-12-08, D-187).
        returned = 0
        if Role.MODERATOR.value in old_codes and Role.MODERATOR.value not in new_codes:
            returned = len(
                db.execute(
                    update(ParticipantProjectLink)
                    .where(ParticipantProjectLink.added_by_moderator_id == user.id)
                    .values(added_by_moderator_id=None)
                    .returning(ParticipantProjectLink.id)
                ).all()
            )
        after: dict[str, Any] = {"roles": new_codes, "assignments_ended": ended}
        if returned:
            after["participants_returned"] = returned
        audit.record(
            db,
            action="user.roles_changed",
            entity_type="user",
            entity_id=user.id,
            actor_id=actor_id,
            ip=ip,
            before={"roles": old_codes},
            after=after,
        )
    db.commit()
    return user


def send_password_link(
    db: Session,
    settings: Settings,
    sender: EmailSender,
    *,
    actor_id: uuid.UUID,
    user_id: uuid.UUID,
    ip: str | None,
) -> bool:
    user = get_user(db, user_id)
    if user.status != "ACTIVE":
        raise AppError("The account is disabled", code="USER_DISABLED", status_code=409)
    purpose = "INVITE" if user.password_hash is None else "RESET"
    audit.record(
        db,
        action="user.password_link_sent",
        entity_type="user",
        entity_id=user.id,
        actor_id=actor_id,
        ip=ip,
        after={"purpose": purpose},
    )
    return auth_service.issue_password_link(db, settings, sender, user, purpose=purpose)


def revoke_user_sessions(
    db: Session, *, actor_id: uuid.UUID, user_id: uuid.UUID, ip: str | None
) -> int:
    user = get_user(db, user_id)
    count = auth_service.revoke_sessions(db, user.id)
    audit.record(
        db,
        action="user.sessions_revoked",
        entity_type="user",
        entity_id=user.id,
        actor_id=actor_id,
        ip=ip,
        after={"sessions_revoked": count},
    )
    db.commit()
    return count


def reset_mfa(
    db: Session, *, actor_id: uuid.UUID | None, user_id: uuid.UUID, ip: str | None
) -> int:
    """Turns off a person's two-step sign-in when they have lost their authenticator, and signs
    them out everywhere (D-106). They sign in with their password and, where their role needs
    it, set two-step sign-in up again before anything else. Not for one's own account: that goes
    through the account page, with the current code."""
    user = get_user(db, user_id)
    if actor_id is not None and user.id == actor_id:
        raise AppError(
            "Turn two-step sign-in off on your own account page, with your current code",
            code="USE_ACCOUNT_PAGE",
            status_code=409,
        )
    if not user.mfa_enabled and not user.mfa_secret_enc:
        raise AppError("Two-step sign-in is not on", code="MFA_NOT_ENABLED", status_code=409)
    user.mfa_enabled = False
    user.mfa_secret_enc = None
    user.mfa_last_step = None
    count = auth_service.revoke_sessions(db, user.id)
    audit.record(
        db,
        action="user.mfa_reset",
        entity_type="user",
        entity_id=user.id,
        actor_id=actor_id,
        ip=ip,
        after={"sessions_revoked": count},
    )
    db.commit()
    return count


# -------------------------------------------------------------- CSV import / export (USER-005/006)


@dataclass
class ImportRow:
    line: int
    email: str
    display_name: str
    roles: list[str]
    errors: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.errors


def parse_import(db: Session, text: str) -> list[ImportRow]:
    lines = read_rows(text, IMPORT_COLUMNS, max_rows=MAX_IMPORT_ROWS, noun="users")
    known_roles = set(db.scalars(select(RoleRecord.code)).all())
    existing = set(db.scalars(select(User.email)).all())
    rows: list[ImportRow] = []
    seen: set[str] = set()
    for line in lines:
        values = line.values
        roles = [r.strip().upper() for r in values.get("roles", "").split(";") if r.strip()]
        row = ImportRow(
            line=line.line,
            email=values.get("email", ""),
            display_name=one_line(values.get("display_name", "")),
            roles=roles,
        )
        try:
            row.email = clean_account_email(row.email)
        except AppError:
            row.errors.append("email is not valid")
        if not row.display_name:
            row.errors.append("display_name is required")
        elif len(row.display_name) > 200:
            row.errors.append("display_name is longer than 200 characters")
        if not roles:
            row.errors.append("at least one role is required")
        unknown = [r for r in roles if r not in known_roles]
        if unknown:
            row.errors.append(f"unknown role: {', '.join(unknown)}")
        if row.email in existing:
            row.errors.append("a user with this email already exists")
        if row.email in seen:
            row.errors.append("email appears more than once in the file")
        seen.add(row.email)
        rows.append(row)
    return rows


def confirm_import(
    db: Session,
    settings: Settings,
    sender: EmailSender,
    *,
    actor_id: uuid.UUID,
    text: str,
    ip: str | None,
) -> tuple[list[User], list[ImportRow]]:
    """Creates every valid row (all or nothing on capacity); returns the new accounts, whose
    invitations the caller sends (send_invitations_job), and the rows skipped."""
    rows = parse_import(db, text)
    ensure_staff_capacity(db, adding=sum(1 for r in rows if r.valid))  # all or nothing
    created = [
        create_user(
            db,
            settings,
            sender,
            actor_id=actor_id,
            email=row.email,
            display_name=row.display_name,
            roles=row.roles,
            ip=ip,
            invite=False,
        )[0]
        for row in rows
        if row.valid
    ]
    return created, [r for r in rows if not r.valid]


def send_invitations_job(state: Any, user_ids: list[str]) -> None:
    """Background: the invitation email for each new account of an import. A failed email is
    logged (the account's Send link button sends it again) and the others still go out."""
    with state.session_factory() as db:
        for uid in user_ids:
            user = db.get(User, uuid.UUID(uid))
            if user is None or user.status != "ACTIVE" or user.password_hash is not None:
                continue  # gone, disabled or already signed up since the import
            try:
                sent = auth_service.issue_password_link(
                    db, state.settings, state.email_sender, user, purpose="INVITE"
                )
            except Exception:
                db.rollback()
                logger.exception("invitation_failed", extra={"user_id": uid})
                continue
            if not sent:
                logger.warning("invitation_email_failed", extra={"user_id": uid})


def export_csv(db: Session) -> str:
    users = db.scalars(select(User).order_by(User.email))
    return write_table(
        EXPORT_COLUMNS,
        (
            [
                user.email,
                user.display_name,
                user.status,
                ";".join(sorted(r.code for r in user.roles)),
                user.last_login_at.isoformat() if user.last_login_at else "",
                user.created_at.isoformat(),
            ]
            for user in users
        ),
    )
