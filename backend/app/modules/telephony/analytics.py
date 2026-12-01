"""Phone-call analytics, the list of every call and its CSV (D-101, D-102, D-103).

Who sees what (D-104):
- Figures and the CSV: people who assign tasks only. Super Admin: every project; Project Admin:
  the projects they manage.
- The list of calls: the same people for their projects; everyone else who can see tasks
  (moderators): their own calls, in projects they belong to, and nothing else.

Figures come from the platform's own call records, so they are exact for calls made here. The
provider's own traffic figure (calls per hour of the day) comes from TxContact's recording service
and is shown only when TxContact answers.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, case, distinct, exists, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.csvio import write_table
from app.core.days import start_of
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm, Role
from app.db.paging import paginate
from app.modules.audio_qc.models import AudioQcResult
from app.modules.auth.deps import Principal, in_projects
from app.modules.projects.models import Project
from app.modules.recordings.models import TELEPHONY_DELIVERY_KIND, AudioAsset, Recording
from app.modules.tasks.models import Task, TaskAssignment
from app.modules.telephony.models import CHECKLIST_ITEMS, Call
from app.modules.telephony.service import checklist_of, mask
from app.modules.users.service import display_names

MAX_DAYS = 90
MAX_CSV_ROWS = 20_000
CSV_BATCH = 1000
# A call is counted as needing a person in these states.
NEEDS_PERSON = ("NEEDS_MATCH", "FETCH_FAILED")
CLOSED_BY_MODERATOR = ("WAITING_FOR_RECORDING", "NEEDS_MATCH", "FETCH_FAILED", "RECORDED")
REACHED_QC = ("AUDIO_QC", "CONSENT_FIX", "ADMIN_REVIEW", "APPROVED", "REJECTED")


def _check(principal: Principal) -> None:
    if not principal.can(Perm.TASKS_VIEW):
        raise forbidden()


def _check_manager(principal: Principal) -> None:
    """Figures and the spreadsheet are for people who assign tasks (D-104)."""
    if not principal.can(Perm.TASKS_ASSIGN):
        raise forbidden()


def _managed(principal: Principal) -> list[uuid.UUID]:
    return [p for p in principal.project_ids if principal.can_in_project(Perm.TASKS_ASSIGN, p)]


def _visible_project(principal: Principal, project_id: uuid.UUID | None) -> None:
    if project_id is None or principal.is_super_admin:
        return
    if project_id not in principal.project_ids:
        raise not_found("Project")


def _call_scope(principal: Principal, project_id: uuid.UUID | None) -> list[ColumnElement[bool]]:
    """Conditions limiting a query on Call to what this person may see."""
    _visible_project(principal, project_id)
    conditions: list[ColumnElement[bool]] = []
    if project_id is not None:
        conditions.append(Call.project_id == project_id)
    if principal.is_super_admin:
        return conditions
    own = and_(Call.moderator_id == principal.user_id, in_projects(principal, Call.project_id))
    managed = _managed(principal)
    conditions.append(or_(Call.project_id.in_(managed), own) if managed else own)
    return conditions


def _stale_before(settings: Settings, now: datetime) -> datetime:
    """A call still "on the call" from before this moment was left open: no call lasts longer
    than the longest recording allowed."""
    return now - timedelta(seconds=settings.max_recording_seconds)


@dataclass
class Day:
    day: str
    calls: int = 0
    recorded: int = 0
    failed: int = 0  # could not be placed, or cancelled
    open: int = 0  # still on the call, being fetched, or waiting for a person
    recorded_minutes: float = 0.0


@dataclass
class Analytics:
    days: int
    truncated: bool
    calls: int
    in_call: int
    stale_calls: int
    recorded: int
    dial_failed: int
    cancelled: int
    waiting_for_recording: int
    needs_person: int
    success_pct: float | None
    avg_call_minutes: float | None
    avg_fetch_minutes: float | None
    recorded_minutes: float
    today_recorded_minutes: float
    target_minutes_per_day: float | None
    funnel: dict[str, int]
    tasks_called: int
    tasks_called_again: int
    calls_per_task: float | None
    tasks_by_status: dict[str, int]
    tasks_not_called: int
    automatic_checks: dict[str, int]
    qc_decisions: dict[str, int]
    checklist: dict[str, int]
    by_day: list[Day]
    by_hour: list[int]  # calls started in each hour of the day, report time zone
    by_moderator: list[dict[str, Any]]
    by_project: list[dict[str, Any]]
    cancel_reasons: dict[str, int]
    problems: dict[str, int]  # failure codes of calls that did not end recorded


def _round(value: object) -> float | None:
    """An average from the database to one decimal; None when there was nothing to average."""
    return None if value is None else round(float(str(value)), 1)


def analytics(
    db: Session,
    principal: Principal,
    settings: Settings,
    *,
    project_id: uuid.UUID | None,
    days: int,
    now: datetime | None = None,
) -> Analytics:
    """The figures of the period, counted by the database (D-165): before, up to 50,000 calls
    were read into the server to be counted there, hundreds of megabytes at that size."""
    _check_manager(principal)
    days = max(1, min(MAX_DAYS, days))
    tz = ZoneInfo(settings.report_timezone)
    now = now or datetime.now(UTC)
    first_day, today = day_range(days, settings.report_timezone, now)
    scope = [*_call_scope(principal, project_id), Call.dialled_at >= start_of(first_day, tz)]
    stale_before = _stale_before(settings, now)

    # One row per call with the facts the figures need, worked out by the database.
    local = func.timezone(settings.report_timezone, Call.dialled_at)
    recorded = Call.state == "RECORDED"
    closed = and_(Call.state.in_(CLOSED_BY_MODERATOR), Call.closed_at.is_not(None))
    length = (
        select(func.max(AudioAsset.duration_ms))
        .where(
            AudioAsset.recording_id == Call.recording_id,
            AudioAsset.kind == TELEPHONY_DELIVERY_KIND,
        )
        .scalar_subquery()
    )
    facts = (
        select(
            Call.id.label("id"),
            Call.state.label("state"),
            Call.task_id.label("task_id"),
            Call.moderator_id.label("moderator_id"),
            Call.project_id.label("project_id"),
            Call.cancel_reason.label("cancel_reason"),
            Call.failure_code.label("failure_code"),
            Call.recording_id.label("recording_id"),
            Call.checklist.label("checklist"),
            closed.label("closed"),
            func.date(local).label("day"),
            func.extract("hour", local).label("hour"),
            case((recorded, func.coalesce(length, 0)), else_=0).label("ms"),
            case(
                (closed, func.extract("epoch", Call.closed_at - Call.dialled_at) / 60), else_=None
            ).label("call_minutes"),
            case(
                (
                    and_(Recording.created_at.is_not(None), Call.closed_at.is_not(None)),
                    func.greatest(0, func.extract("epoch", Recording.created_at - Call.closed_at))
                    / 60,
                ),
                else_=None,
            ).label("fetch_minutes"),
            and_(Call.state == "DIALLING", Call.dialled_at < stale_before).label("stale"),
        )
        .outerjoin(Recording, Recording.id == Call.recording_id)
        .where(*scope)
        .cte("facts")
    )
    f = facts.c
    is_recorded = f.state == "RECORDED"
    is_failed = f.state.in_(("DIAL_FAILED", "CANCELLED"))

    states: dict[str, int] = {}
    stale = 0
    for state, count, stale_count in db.execute(
        select(f.state, func.count(), func.count().filter(f.stale)).group_by(f.state)
    ).all():
        states[state] = int(count)
        stale += int(stale_count)

    total, recorded_ms, today_ms, avg_call, avg_fetch, tasks_called = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(f.ms), 0),
            func.coalesce(func.sum(f.ms).filter(f.day == today), 0),
            func.avg(f.call_minutes),
            func.avg(f.fetch_minutes),
            func.count(distinct(f.task_id)),
        )
    ).one()
    total, tasks_called = int(total), int(tasks_called)
    tasks_called_again = int(
        db.scalar(
            select(func.count()).select_from(
                select(f.task_id).group_by(f.task_id).having(func.count() > 1).subquery()
            )
        )
        or 0
    )

    by_day = {
        (first_day + timedelta(days=i)).isoformat(): Day(
            (first_day + timedelta(days=i)).isoformat()
        )
        for i in range(days)
    }
    for day, count, n_recorded, n_failed, ms in db.execute(
        select(
            f.day,
            func.count(),
            func.count().filter(is_recorded),
            func.count().filter(is_failed),
            func.coalesce(func.sum(f.ms), 0),
        ).group_by(f.day)
    ).all():
        d = by_day.get(day.isoformat())
        if d is None:
            continue
        d.calls, d.recorded, d.failed = int(count), int(n_recorded), int(n_failed)
        d.open = d.calls - d.recorded - d.failed
        d.recorded_minutes = round(int(ms) / 60000, 2)

    by_hour = [0] * 24
    for hour, count in db.execute(select(f.hour, func.count()).group_by(f.hour)).all():
        by_hour[int(hour)] = int(count)

    def groups(column: Any, *extra: Any) -> list[Any]:
        return list(
            db.execute(
                select(
                    column,
                    func.count(),
                    func.count().filter(is_recorded),
                    func.count().filter(is_failed),
                    func.coalesce(func.sum(f.ms), 0),
                    *extra,
                ).group_by(column)
            ).all()
        )

    people = groups(f.moderator_id, func.avg(f.call_minutes))
    projects = groups(f.project_id)
    names = display_names(db, [row[0] for row in people])
    codes = (
        {
            pid: (code, name)
            for pid, code, name in db.execute(
                select(Project.id, Project.code, Project.name).where(
                    Project.id.in_([row[0] for row in projects])
                )
            ).all()
        }
        if projects
        else {}
    )

    def counted(column: Any, *where: Any) -> dict[str, int]:
        rows = db.execute(select(column, func.count()).where(*where).group_by(column)).all()
        return {key: int(n) for key, n in sorted(rows, key=lambda r: (-int(r[1]), str(r[0])))}

    reasons = counted(f.cancel_reason, f.cancel_reason.is_not(None))
    problems = counted(f.failure_code, f.failure_code.is_not(None), f.state != "RECORDED")
    ticks = db.execute(
        select(
            *(
                func.count().filter(f.checklist.contains(f'"{item}"', autoescape=True))
                for item in CHECKLIST_ITEMS
            )
        ).where(f.closed)
    ).one()

    reached_qc, approved = db.execute(
        select(
            func.count(distinct(f.task_id)).filter(Task.status.in_(REACHED_QC)),
            func.count(distinct(f.task_id)).filter(Task.status == "APPROVED"),
        )
        .select_from(facts)
        .join(Task, Task.id == f.task_id)
        .where(is_recorded)
    ).one()

    # The newest automatic check and the newest QC decision of each call's recording.
    newest = (
        select(AudioQcResult.automated, AudioQcResult.outcome)
        .where(
            AudioQcResult.recording_id.in_(
                select(f.recording_id).where(f.recording_id.is_not(None))
            )
        )
        .ext(distinct_on(AudioQcResult.recording_id, AudioQcResult.automated))
        .order_by(
            AudioQcResult.recording_id, AudioQcResult.automated, AudioQcResult.created_at.desc()
        )
        .subquery()
    )
    automatic: dict[str, int] = {}
    decided: dict[str, int] = {}
    for automated, outcome, count in sorted(
        db.execute(
            select(newest.c.automated, newest.c.outcome, func.count()).group_by(
                newest.c.automated, newest.c.outcome
            )
        ).all(),
        key=lambda r: (-int(r[2]), str(r[1])),
    ):
        (automatic if automated else decided)[outcome] = int(count)

    closed_count = sum(states.get(s, 0) for s in CLOSED_BY_MODERATOR)
    n_recorded = states.get("RECORDED", 0)
    return Analytics(
        days=days,
        truncated=False,
        calls=total,
        in_call=states.get("DIALLING", 0) - stale,
        stale_calls=stale,
        recorded=n_recorded,
        dial_failed=states.get("DIAL_FAILED", 0),
        cancelled=states.get("CANCELLED", 0),
        waiting_for_recording=states.get("WAITING_FOR_RECORDING", 0),
        needs_person=sum(states.get(s, 0) for s in NEEDS_PERSON) + stale,
        success_pct=round(100 * n_recorded / total, 1) if total else None,
        avg_call_minutes=_round(avg_call),
        avg_fetch_minutes=_round(avg_fetch),
        recorded_minutes=round(int(recorded_ms) / 60000, 1),
        today_recorded_minutes=round(int(today_ms) / 60000, 1),
        target_minutes_per_day=_target_minutes(db, principal, project_id),
        funnel={
            "dialled": total,
            "accepted": total - states.get("DIAL_FAILED", 0),
            "closed": closed_count,
            "recorded": n_recorded,
            "sent_to_qc": int(reached_qc),
            "approved": int(approved),
        },
        tasks_called=tasks_called,
        tasks_called_again=tasks_called_again,
        calls_per_task=round(total / tasks_called, 1) if tasks_called else None,
        tasks_by_status=_tasks_by_status(db, principal, project_id),
        tasks_not_called=_tasks_not_called(db, principal, project_id),
        automatic_checks=automatic,
        qc_decisions=decided,
        checklist={item: int(n) for item, n in zip(CHECKLIST_ITEMS, ticks, strict=True)}
        | {"closed_calls": closed_count},
        by_day=list(by_day.values()),
        by_hour=by_hour,
        by_moderator=sorted(
            (
                {
                    "moderator_id": uid,
                    "name": names.get(uid) or "Unknown",
                    "calls": int(count),
                    "recorded": int(n_rec),
                    "failed": int(n_failed),
                    "recorded_minutes": round(int(ms) / 60000, 1),
                    "avg_call_minutes": _round(avg),
                }
                for uid, count, n_rec, n_failed, ms, avg in people
            ),
            key=lambda r: (-int(str(r["calls"])), str(r["name"])),
        ),
        by_project=sorted(
            (
                {
                    "project_id": pid,
                    "code": codes.get(pid, ("", ""))[0],
                    "name": codes.get(pid, ("", ""))[1],
                    "calls": int(count),
                    "recorded": int(n_rec),
                    "failed": int(n_failed),
                    "recorded_minutes": round(int(ms) / 60000, 1),
                }
                for pid, count, n_rec, n_failed, ms in projects
            ),
            key=lambda r: (-int(str(r["calls"])), str(r["code"])),
        ),
        cancel_reasons=reasons,
        problems=problems,
    )


def _target_minutes(
    db: Session, principal: Principal, project_id: uuid.UUID | None
) -> float | None:
    """The telephony target for a day, in minutes, of the projects this person manages (every
    project for a Super Admin): the chosen project's own, or else the live (ACTIVE) projects'
    together, as on the dashboard. None for people who only see their own calls: a project's
    target is not theirs alone."""
    conditions: list[ColumnElement[bool]] = [Project.allows_telephony.is_(True)]
    if not principal.is_super_admin:
        managed = _managed(principal)
        if not managed:
            return None
        conditions.append(Project.id.in_(managed))
    conditions.append(
        Project.id == project_id if project_id is not None else Project.status == "ACTIVE"
    )
    query = select(func.coalesce(func.sum(Project.target_telephony_hours_per_day), 0)).where(
        *conditions
    )
    return round(float(db.scalar(query) or 0) * 60, 1)


def _task_scope(principal: Principal, project_id: uuid.UUID | None) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [Task.recording_mode == "TELEPHONY"]
    if project_id is not None:
        conditions.append(Task.project_id == project_id)
    if principal.is_super_admin:
        return conditions
    mine = and_(
        in_projects(principal, Task.project_id),
        exists().where(
            TaskAssignment.task_id == Task.id,
            TaskAssignment.role_code == Role.MODERATOR.value,
            TaskAssignment.active.is_(True),
            TaskAssignment.user_id == principal.user_id,
        ),
    )
    managed = _managed(principal)
    conditions.append(or_(Task.project_id.in_(managed), mine) if managed else mine)
    return conditions


def _tasks_by_status(
    db: Session, principal: Principal, project_id: uuid.UUID | None
) -> dict[str, int]:
    rows = db.execute(
        select(Task.status, func.count())
        .where(*_task_scope(principal, project_id))
        .group_by(Task.status)
    ).all()
    return {status: int(n) for status, n in sorted(rows, key=lambda r: -int(r[1]))}


def _tasks_not_called(db: Session, principal: Principal, project_id: uuid.UUID | None) -> int:
    """Phone tasks given to a moderator, or started, that nobody has called yet."""
    return int(
        db.scalar(
            select(func.count())
            .select_from(Task)
            .where(
                *_task_scope(principal, project_id),
                Task.status.in_(("ASSIGNED", "IN_PROGRESS")),
                ~exists().where(Call.task_id == Task.id),
            )
        )
        or 0
    )


@dataclass
class CallRow:
    call: Call
    task_code: str
    project_code: str
    moderator_name: str
    stale: bool
    recording_seconds: float | None = None


def _rows(db: Session, calls: list[Call], stale_before: datetime) -> list[CallRow]:
    if not calls:
        return []
    tasks = {
        tid: code
        for tid, code in db.execute(
            select(Task.id, Task.task_code).where(Task.id.in_({c.task_id for c in calls}))
        ).all()
    }
    projects = {
        pid: code
        for pid, code in db.execute(
            select(Project.id, Project.code).where(Project.id.in_({c.project_id for c in calls}))
        ).all()
    }
    names = display_names(db, (c.moderator_id for c in calls))
    recording_ids = {c.recording_id for c in calls if c.recording_id is not None}
    lengths = (
        {
            rid: int(ms or 0)
            for rid, ms in db.execute(
                select(AudioAsset.recording_id, func.max(AudioAsset.duration_ms))
                .where(
                    AudioAsset.recording_id.in_(recording_ids),
                    AudioAsset.kind == TELEPHONY_DELIVERY_KIND,
                )
                .group_by(AudioAsset.recording_id)
            ).all()
        }
        if recording_ids
        else {}
    )
    return [
        CallRow(
            c,
            tasks.get(c.task_id, ""),
            projects.get(c.project_id, ""),
            names.get(c.moderator_id, ""),
            c.state == "DIALLING" and c.dialled_at < stale_before,
            round(lengths[c.recording_id] / 1000, 1)
            if c.recording_id is not None and c.recording_id in lengths
            else None,
        )
        for c in calls
    ]


def _state_filter(state: str | None, stale_before: datetime) -> list[ColumnElement[bool]]:
    if state == "NEEDS_PERSON":
        return [
            or_(
                Call.state.in_(NEEDS_PERSON),
                and_(Call.state == "DIALLING", Call.dialled_at < stale_before),
            )
        ]
    return [Call.state == state] if state else []


def _in_period(days: int, settings: Settings, now: datetime) -> ColumnElement[bool]:
    """Calls of the last `days` days, today included, the days counted in the report time zone:
    one rule for the list of calls and its CSV, so both hold the same calls (D-159)."""
    first_day, _ = day_range(days, settings.report_timezone, now)
    return Call.dialled_at >= start_of(first_day, ZoneInfo(settings.report_timezone))


def list_calls(
    db: Session,
    principal: Principal,
    settings: Settings,
    *,
    project_id: uuid.UUID | None,
    state: str | None,
    days: int | None,
    page: int,
    page_size: int,
) -> tuple[list[CallRow], int]:
    """The calls this person may see, newest first, a page at a time. With `days`, only those
    of the period, as in the CSV (D-159); without, every call (a moderator's own list)."""
    _check(principal)
    now = datetime.now(UTC)
    stale_before = _stale_before(settings, now)
    conditions = [*_call_scope(principal, project_id), *_state_filter(state, stale_before)]
    if days is not None:
        conditions.append(_in_period(days, settings, now))
    calls, total = paginate(
        db, select(Call).where(*conditions).order_by(Call.dialled_at.desc()), page, page_size
    )
    return _rows(db, calls, stale_before), total


CSV_COLUMNS = (
    "started",
    "closed",
    "project",
    "task",
    "moderator",
    "agent_seat",
    "number_ends_in",
    "state",
    "cancel_reason",
    "problem",
    "call_seconds",
    "recording_seconds",
    "a_joined",
    "b_joined",
    "moderator_muted",
    "quality_ok",
    "provider",
    "provider_reference",
    "provider_call",
    "tries_to_fetch",
    "note",
)


def calls_csv(
    db: Session,
    principal: Principal,
    settings: Settings,
    *,
    project_id: uuid.UUID | None,
    days: int,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Every call of the period as a CSV (newest first) and the row count. Times are in the
    report time zone. No phone numbers: the last two digits only. A period with more than
    MAX_CSV_ROWS calls is refused (422 TOO_LARGE), never cut short without a word. The file
    starts with the mark that makes spreadsheet software read it as UTF-8 (EXP-007), so names
    and notes in any script show as written."""
    _check_manager(principal)
    tz = ZoneInfo(settings.report_timezone)
    now = now or datetime.now(UTC)
    conditions = [*_call_scope(principal, project_id), _in_period(days, settings, now)]
    count = int(db.scalar(select(func.count()).select_from(Call).where(*conditions)) or 0)
    if count > MAX_CSV_ROWS:
        raise AppError(
            f"More than {MAX_CSV_ROWS:,} calls in this period: choose a project or a shorter "
            "period",
            code="TOO_LARGE",
            status_code=422,
        )

    def local(value: datetime | None) -> str:
        return value.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") if value else ""

    def line(row: CallRow) -> list[object]:
        c = row.call
        ticked = checklist_of(c)
        seconds: object = (
            round((c.closed_at - c.dialled_at).total_seconds())
            if c.closed_at is not None and c.state in CLOSED_BY_MODERATOR
            else ""
        )
        return [
            local(c.dialled_at),
            local(c.closed_at),
            row.project_code,
            row.task_code,
            row.moderator_name,
            c.agent_id,
            c.phone_hint,
            "LEFT_OPEN" if row.stale else c.state,
            c.cancel_reason or "",
            c.failure_code if c.failure_code and c.state != "RECORDED" else "",
            seconds,
            "" if row.recording_seconds is None else row.recording_seconds,
            *("yes" if item in ticked else "no" for item in CHECKLIST_ITEMS),
            c.provider,
            c.provider_reference or "",
            mask(c.provider_session_id or ""),
            c.fetch_attempts,
            c.note,
        ]

    stale_before = _stale_before(settings, now)
    # Read a thousand calls at a time, each batch with its own lookups, so the calls of a long
    # period are never all in memory at once (D-165).
    batches = db.scalars(
        select(Call)
        .where(*conditions)
        .order_by(Call.dialled_at.desc(), Call.id)
        .execution_options(yield_per=CSV_BATCH)
    ).partitions()
    lines = [line(row) for batch in batches for row in _rows(db, list(batch), stale_before)]
    return write_table(CSV_COLUMNS, lines, bom=True), len(lines)


def day_range(days: int, tz_name: str, now: datetime | None = None) -> tuple[date, date]:
    """First and last calendar day of the period (the last `days` days, today included) in this
    time zone."""
    tz = ZoneInfo(tz_name)
    last = (now or datetime.now(UTC)).astimezone(tz).date()
    return last - timedelta(days=max(1, min(MAX_DAYS, days)) - 1), last
