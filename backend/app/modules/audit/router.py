"""/api/v1/audit-logs: read-only view of the append-only audit log (SEC-001)."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import Select, or_, select

from app.api.deps import AppSettings
from app.core.errors import AppError
from app.core.permissions import Perm
from app.db.paging import Page, PageNumber, paginate
from app.modules.audit import service as audit
from app.modules.audit.models import AuditLog
from app.modules.auth.deps import (
    DbSession,
    Principal,
    client_ip,
    in_projects,
    require,
    seen_project,
)
from app.modules.auth.models import User
from app.modules.exports import service as exports
from app.modules.projects.models import Project

router = APIRouter(prefix="/audit-logs", tags=["audit"])
Auditor = Annotated[Principal, Depends(require(Perm.AUDIT_VIEW))]


class AuditOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    actor_email: str | None
    action: str
    entity_type: str
    entity_id: str | None
    project_id: uuid.UUID | None
    before: Any
    after: Any
    ip: str | None
    request_id: str | None


class AuditPage(Page[AuditOut]):
    pass


def _load(value: str | None) -> Any:
    return json.loads(value) if value else None


@dataclass(frozen=True)
class AuditFilter:
    action: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    project_id: uuid.UUID | None = None
    # Who did it: a person's Activity on their page under Users (D-214).
    actor_id: uuid.UUID | None = None
    since: datetime | None = None
    until: datetime | None = None


def _entries(principal: Principal, f: AuditFilter) -> Select[AuditLog, str]:
    """The entries this person may read, under the filters, newest first. Project Admins see
    entries about their own projects only."""
    query = (
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(in_projects(principal, AuditLog.project_id))
    )
    if f.action:
        query = query.where(
            or_(
                AuditLog.action == f.action,
                AuditLog.action.startswith(f"{f.action}.", autoescape=True),
            )
        )
    if f.entity_type:
        query = query.where(AuditLog.entity_type == f.entity_type)
    if f.entity_id:
        query = query.where(AuditLog.entity_id == f.entity_id)
    if f.project_id:
        query = query.where(AuditLog.project_id == f.project_id)
    if f.actor_id:
        query = query.where(AuditLog.actor_id == f.actor_id)
    if f.since:
        query = query.where(AuditLog.created_at >= f.since)
    if f.until:
        query = query.where(AuditLog.created_at < f.until)
    return query.order_by(AuditLog.created_at.desc(), AuditLog.id)


def _filter(
    action: Annotated[str | None, Query(max_length=100)] = None,
    entity_type: Annotated[str | None, Query(max_length=50)] = None,
    entity_id: Annotated[str | None, Query(max_length=100)] = None,
    project_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> AuditFilter:
    return AuditFilter(action, entity_type, entity_id, project_id, actor_id, since, until)


Filters = Annotated[AuditFilter, Depends(_filter)]


@router.get("", response_model=AuditPage)
def list_audit(
    principal: Auditor,
    db: DbSession,
    f: Filters,
    page: PageNumber = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditPage:
    rows, total = paginate(db, _entries(principal, f), page, page_size, scalars=False)
    items = [
        AuditOut(
            id=log.id,
            created_at=log.created_at,
            actor_email=email,
            action=log.action,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            project_id=log.project_id,
            before=_load(log.before_summary),
            after=_load(log.after_summary),
            ip=log.ip,
            request_id=log.request_id,
        )
        for log, email in rows
    ]
    return AuditPage(items=items, total=total, page=page, page_size=page_size)


# The most entries one export holds: past it, narrow the filters (a person, a project, dates).
MAX_EXPORT_ROWS = 50_000
EXPORT_COLUMNS = (
    "when",
    "who",
    "action",
    "about",
    "about_id",
    "project_code",
    "before",
    "after",
)


@router.get("/export")
def export_audit(
    request: Request,
    principal: Auditor,
    db: DbSession,
    settings: AppSettings,
    f: Filters,
    table_format: Annotated[Literal["csv", "xlsx"], Query(alias="format")] = "csv",
) -> Response:
    """The entries under the filters as a file, newest first (D-216; the user page's Activity
    passes `actor_id`): CSV, or Excel with `format=xlsx`; times in the report time zone. At most
    MAX_EXPORT_ROWS: more is 422 TOO_MANY_ROWS. Audited as `audit.exported`."""
    found = db.execute(_entries(principal, f).limit(MAX_EXPORT_ROWS + 1)).all()
    if len(found) > MAX_EXPORT_ROWS:
        raise AppError(
            f"More than {MAX_EXPORT_ROWS} entries: narrow the filters, for example to one person",
            code="TOO_MANY_ROWS",
            status_code=422,
        )
    codes = dict(
        db.execute(
            select(Project.id, Project.code).where(
                Project.id.in_({log.project_id for log, _ in found if log.project_id})
            )
        ).all()
    )
    tz = ZoneInfo(settings.report_timezone)
    rows: list[list[object]] = [
        [
            log.created_at.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S"),
            email or "Platform",
            log.action,
            log.entity_type,
            log.entity_id or "",
            codes.get(log.project_id, "") if log.project_id else "",
            log.before_summary or "",
            log.after_summary or "",
        ]
        for log, email in found
    ]
    audit.record(
        db,
        action="audit.exported",
        entity_type="audit_logs",
        entity_id=f.actor_id,
        # Under the project only where the caller may see it (D-216).
        project_id=seen_project(principal, f.project_id),
        actor_id=principal.user_id,
        ip=client_ip(request),
        after={"format": table_format, "rows": len(rows), "actor_id": f.actor_id},
    )
    db.commit()
    body, media = exports.table_file(EXPORT_COLUMNS, rows, table_format, sheet="Activity")
    name = exports.dated_name("activity", table_format, tz_name=settings.report_timezone)
    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
