"""Project reports (D-094, D-095, D-105): one table per download, as CSV or TSV.

- "progress": one row per task (status, people, recording length, checks, decisions, dates);
- "participants": one row per participant with recorded, approved and payable minutes (D-095).

Times in a report are in the report time zone (REPORT_TIMEZONE, India time by default), as on
every page and in the calls CSV, written "YYYY-MM-DD HH:MM".

Recordings themselves are exported as a bundle made in the background: see bundle.py and jobs.py;
one task's bundle is made at once from its page (D-136).
Access: exports.create in the project, the project visible to the caller. Every export is audited.
"""

from __future__ import annotations

import hashlib
import tempfile
import threading
import uuid
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import IO, cast
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core import xlsx
from app.core.config import Settings
from app.core.days import local_now
from app.core.errors import AppError
from app.core.permissions import Perm, Role
from app.core.slots import turn
from app.core.storage import ObjectStorage
from app.modules.audio_qc.models import AudioQcResult
from app.modules.audit import service as audit
from app.modules.auth.deps import Principal
from app.modules.auth.models import User
from app.modules.auth.security import FieldCipher
from app.modules.exports import bundle, minutes
from app.modules.exports.bundle import table
from app.modules.exports.models import TABLE_FORMATS
from app.modules.participants import consent
from app.modules.participants.models import Participant, ParticipantProjectLink
from app.modules.projects.models import Project
from app.modules.projects.service import get_manageable
from app.modules.recordings.models import (
    DELIVERY_KINDS,
    AudioAsset,
    Recording,
    current_recordings_query,
)
from app.modules.tasks import service as tasks
from app.modules.tasks.models import Task, TaskAssignment, TaskStatusHistory
from app.modules.telephony.models import Call
from app.modules.users.service import display_names

REPORTS = ("progress", "participants")
# A task's bundle is held in memory up to this size while it is made, then in MEDIA_WORK_DIR.
SPOOL_BYTES = 8 * 1024 * 1024
# At most this many tasks' bundles are made at once in one process; the rest wait their turn.
BUILD_SLOTS = 2
BUILD_WAIT_SECONDS = 10.0
BUILDS_BUSY = "Another download is being prepared. Try again in a minute."
_builds = threading.BoundedSemaphore(BUILD_SLOTS)


def _local(value: datetime | None, tz: ZoneInfo) -> str:
    """A time as "YYYY-MM-DD HH:MM" in the report time zone; "" when there is none."""
    return value.astimezone(tz).strftime("%Y-%m-%d %H:%M") if value else ""


def report_project(
    db: Session, principal: Principal, project_id: uuid.UUID, content: str, table_format: str
) -> Project:
    """The project of a report this person may download (EXP-008)."""
    if content not in REPORTS or table_format not in TABLE_FORMATS:
        raise AppError("Choose what to export", code="VALIDATION_ERROR", status_code=422)
    return get_manageable(db, principal, project_id, Perm.EXPORTS_CREATE)


def record(
    db: Session,
    principal: Principal,
    project: Project,
    content: str,
    table_format: str,
    ip: str | None,
) -> None:
    audit.record(
        db,
        action="project.exported",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        actor_id=principal.user_id,
        ip=ip,
        after={"content": content, "format": table_format},
    )
    db.commit()


def file_name(project: Project, content: str, table_format: str, *, tz_name: str) -> str:
    """progress_PRJ0001_20261122.csv: dated in `tz_name`, the report time zone."""
    day = local_now(tz_name).strftime("%Y%m%d")
    return f"{content}_{project.code}_{day}.{table_format}"


def report(db: Session, project: Project, content: str, table_format: str, *, tz_name: str) -> str:
    """The report as text; its times in `tz_name` (the report time zone)."""
    if content == "progress":
        return progress_table(db, project, table_format, tz_name=tz_name)
    return participants_table(db, project, table_format)


# ---------------------------------------------------------------- progress report


# The progress report's columns: one row per task (D-094).
PROGRESS_COLUMNS = (
    "task_code",
    "status",
    "mode",
    "priority",
    "due_date",
    "created_at",
    "participant_a",
    "participant_a_language",
    "participant_b",
    "participant_b_language",
    "moderator",
    "qc_executive",
    "finished_recordings",
    "latest_recording_minutes",
    "effective_speech_minutes",
    "automatic_check",
    "qc_decision",
    "approved_at",
    "phone_calls",
    "last_call_state",
)
# A task list's export (D-216): the progress report's columns, with each task's project in front
# and why it stopped, who made it and when it last moved behind. No names, phone numbers or emails
# of participants: their codes only, as on the task list.
TASK_EXPORT_COLUMNS = (
    "project_code",
    "project_name",
    *PROGRESS_COLUMNS,
    "reason",
    "created_by",
    "last_change_at",
)


def progress_table(
    db: Session, project: Project, table_format: str = "csv", *, tz_name: str
) -> str:
    """One row per task. Every column comes from one query over the whole project, so the
    report costs the same dozen queries for ten tasks or ten thousand. Its times (created_at,
    approved_at) are in `tz_name`, the report time zone."""
    ids = select(Task.id).where(Task.project_id == project.id)
    rows = [row for _, row in task_rows(db, ids, ZoneInfo(tz_name))]
    return table(list(PROGRESS_COLUMNS), rows, table_format)


def task_rows(db: Session, ids: Select[uuid.UUID], tz: ZoneInfo) -> list[tuple[Task, list[object]]]:
    """Each of these tasks with its progress-report row (PROGRESS_COLUMNS), by task code. `ids`:
    a query of the tasks' ids. Every column comes from one query over all of them."""
    # Its own query, never tied to a query of tasks it sits in (auto-correlation).
    ids = ids.order_by(None).correlate(None)
    tasks = list(db.scalars(select(Task).where(Task.id.in_(ids)).order_by(Task.task_code)))
    if not tasks:
        return []
    in_tasks = ids
    people_ids = {pid for t in tasks for pid in (t.participant_a_id, t.participant_b_id)}
    people = {
        pid: (code, language)
        for pid, code, language in db.execute(
            select(Participant.id, Participant.participant_code, Participant.language_code).where(
                Participant.id.in_(people_ids)
            )
        )
    }
    assignees = {
        (tid, role): name
        for tid, role, name in db.execute(
            select(TaskAssignment.task_id, TaskAssignment.role_code, User.display_name)
            .join(User, User.id == TaskAssignment.user_id)
            .where(TaskAssignment.active.is_(True), TaskAssignment.task_id.in_(in_tasks))
        )
    }
    finished = {
        tid: int(n)
        for tid, n in db.execute(
            select(Recording.task_id, func.count())
            .where(Recording.state == "READY", Recording.task_id.in_(in_tasks))
            .group_by(Recording.task_id)
        )
    }
    # The current recording of each task (D-135), its delivery file and its audio QC results.
    latest = {
        tid: rid
        for rid, tid, _ in db.execute(
            current_recordings_query().where(Recording.task_id.in_(in_tasks))
        )
    }
    latest_ids = list(latest.values())
    delivery_ms: dict[uuid.UUID, int] = {}
    effective_ms: dict[uuid.UUID, int | None] = {}
    automatic: dict[uuid.UUID, str] = {}
    decision: dict[uuid.UUID, str] = {}
    if latest_ids:
        delivery = db.execute(
            select(AudioAsset.recording_id, AudioAsset.duration_ms, AudioAsset.effective_ms)
            .where(
                AudioAsset.recording_id.in_(latest_ids),
                AudioAsset.kind.in_(DELIVERY_KINDS),
                AudioAsset.deleted_at.is_(None),
            )
            .ext(distinct_on(AudioAsset.recording_id))
            .order_by(AudioAsset.recording_id, AudioAsset.version.desc())
        ).all()
        delivery_ms = {rid: int(ms or 0) for rid, ms, _ in delivery}
        # Effective speech (D-148); empty until the file is measured.
        effective_ms = {rid: eff for rid, _, eff in delivery}
        # Newest first: the first result seen of each kind is the one that counts.
        for rid, automated, outcome in db.execute(
            select(AudioQcResult.recording_id, AudioQcResult.automated, AudioQcResult.outcome)
            .where(AudioQcResult.recording_id.in_(latest_ids))
            .order_by(AudioQcResult.created_at.desc())
        ):
            (automatic if automated else decision).setdefault(rid, outcome)
    approved_at = dict(db.execute(minutes.approval_times({t.project_id for t in tasks})).all())
    # Phone calls per task, and the state of the newest one (D-103).
    call_counts = {
        tid: int(n)
        for tid, n in db.execute(
            select(Call.task_id, func.count())
            .where(Call.task_id.in_(in_tasks))
            .group_by(Call.task_id)
        )
    }
    last_call = dict(
        db.execute(
            select(Call.task_id, Call.state)
            .where(Call.task_id.in_(in_tasks))
            .ext(distinct_on(Call.task_id))
            .order_by(Call.task_id, Call.dialled_at.desc())
        ).all()
    )
    rows: list[tuple[Task, list[object]]] = []
    for task in tasks:
        a_code, a_language = people.get(task.participant_a_id, ("", ""))
        b_code, b_language = people.get(task.participant_b_id, ("", ""))
        newest = latest.get(task.id)
        ms = delivery_ms.get(newest) if newest else None
        effective = effective_ms.get(newest) if newest else None
        rows.append(
            (
                task,
                [
                    task.task_code,
                    task.status,
                    task.recording_mode,
                    task.priority,
                    task.due_at.date().isoformat() if task.due_at else "",
                    _local(task.created_at, tz),
                    a_code,
                    a_language,
                    b_code,
                    b_language,
                    assignees.get((task.id, Role.MODERATOR.value), ""),
                    assignees.get((task.id, Role.QC_EXECUTIVE.value), ""),
                    finished.get(task.id, 0),
                    round(ms / 60000, 2) if ms is not None else "",
                    round(effective / 60000, 2) if effective is not None else "",
                    automatic.get(newest, "") if newest else "",
                    decision.get(newest, "") if newest else "",
                    _local(approved_at.get(task.id), tz) if task.status == "APPROVED" else "",
                    call_counts.get(task.id, 0) if task.recording_mode == "TELEPHONY" else "",
                    last_call.get(task.id, ""),
                ],
            )
        )
    return rows


def task_export(
    db: Session,
    ids: Select[uuid.UUID],
    *,
    tz_name: str,
    extra: tuple[str, dict[uuid.UUID, str]] | None = None,
) -> tuple[list[str], list[list[object]]]:
    """A task list as a table (D-216): TASK_EXPORT_COLUMNS for each of these tasks, by task code;
    `extra`, a column's name and its value for each task, at the end (a person's part in it)."""
    tz = ZoneInfo(tz_name)
    ids = ids.order_by(None).correlate(None)
    found = task_rows(db, ids, tz)
    columns = [*TASK_EXPORT_COLUMNS, *([extra[0]] if extra else [])]
    if not found:
        return columns, []
    projects = {
        p.id: p
        for p in db.scalars(select(Project).where(Project.id.in_({t.project_id for t, _ in found})))
    }
    makers = display_names(db, {t.created_by for t, _ in found if t.created_by})
    moved = dict(
        db.execute(
            select(TaskStatusHistory.task_id, func.max(TaskStatusHistory.created_at))
            .where(TaskStatusHistory.task_id.in_(ids))
            .group_by(TaskStatusHistory.task_id)
        ).all()
    )
    rows: list[list[object]] = []
    for task, row in found:
        project = projects[task.project_id]
        rows.append(
            [
                project.code,
                project.name,
                *row,
                task.reason_code or "",
                makers.get(task.created_by, "") if task.created_by else "",
                _local(moved.get(task.id), tz),
                *([extra[1].get(task.id, "")] if extra else []),
            ]
        )
    return columns, rows


# ---------------------------------------------------------------- page exports (D-216)

# The download formats of the exports on the Tasks, Participants and user pages.
EXPORT_FORMATS = ("csv", "xlsx")


def table_file(
    columns: Sequence[str], rows: Sequence[Sequence[object]], table_format: str, *, sheet: str
) -> tuple[bytes | str, str]:
    """(body, media type): a CSV file (marked UTF-8 for spreadsheet software, every cell safe,
    D-088) or an Excel workbook of one sheet (text never written as a formula)."""
    if table_format == "xlsx":
        cells = cast(Sequence[Sequence[xlsx.Cell]], rows)
        return xlsx.write_workbook([(sheet, columns, cells)]), xlsx.MEDIA_TYPE
    return table(list(columns), [list(r) for r in rows], "csv"), "text/csv; charset=utf-8"


def dated_name(stem: str, table_format: str, *, tz_name: str) -> str:
    """tasks_20261221.csv: dated in `tz_name`, the report time zone."""
    return f"{stem}_{local_now(tz_name):%Y%m%d}.{table_format}"


# A project's participants with their details (D-216): no phone number, email or bank details
# (the contacts export, for Super Admins, has the phone numbers).
PARTICIPANT_DETAIL_COLUMNS = (
    "participant_code",
    "name",
    "language",
    "dialect",
    "age",
    "gender",
    "current_state",
    "current_district",
    "current_pincode",
    "native_state",
    "native_district",
    "native_pincode",
    "native_language",
    "education",
    "education_medium",
    "recording_state",
    "recording_district",
    "recording_pincode",
    "moderator",
    "added_at",
    "approved_at",
    "consent",
    "consent_at",
    "address_proof",
    "tasks",
    "conversations_recorded",
    "recorded_minutes",
    "approved_minutes",
)


def participant_details(
    db: Session, principal: Principal, project_id: uuid.UUID, *, tz_name: str
) -> tuple[Project, list[list[object]]]:
    """Every participant of the project (not removed ones) with their speaker details, moderator,
    consent, address proof, tasks and minutes, by code; for the people who manage the project's
    participants. Every column comes from one query over the whole project."""
    project = get_manageable(db, principal, project_id, Perm.PARTICIPANTS_MANAGE)
    tz = ZoneInfo(tz_name)
    found = db.execute(
        select(Participant, ParticipantProjectLink)
        .join(ParticipantProjectLink, ParticipantProjectLink.participant_id == Participant.id)
        .where(ParticipantProjectLink.project_id == project.id, Participant.deleted_at.is_(None))
        .order_by(Participant.participant_code)
    ).all()
    ids = [p.id for p, _ in found]
    standing = consent.standings(db, project, ids)
    proofs = consent.address_proofs(db, project.id, ids)
    totals = minutes.per_participant(db, project.id)
    moderators = display_names(db, {link.added_by_moderator_id for _, link in found})
    task_counts: dict[uuid.UUID, int] = {}
    for a_id, b_id in db.execute(
        select(Task.participant_a_id, Task.participant_b_id).where(Task.project_id == project.id)
    ):
        for pid in (a_id, b_id):
            task_counts[pid] = task_counts.get(pid, 0) + 1
    rows: list[list[object]] = []
    for person, link in found:
        own = standing.get(person.id)
        made = totals.get(person.id)
        rows.append(
            [
                person.participant_code,
                person.display_label,
                person.language_code,
                person.dialect,
                person.age if person.age is not None else "",
                person.gender or "",
                person.current_state or "",
                person.current_district or "",
                person.current_pincode or "",
                person.native_state or "",
                person.district,
                person.native_pincode or "",
                person.native_language or "",
                person.education or "",
                person.education_medium or "",
                person.recording_state or "",
                person.recording_district or "",
                person.recording_pincode or "",
                moderators.get(link.added_by_moderator_id, "")
                if link.added_by_moderator_id
                else "",
                _local(link.created_at, tz),
                _local(link.approved_at, tz),
                (own.status or "") if own else "",
                _local(own.at, tz) if own else "",
                "yes" if person.id in proofs else "no",
                task_counts.get(person.id, 0),
                made.conversations if made else 0,
                minutes.as_minutes(made.recorded_ms) if made else 0,
                minutes.as_minutes(made.approved_ms) if made else 0,
            ]
        )
    return project, rows


def participants_table(db: Session, project: Project, table_format: str = "csv") -> str:
    """Minutes per participant (D-095, D-111): each conversation's length is split equally
    between its two participants; every column is the participant's share."""
    totals = minutes.per_participant(db, project.id)
    people = (
        {p.id: p for p in db.scalars(select(Participant).where(Participant.id.in_(list(totals))))}
        if totals
        else {}
    )
    rows: list[list[object]] = []
    columns = [
        "participant_code",
        "language",
        "conversations_recorded",
        "recorded_minutes",
        "conversations_approved",
        "approved_minutes",
        "payable_minutes",
    ]
    for pid, t in sorted(
        totals.items(), key=lambda kv: people[kv[0]].participant_code if kv[0] in people else ""
    ):
        person = people.get(pid)
        rows.append(
            [
                *(
                    person.participant_code if person else "",
                    person.language_code if person else "",
                    t.conversations,
                    minutes.as_minutes(t.recorded_ms),
                    t.approved_conversations,
                    minutes.as_minutes(t.approved_ms),
                    minutes.as_minutes(t.payable_ms),
                )
            ]
        )
    return table(columns, rows, table_format)


# ---------------------------------------------------------------- one task's bundle


def task_bundle(
    db: Session,
    settings: Settings,
    storage: ObjectStorage,
    cipher: FieldCipher,
    principal: Principal,
    task_id: uuid.UUID,
    ip: str | None,
) -> tuple[str, IO[bytes], int]:
    """One task's files as a bundle (D-136): its current recording's delivery file, details file
    and consent record, in the folders and with the tables of a project export. Approved tasks
    only, as the project export's own default. Made at once, while the person waits (BUILD_SLOTS
    at a time, 503 BUSY after BUILD_WAIT_SECONDS): returns the file name, the ZIP (read from the
    start) and its size. Audited as task.exported."""
    task = tasks.get_task(db, principal, task_id)
    project = db.get_one(Project, task.project_id)
    # Audio and details, approved tasks, CSV tables, in the project's layout (D-149).
    sel = bundle.Selection(layout=project.export_layout)
    bundle.check(db, principal, project, sel)
    if task.status != "APPROVED":
        raise AppError(
            "The task's files can be downloaded here once it is approved",
            code="TASK_NOT_APPROVED",
            status_code=409,
        )
    entries = bundle.select_entries(db, project, sel, settings.report_timezone, task_id=task.id)
    if not entries:
        raise AppError(
            "This task has no finished recording", code="NOTHING_TO_EXPORT", status_code=409
        )
    name = bundle.file_name(project, sel, task_code=task.task_code)
    export_id = str(uuid.uuid4())
    made = bundle.Bundle(
        db=db,
        storage=storage,
        cipher=cipher,
        project=project,
        selection=sel,
        entries=entries,
        export_id=export_id,
        requested_by=principal.display_name,
    )
    work = Path(settings.media_work_dir)
    work.mkdir(parents=True, exist_ok=True)
    with turn(_builds, BUILD_WAIT_SECONDS, BUILDS_BUSY):
        out = tempfile.SpooledTemporaryFile(max_size=SPOOL_BYTES, dir=str(work))  # noqa: SIM115 - handed on
        digest = hashlib.sha256()
        try:
            for part in made.parts():
                out.write(part)
                digest.update(part)
        except bundle.BundleError as exc:
            out.close()
            raise AppError(str(exc), code="EXPORT_FAILED", status_code=409) from None
        except BaseException:
            out.close()
            raise
    size = out.tell()
    out.seek(0)
    audit.record(
        db,
        action="task.exported",
        entity_type="task",
        entity_id=task_id,
        project_id=project.id,
        actor_id=principal.user_id,
        ip=ip,
        after={
            "export_id": export_id,
            "file_name": name,
            "bytes": size,
            "sha256": digest.hexdigest(),
            "layout": sel.layout,
            "missing": made.missing,
        },
    )
    db.commit()
    return name, out, size
