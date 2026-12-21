"""Recording tasks (TASK-*).

Visibility: Super Admin sees every task; a holder of tasks.assign sees tasks in their projects;
everyone else sees only tasks they are actively assigned to (TASK-005). A task is made, and given
to a moderator, only for two people who agreed to the project's consent form (D-129), and made
only within the project's pairing rules (D-143, pairing.py).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

from sqlalchemy import (
    Exists,
    Select,
    String,
    and_,
    distinct,
    exists,
    func,
    literal,
    or_,
    select,
    text,
    union_all,
)
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import Session

from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm, Role
from app.db.paging import paginate
from app.modules.audit import service as audit
from app.modules.auth.deps import Principal, in_projects
from app.modules.auth.models import RoleRecord, User, UserRole
from app.modules.participants import consent
from app.modules.participants.models import ConsentRecord, Participant, ParticipantProjectLink
from app.modules.projects.models import Project, ProjectMembership
from app.modules.projects.service import ensure_accepts_new_work, get_manageable
from app.modules.tasks import pairing, workflow
from app.modules.tasks.models import Task, TaskAssignment, TaskComment, TaskStatusHistory
from app.modules.users.service import display_names

logger = logging.getLogger("app.tasks")

# Statuses in which the moderator may still be changed. RECORDED too: the recording waits for its
# moderator to listen and send it on, and another one can do that when they cannot.
REASSIGNABLE = frozenset({"DRAFT", "ASSIGNED", "ON_HOLD", "RECORDED"})
# Statuses in which the task page offers Delete (D-115), to people who assign tasks, while nothing
# has happened on the task (work_on).
DELETABLE = frozenset({"DRAFT", "ASSIGNED", "CANCELLED"})
# The task has ended: where it stopped is read from its history (ended_from).
ENDED = frozenset({"REJECTED", "CANCELLED"})
# A task's row is locked FOR NO KEY UPDATE while its status or moderator changes (TASK-005): two
# changes at once are made one after the other, and the second sees the status the first left.
# It does not wait for rows that only point at the task (QC results, assignments), which a plain
# FOR UPDATE would, so two decisions sent at once cannot deadlock.
ROW_LOCK = {"key_share": True}


class _RoleWords(NamedTuple):
    noun: str  # in messages
    wrong_role: str  # error code for someone without the role
    audit_prefix: str  # audit actions <prefix>assigned / <prefix>reassigned
    audit_key: str


# The roles a person is assigned to a task in.
_ROLE_WORDS = {
    Role.MODERATOR: _RoleWords("moderator", "NOT_A_MODERATOR", "task.", "moderator"),
    Role.QC_EXECUTIVE: _RoleWords("QC Executive", "NOT_A_QC_EXECUTIVE", "task.qc_", "qc"),
}


def _role_noun(role_code: str) -> str:
    """How a task role reads at the start of a history line ("Moderator", "QC Executive")."""
    noun = next((w.noun for r, w in _ROLE_WORDS.items() if r.value == role_code), role_code)
    return noun[:1].upper() + noun[1:]


def active_assignee(db: Session, task_id: uuid.UUID, role_code: str) -> TaskAssignment | None:
    return db.scalar(
        select(TaskAssignment).where(
            TaskAssignment.task_id == task_id,
            TaskAssignment.role_code == role_code,
            TaskAssignment.active.is_(True),
        )
    )


def _is_assigned(db: Session, task_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    return bool(
        db.scalar(
            select(
                exists().where(
                    TaskAssignment.task_id == task_id,
                    TaskAssignment.user_id == user_id,
                    TaskAssignment.active.is_(True),
                )
            )
        )
    )


def is_moderator(db: Session, principal: Principal, task: Task) -> bool:
    """The caller is the task's assigned moderator."""
    moderator = active_assignee(db, task.id, Role.MODERATOR.value)
    return moderator is not None and moderator.user_id == principal.user_id


def require_moderator(db: Session, principal: Principal, task: Task, message: str) -> None:
    """Only the task's assigned moderator may do this; anyone else gets 403 with `message`."""
    if not is_moderator(db, principal, task):
        raise forbidden(message)


def actor_from(
    principal: Principal, task: Task, moderator: TaskAssignment | None
) -> workflow.Actor:
    """The caller as the workflow sees them, given the task's moderator assignment."""
    return workflow.Actor(
        can_assign=principal.can_in_project(Perm.TASKS_ASSIGN, task.project_id),
        is_moderator=moderator is not None and moderator.user_id == principal.user_id,
        can_sqc=principal.can_in_project(Perm.SQC_REVIEW, task.project_id),
    )


def actor_for(db: Session, principal: Principal, task: Task) -> workflow.Actor:
    return actor_from(principal, task, active_assignee(db, task.id, Role.MODERATOR.value))


def get_task(db: Session, principal: Principal, task_id: uuid.UUID) -> Task:
    if not principal.can(Perm.TASKS_VIEW):
        raise forbidden()
    task = db.get(Task, task_id)
    if task is None:
        raise not_found("Task")
    if principal.is_super_admin:
        return task
    if task.project_id not in principal.project_ids:
        raise not_found("Task")
    if principal.can_in_project(Perm.TASKS_ASSIGN, task.project_id) or _is_assigned(
        db, task.id, principal.user_id
    ):
        return task
    if principal.can_in_project(Perm.SQC_REVIEW, task.project_id) and (
        task.status == "SQC_REVIEW" or db.scalar(select(sqc_decided(principal.user_id, task.id)))
    ):
        return task
    raise not_found("Task")


def _qc_passed_by(db: Session, task: Task) -> uuid.UUID | None:
    """Who passed the task's recording at QC and sent it to the SQC check (D-178)."""
    return db.scalar(
        select(TaskStatusHistory.actor_id)
        .where(
            TaskStatusHistory.task_id == task.id,
            TaskStatusHistory.from_status == "AUDIO_QC",
            TaskStatusHistory.to_status == "SQC_REVIEW",
        )
        .order_by(TaskStatusHistory.created_at.desc())
        .limit(1)
    )


def sqc_decided(user_id: uuid.UUID, task_id: Any) -> Exists:
    """The task left the SQC check by this person's word (D-178): an SQC keeps seeing it."""
    return exists().where(
        TaskStatusHistory.task_id == task_id,
        TaskStatusHistory.from_status == "SQC_REVIEW",
        TaskStatusHistory.actor_id == user_id,
    )


@dataclass(frozen=True)
class TaskFilter:
    project_id: uuid.UUID | None = None
    status: str | None = None
    mode: str | None = None
    mine: bool = False
    search: str | None = None  # a task code or a participant code, or part of one (O7)


def list_tasks(
    db: Session, principal: Principal, f: TaskFilter, page: int, page_size: int
) -> tuple[list[Task], int]:
    return paginate(
        db, visible_tasks(principal, f).order_by(Task.created_at.desc()), page, page_size
    )


def visible_tasks(principal: Principal, f: TaskFilter) -> Select[Task]:
    """The tasks this person sees, narrowed by the list's filters: the task list and its export
    (D-216) ask the same question."""
    if not principal.can(Perm.TASKS_VIEW):
        raise forbidden()
    query = select(Task)
    mine = exists().where(
        TaskAssignment.task_id == Task.id,
        TaskAssignment.user_id == principal.user_id,
        TaskAssignment.active.is_(True),
    )
    if not principal.is_super_admin:
        query = query.where(in_projects(principal, Task.project_id))
        if not principal.can(Perm.TASKS_ASSIGN):
            # An SQC sees the tasks waiting for the SQC check and the ones they decided (D-178).
            seen = (
                or_(mine, Task.status == "SQC_REVIEW", sqc_decided(principal.user_id, Task.id))
                if principal.can(Perm.SQC_REVIEW)
                else mine
            )
            query = query.where(seen)
    if f.mine:
        query = query.where(mine)
    if f.project_id:
        query = query.where(Task.project_id == f.project_id)
    if f.status:
        query = query.where(Task.status == f.status)
    if f.mode:
        query = query.where(Task.recording_mode == f.mode)
    if f.search and f.search.strip():
        # Codes only (T000123, P000045): never names or phone numbers, so no personal data is
        # searchable here. LIKE wildcards in the input are matched literally.
        term = f.search.strip().upper()
        people = select(Participant.id).where(
            Participant.participant_code.contains(term, autoescape=True)
        )
        query = query.where(
            or_(
                Task.task_code.contains(term, autoescape=True),
                Task.participant_a_id.in_(people),
                Task.participant_b_id.in_(people),
            )
        )
    return query


def moderator_names(db: Session, task_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The active moderator's name of each of these tasks, in one query (the task list, UXW-05)."""
    if not task_ids:
        return {}
    rows = db.execute(
        select(TaskAssignment.task_id, User.display_name)
        .join(User, User.id == TaskAssignment.user_id)
        .where(
            TaskAssignment.task_id.in_(task_ids),
            TaskAssignment.role_code == Role.MODERATOR.value,
            TaskAssignment.active.is_(True),
        )
    )
    return {task_id: name for task_id, name in rows}


def participant_codes(db: Session, tasks: list[Task]) -> dict[uuid.UUID, str]:
    """The participant codes of both people of each of these tasks, in one query (UXW-05)."""
    ids = {t.participant_a_id for t in tasks} | {t.participant_b_id for t in tasks}
    if not ids:
        return {}
    rows = db.execute(
        select(Participant.id, Participant.participant_code).where(Participant.id.in_(ids))
    )
    return {pid: code for pid, code in rows}


# A person's part in a task, on their page under Users (D-214): made it, held it as moderator or QC
# executive (now or before), or moved its status (an SQC's or an admin's decision).
CREATED = "CREATED"
STATUS_CHANGED = "STATUS_CHANGED"
_PART_ORDER = (CREATED, Role.MODERATOR.value, Role.QC_EXECUTIVE.value, STATUS_CHANGED)


@dataclass(frozen=True)
class WorkedOn:
    task: Task
    project: Project
    parts: list[str]
    assigned_now: bool  # holds it now, as moderator or QC executive
    last_at: datetime  # the last time they made, took, left or moved it


def _per_task(user_id: uuid.UUID) -> Select[Any]:
    """(task_id, last_at, parts, now) of every task this person had a part in."""
    touches = union_all(
        select(
            Task.id.label("task_id"),
            Task.created_at.label("at"),
            literal(CREATED, String).label("part"),
            literal(False).label("now"),
        ).where(Task.created_by == user_id),
        select(
            TaskAssignment.task_id,
            func.coalesce(TaskAssignment.ended_at, TaskAssignment.created_at),
            TaskAssignment.role_code,
            TaskAssignment.active,
        ).where(TaskAssignment.user_id == user_id),
        select(
            TaskStatusHistory.task_id,
            TaskStatusHistory.created_at,
            literal(STATUS_CHANGED, String),
            literal(False),
        ).where(TaskStatusHistory.actor_id == user_id),
    ).subquery()
    return select(
        touches.c.task_id,
        func.max(touches.c.at).label("last_at"),
        func.array_agg(distinct(touches.c.part)).label("parts"),
        func.bool_or(touches.c.now).label("now"),
    ).group_by(touches.c.task_id)


def worked_on(
    db: Session, principal: Principal, user_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[WorkedOn], int]:
    """Every task a person had a part in, the one they touched last first (D-214). For the people
    who manage users (Super Admin), who see every task."""
    if not principal.can(Perm.USERS_MANAGE):
        raise forbidden()
    per_task = _per_task(user_id).subquery()
    rows, total = paginate(
        db,
        select(per_task).order_by(per_task.c.last_at.desc(), per_task.c.task_id),
        page,
        page_size,
        scalars=False,
    )
    loaded = {
        task.id: (task, project)
        for task, project in db.execute(
            select(Task, Project)
            .join(Project, Project.id == Task.project_id)
            .where(Task.id.in_([row.task_id for row in rows]))
        )
    }
    return [
        WorkedOn(
            task=loaded[row.task_id][0],
            project=loaded[row.task_id][1],
            parts=[p for p in _PART_ORDER if p in row.parts],
            assigned_now=bool(row.now),
            last_at=row.last_at,
        )
        for row in rows
    ], total


def parts_of(db: Session, principal: Principal, user_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """{task id: their part} of every task a person had a part in, for the export of their tasks
    (D-216): "CREATED; MODERATOR (now); STATUS_CHANGED". For the people who manage users."""
    if not principal.can(Perm.USERS_MANAGE):
        raise forbidden()
    held = {Role.MODERATOR.value, Role.QC_EXECUTIVE.value}
    return {
        row.task_id: "; ".join(
            f"{p} ({'now' if row.now else 'before'})" if p in held else p
            for p in _PART_ORDER
            if p in row.parts
        )
        for row in db.execute(_per_task(user_id))
    }


def ended_from(db: Session, task: Task) -> str | None:
    """Where a rejected or cancelled task stopped (FEW-11): the status it left last, or, for a
    task cancelled while on hold, the status it was held from. None for a task still going."""
    if task.status not in ENDED:
        return None
    return db.scalar(
        select(TaskStatusHistory.from_status)
        .where(
            TaskStatusHistory.task_id == task.id,
            TaskStatusHistory.from_status.is_not(None),
            TaskStatusHistory.from_status != "ON_HOLD",
        )
        .order_by(TaskStatusHistory.created_at.desc())
        .limit(1)
    )


def lock_task(db: Session, task: Task) -> None:
    """Locks the task's row until the transaction ends and reads it again (TASK-005); 404 when
    the task was deleted meanwhile. Call it before checking the status and before adding rows
    that point at the task, so a second change sent at the same moment waits and then sees the
    status the first one left."""
    try:
        db.refresh(task, with_for_update=ROW_LOCK)
    except InvalidRequestError:
        raise not_found("Task") from None


def _record_transition(
    db: Session,
    task: Task,
    target: str,
    actor_id: uuid.UUID | None,
    reason_code: str | None,
    comment: str,
    ip: str | None,
) -> None:
    previous = task.status
    if target == "ON_HOLD":
        task.held_from = previous
    elif previous == "ON_HOLD":
        task.held_from = None
    task.status = target
    task.reason_code = reason_code
    db.add(
        TaskStatusHistory(
            task_id=task.id,
            from_status=previous,
            to_status=target,
            actor_id=actor_id,
            reason_code=reason_code,
            comment=comment,
        )
    )
    audit.record(
        db,
        action="task.status_changed",
        entity_type="task",
        entity_id=task.id,
        project_id=task.project_id,
        actor_id=actor_id,
        ip=ip,
        before={"status": previous},
        after={"status": target, "reason_code": reason_code, "comment": comment},
    )


def transition(
    db: Session,
    task: Task,
    target: str,
    actor: workflow.Actor,
    *,
    actor_id: uuid.UUID | None,
    reason_code: str | None = None,
    comment: str = "",
    ip: str | None = None,
) -> Task:
    """The only way a task's status changes; status, history and audit commit together. The task's
    row is locked and read again first (TASK-005), so the change is checked against the status as
    it is now: an admin's Cancel and a moderator's Start sent at once are made one after the other,
    and the second is refused (409) instead of bringing a cancelled task back. A refused change
    leaves nothing behind: whatever the caller added for it is rolled back with it."""
    try:
        lock_task(db, task)
        workflow.check(
            task.status,
            target,
            actor,
            held_from=task.held_from,
            reason_code=reason_code,
            comment=comment,
        )
        # The final word on a recording is never its maker's: D-088 keeps them out of QC, and the
        # SQC check is held to the same rule (D-163), nor its QC's (D-178).
        if task.status == "SQC_REVIEW" and actor_id is not None:
            if actor_id in recording_people(db, task):
                raise AppError(
                    "The person who records a session cannot give it the final approval",
                    code="SAME_PERSON",
                    status_code=422,
                )
            if actor_id == _qc_passed_by(db, task):
                raise AppError(
                    "The QC Executive who passed this recording cannot also check it for SQC",
                    code="SAME_PERSON",
                    status_code=422,
                )
        _record_transition(db, task, target, actor_id, reason_code, comment, ip)
        if target == "AUDIO_QC":
            auto_assign_qc(db, task)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return task


def recording_people(db: Session, task: Task) -> set[uuid.UUID]:
    """The task's moderator and everyone who made one of its recordings: none of them may check
    the task in QC (D-088)."""
    from app.modules.recordings.models import Recording

    people = set(db.scalars(select(Recording.created_by).where(Recording.task_id == task.id)))
    moderator = active_assignee(db, task.id, Role.MODERATOR.value)
    if moderator is not None:
        people.add(moderator.user_id)
    return people


def auto_assign_qc(db: Session, task: Task) -> uuid.UUID | None:
    """Gives a task reaching QC to a QC Executive of its project (D-116), when it has none: the
    active QC Executive with the fewest tasks waiting in QC; on a tie, the one given a task
    longest ago (round robin). Never the task's moderator or someone who recorded it. Nobody
    fits: the task waits, and a project admin assigns it by hand. Returns the person chosen."""
    if active_assignee(db, task.id, Role.QC_EXECUTIVE.value) is not None:
        return None
    # One choice at a time per project, so two tasks sent together are spread, not doubled.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"qc-assign:{task.project_id}"}
    )
    excluded = recording_people(db, task)
    qc_role = select(RoleRecord.id).where(RoleRecord.code == Role.QC_EXECUTIVE.value)
    candidates = [
        u
        for u in db.scalars(
            select(User)
            .join(ProjectMembership, ProjectMembership.user_id == User.id)
            .where(
                ProjectMembership.project_id == task.project_id,
                User.status == "ACTIVE",
                exists().where(
                    UserRole.user_id == User.id, UserRole.role_id.in_(qc_role.scalar_subquery())
                ),
            )
        )
        if u.id not in excluded
    ]
    if not candidates:
        return None
    ids = [u.id for u in candidates]
    waiting = dict(
        db.execute(
            select(TaskAssignment.user_id, func.count())
            .join(Task, Task.id == TaskAssignment.task_id)
            .where(
                TaskAssignment.role_code == Role.QC_EXECUTIVE.value,
                TaskAssignment.active.is_(True),
                Task.status == "AUDIO_QC",
                TaskAssignment.user_id.in_(ids),
            )
            .group_by(TaskAssignment.user_id)
        ).all()
    )
    last_given = dict(
        db.execute(
            select(TaskAssignment.user_id, func.max(TaskAssignment.created_at))
            .where(
                TaskAssignment.role_code == Role.QC_EXECUTIVE.value,
                TaskAssignment.user_id.in_(ids),
            )
            .group_by(TaskAssignment.user_id)
        ).all()
    )
    never = datetime.min.replace(tzinfo=UTC)
    chosen = min(
        candidates,
        key=lambda u: (waiting.get(u.id, 0), last_given.get(u.id) or never, u.display_name),
    )
    db.add(
        TaskAssignment(
            task_id=task.id,
            user_id=chosen.id,
            role_code=Role.QC_EXECUTIVE.value,
            assigned_by=None,
            reason="Assigned by the platform: fewest tasks waiting in QC",
        )
    )
    audit.record(
        db,
        action="task.qc_auto_assigned",
        entity_type="task",
        entity_id=task.id,
        project_id=task.project_id,
        actor_id=None,
        after={"qc": str(chosen.id), "waiting_before": waiting.get(chosen.id, 0)},
    )
    return chosen.id


def system_transition(
    db: Session, task: Task, target: str, *, comment: str = "", reason_code: str | None = None
) -> Task:
    """For the platform's own modules (recording, audio QC)."""
    return transition(
        db, task, target, workflow.SYSTEM, actor_id=None, reason_code=reason_code, comment=comment
    )


def makes_own_tasks(principal: Principal, project_id: uuid.UUID) -> bool:
    """A moderator who makes tasks for themself from their own people (D-174), not someone who
    assigns the project's tasks."""
    return not principal.can_in_project(Perm.TASKS_ASSIGN, project_id) and principal.can_in_project(
        Perm.TASKS_CREATE_OWN, project_id
    )


def may_create_own(db: Session, principal: Principal, project_id: uuid.UUID) -> bool:
    """Such a moderator makes tasks only where an admin of the project allowed it on the Team
    tab (D-184); nobody may by default."""
    return makes_own_tasks(principal, project_id) and bool(
        db.scalar(
            select(ProjectMembership.may_create_tasks).where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == principal.user_id,
            )
        )
    )


def _project_participant(
    db: Session,
    project_id: uuid.UUID,
    participant_id: uuid.UUID,
    moderator: uuid.UUID | None = None,
    *,
    approval: bool = False,
) -> Participant:
    """The participant, in the project and not removed; with `moderator`, one of theirs (added
    by them, D-174, or given to them by an admin, D-184): anyone else is not there for them (422
    NOT_YOUR_PARTICIPANT, nothing said of who).
    With `approval` (the project asks an admin to approve a moderator's people, D-177), someone
    still waiting is 422 PARTICIPANT_NOT_APPROVED."""
    participant = db.get(Participant, participant_id)
    link = (
        db.scalar(
            select(ParticipantProjectLink).where(
                ParticipantProjectLink.project_id == project_id,
                ParticipantProjectLink.participant_id == participant_id,
            )
        )
        if participant is not None
        else None
    )
    if moderator is not None and (link is None or link.added_by_moderator_id != moderator):
        raise AppError(
            "Put only your own people on your tasks: those you added or an admin gave you",
            code="NOT_YOUR_PARTICIPANT",
            status_code=422,
        )
    if participant is None or link is None or participant.deleted_at is not None:
        raise AppError(
            "Participant is not in this project", code="PARTICIPANT_NOT_IN_PROJECT", status_code=422
        )
    if approval and link.approved_at is None:
        raise AppError(
            f"{participant.participant_code} is waiting for an admin's approval",
            code="PARTICIPANT_NOT_APPROVED",
            status_code=422,
            details=[{"participant_code": participant.participant_code}],
        )
    return participant


def require_agreed(
    db: Session, project_id: uuid.UUID, people: list[Participant], *, status_code: int
) -> None:
    """A task is made or given to a moderator only for people who agreed to the project's
    consent form (D-129): CONSENT_REQUIRED naming the others. Where the project takes signed
    forms (D-144) anyone may be on a task: the form is photographed when the session starts, and
    calling and recording wait for it (D-175)."""
    project = db.get_one(Project, project_id)
    if consent.takes_uploads(project):
        return
    standing = consent.standings(db, project, [p.id for p in people])
    waiting = [p.participant_code for p in people if not standing[p.id].consented]
    if waiting:
        one = len(waiting) == 1
        raise AppError(
            f"{' and '.join(waiting)} {'has' if one else 'have'} no signed consent form "
            "uploaded in this project yet."
            if consent.takes_uploads(project)
            else f"{' and '.join(waiting)} {'has' if one else 'have'} not agreed to "
            "this project's consent form yet.",
            code="CONSENT_REQUIRED",
            status_code=status_code,
            details=[{"participants": waiting}],
        )


@dataclass(frozen=True)
class TaskInput:
    # None = the project's one recording type (D-153); a project made before D-153 that allows
    # both needs it.
    recording_mode: str | None
    participant_a_id: uuid.UUID
    participant_b_id: uuid.UUID
    priority: str
    due_at: datetime | None


_MODE_WORDS = {"TELEPHONY": "phone calls", "FACE_TO_FACE": "face-to-face conversations"}


def recording_mode_for(project: Project, asked: str | None) -> str:
    """A new task's recording type (D-153): the project's one type when none is asked; a type the
    project does not record is refused (422 MODE_NOT_ALLOWED). A project made before D-153 that
    allows both needs the type (422 MODE_REQUIRED)."""
    only = project.only_mode
    if asked is None:
        if only is None:
            raise AppError(
                "Choose the recording type: this project allows face-to-face and phone calls",
                code="MODE_REQUIRED",
                status_code=422,
            )
        return only
    if only is not None and asked != only:
        raise AppError(
            f"This project records {_MODE_WORDS[only]} only",
            code="MODE_NOT_ALLOWED",
            status_code=422,
        )
    return asked


def create_task(
    db: Session, principal: Principal, project_id: uuid.UUID, data: TaskInput, ip: str | None
) -> Task:
    project = get_manageable(db, principal, project_id, Perm.TASKS_VIEW)
    # A moderator makes tasks from their own people, for themself (D-174; take_own_task).
    own = makes_own_tasks(principal, project.id)
    if not own and not principal.can_in_project(Perm.TASKS_ASSIGN, project.id):
        raise forbidden()
    if own and not may_create_own(db, principal, project.id):
        raise AppError(
            "An admin of this project has not allowed you to create tasks",
            code="CREATING_NOT_ALLOWED",
            status_code=403,
        )
    ensure_accepts_new_work(project)
    mode = recording_mode_for(project, data.recording_mode)
    if data.participant_a_id == data.participant_b_id:
        raise AppError(
            "Participant A and B must be different people", code="SAME_PARTICIPANT", status_code=422
        )
    mine = principal.user_id if own else None
    approval = project.moderator_participants_need_approval
    a = _project_participant(db, project.id, data.participant_a_id, mine, approval=approval)
    b = _project_participant(db, project.id, data.participant_b_id, mine, approval=approval)
    pairing.check_order(project, a, b)
    require_agreed(db, project.id, [a, b], status_code=422)
    # Speaker details, conversations per speaker, each pair once (D-143): counted under a lock
    # held until this task is saved, so two at once cannot both take the last place.
    pairing.lock(db, project.id)
    pairing.check(pairing.tally(db, project, [a.id, b.id]), a, b)
    if mode == "TELEPHONY" and not (a.phone_e164_enc and b.phone_e164_enc):
        raise AppError(
            "Telephony tasks need a phone number for both participants",
            code="PHONE_REQUIRED",
            status_code=422,
        )
    code = f"T{db.scalar(text("SELECT nextval('task_code_seq')")):06d}"
    task = Task(
        id=uuid.uuid4(),
        task_code=code,
        project_id=project.id,
        recording_mode=mode,
        status="DRAFT",
        priority=data.priority,
        due_at=data.due_at,
        participant_a_id=a.id,
        participant_b_id=b.id,
        created_by=principal.user_id,
    )
    db.add(task)
    db.add(
        TaskStatusHistory(
            task_id=task.id, from_status=None, to_status="DRAFT", actor_id=principal.user_id
        )
    )
    audit.record(
        db,
        action="task.created",
        entity_type="task",
        entity_id=task.id,
        project_id=project.id,
        actor_id=principal.user_id,
        ip=ip,
        after={
            "task_code": code,
            "mode": mode,
            "participants": [a.participant_code, b.participant_code],
        },
    )
    db.commit()
    return task


def require_member_with_role(
    db: Session, project_id: uuid.UUID, user_id: uuid.UUID, role: Role
) -> User:
    """The user may take this role on the project's tasks: an active member holding the role.
    422 NOT_PROJECT_MEMBER, or NOT_A_MODERATOR / NOT_A_QC_EXECUTIVE."""
    words = _ROLE_WORDS[role]
    user = db.get(User, user_id)
    is_member = user is not None and db.scalar(
        select(ProjectMembership.id).where(
            ProjectMembership.project_id == project_id, ProjectMembership.user_id == user.id
        )
    )
    if user is None or not is_member:
        raise AppError(
            f"The {words.noun} must be a member of the project",
            code="NOT_PROJECT_MEMBER",
            status_code=422,
        )
    if user.status != "ACTIVE" or role.value not in {r.code for r in user.roles}:
        title = words.noun[0].upper() + words.noun[1:]
        raise AppError(
            f"Choose an active user with the {title} role", code=words.wrong_role, status_code=422
        )
    return user


def replace_assignee(
    db: Session,
    principal: Principal,
    task: Task,
    user: User,
    role: Role,
    reason: str | None,
    ip: str | None,
) -> TaskAssignment | None:
    """Gives the task's `role` to `user`, ending the assignment of whoever held it; replacing
    someone needs a reason. Audited, not committed. Returns the assignment that was ended."""
    words = _ROLE_WORDS[role]
    current = active_assignee(db, task.id, role.value)
    if current is not None and current.user_id == user.id:
        raise AppError(
            f"Already assigned to this {words.noun}", code="ALREADY_ASSIGNED", status_code=409
        )
    reason = (reason or "").strip()
    if current is not None and not reason:
        raise AppError("Give a reason for reassigning", code="REASON_REQUIRED", status_code=422)
    if current is not None:
        current.active = False
        current.ended_at = datetime.now(UTC)
        db.flush()  # the one-active-assignment index must see the old one ended first
    db.add(
        TaskAssignment(
            task_id=task.id,
            user_id=user.id,
            role_code=role.value,
            assigned_by=principal.user_id,
            reason=reason or None,
        )
    )
    audit.record(
        db,
        action=f"{words.audit_prefix}{'reassigned' if current else 'assigned'}",
        entity_type="task",
        entity_id=task.id,
        project_id=task.project_id,
        actor_id=principal.user_id,
        ip=ip,
        before={words.audit_key: str(current.user_id)} if current else None,
        after={words.audit_key: str(user.id), "reason": reason},
    )
    return current


def can_reassign(actor: workflow.Actor, task: Task) -> bool:
    return actor.can_assign and task.status in REASSIGNABLE


# ---------------------------------------------------------------- taking a task back (D-168)

# A task can be taken back while it is with a moderator and nothing is recorded yet.
TAKE_BACK_FROM = frozenset({"ASSIGNED", "IN_PROGRESS"})
_RECORDING_IN_FLIGHT = ("RECORDING", "INTERRUPTED", "UPLOADED", "PROCESSING")
# Every call that may still bring a recording; FETCH_FAILED too: a person retries its download.
_CALL_IN_FLIGHT = ("DIALLING", "WAITING_FOR_RECORDING", "NEEDS_MATCH", "FETCH_FAILED")


def can_take_back(actor: workflow.Actor, task: Task) -> bool:
    return actor.can_assign and task.status in TAKE_BACK_FROM


def _work_in_flight(db: Session, task: Task) -> str | None:
    """Why the task cannot be taken back just now: work on it is under way and would be lost or
    left without an owner."""
    from app.modules.recordings.models import Recording
    from app.modules.telephony.models import Call

    if db.scalar(
        select(Recording.id)
        .where(Recording.task_id == task.id, Recording.state.in_(_RECORDING_IN_FLIGHT))
        .limit(1)
    ):
        return "a recording of this task is unfinished or still being processed"
    if db.scalar(
        select(Call.id).where(Call.task_id == task.id, Call.state.in_(_CALL_IN_FLIGHT)).limit(1)
    ):
        return "a phone call of this task is under way or waiting for its recording"
    return None


def _take_back(
    db: Session,
    task: Task,
    assignment: TaskAssignment,
    *,
    actor_id: uuid.UUID | None,
    comment: str,
    ip: str | None,
    held_hours: int | None = None,
) -> None:
    """Ends the moderator's assignment and puts the task back to DRAFT, where it can be given to
    someone else. The caller holds the task's lock and commits."""
    assignment.active = False
    assignment.ended_at = datetime.now(UTC)
    db.flush()
    workflow.check(
        task.status, "DRAFT", workflow.SYSTEM, held_from=None, reason_code=None, comment=""
    )
    _record_transition(db, task, "DRAFT", actor_id, None, comment, ip)
    audit.record(
        db,
        action="task.moderator_unassigned",
        entity_type="task",
        entity_id=task.id,
        project_id=task.project_id,
        actor_id=actor_id,
        ip=ip,
        before={"moderator": str(assignment.user_id)},
        after={"reason": comment, "automatic": actor_id is None, "held_hours": held_hours},
    )


def unassign_moderator(
    db: Session, principal: Principal, task_id: uuid.UUID, reason: str, ip: str | None
) -> Task:
    """Someone who assigns tasks takes a task back from its moderator (D-168): Assigned or In
    progress, with no recording or call under way. The moderator loses the task at once."""
    task = get_task(db, principal, task_id)
    if not principal.can_in_project(Perm.TASKS_ASSIGN, task.project_id):
        raise forbidden()
    reason = (reason or "").strip()
    if not reason:
        raise AppError(
            "Give a reason for taking the task back", code="REASON_REQUIRED", status_code=422
        )
    try:
        lock_task(db, task)
        assignment = active_assignee(db, task.id, Role.MODERATOR.value)
        if task.status not in TAKE_BACK_FROM or assignment is None:
            raise AppError(
                f"A {task.status} task cannot be taken back", code="TASK_LOCKED", status_code=409
            )
        busy = _work_in_flight(db, task)
        if busy:
            raise AppError(
                f"Not now: {busy}. Finish or discard it first.",
                code="TASK_BUSY",
                status_code=409,
            )
        _take_back(
            db,
            task,
            assignment,
            actor_id=principal.user_id,
            comment=f"Taken back from the moderator: {reason}",
            ip=ip,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return task


def _back_to_work_at(task_id: Any) -> Any:
    """When the task last came back to its moderator's work from On hold (resumed) or Recorded
    (record again): the clock starts again there, as on a new assignment; null when never."""
    return (
        select(func.max(TaskStatusHistory.created_at))
        .where(
            TaskStatusHistory.task_id == task_id,
            TaskStatusHistory.from_status.in_(("ON_HOLD", "RECORDED")),
            TaskStatusHistory.to_status.in_(TAKE_BACK_FROM),
        )
        .scalar_subquery()
    )


def take_back_overdue(db: Session, now: datetime | None = None, limit: int = 200) -> int:
    """Takes back every task left with one moderator longer than its project allows
    (`projects.task_hold_hours`, D-168): Assigned or In progress, in an ACTIVE project, given to
    that moderator (or resumed, or sent back to record again) more than the hours ago, with no
    recording or call under way. Each task is
    locked and looked at again before it is changed, so a start or a reassignment made meanwhile
    wins. Returns how many were taken back; run by the sweep (worker_dispatch.recover)."""
    now = now or datetime.now(UTC)
    # PostgreSQL's GREATEST leaves out a null: the assignment's time when never resumed.
    held_since = func.greatest(TaskAssignment.created_at, _back_to_work_at(Task.id))
    due = db.execute(
        select(Task.id, Project.task_hold_hours)
        .join(Project, Project.id == Task.project_id)
        .join(
            TaskAssignment,
            and_(
                TaskAssignment.task_id == Task.id,
                TaskAssignment.role_code == Role.MODERATOR.value,
                TaskAssignment.active.is_(True),
            ),
        )
        .where(
            Task.status.in_(TAKE_BACK_FROM),
            Project.status == "ACTIVE",
            Project.task_hold_hours.is_not(None),
            held_since < now - func.make_interval(0, 0, 0, 0, Project.task_hold_hours),
        )
        .order_by(held_since)
        .limit(limit)
    ).all()
    taken = 0
    for task_id, hours in due:
        try:
            task = db.get(Task, task_id)
            if task is None or hours is None:
                continue
            lock_task(db, task)
            assignment = active_assignee(db, task.id, Role.MODERATOR.value)
            back = db.scalar(select(_back_to_work_at(task.id))) if assignment else None
            if (
                task.status not in TAKE_BACK_FROM
                or assignment is None
                or max(assignment.created_at, back or assignment.created_at)
                >= now - timedelta(hours=hours)
                or _work_in_flight(db, task)
            ):
                db.rollback()
                continue
            name = (
                display_names(db, [assignment.user_id]).get(assignment.user_id) or "the moderator"
            )
            _take_back(
                db,
                task,
                assignment,
                actor_id=None,
                comment=f"Taken back automatically: with {name} for more than {hours} hours",
                ip=None,
                held_hours=hours,
            )
            db.commit()
            taken += 1
        except Exception:
            db.rollback()
            logger.exception("task_take_back_failed", extra={"task_id": str(task_id)})
    return taken


def assign_moderator(
    db: Session,
    principal: Principal,
    task_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str | None,
    ip: str | None,
) -> Task:
    task = get_task(db, principal, task_id)
    if not principal.can_in_project(Perm.TASKS_ASSIGN, task.project_id):
        raise forbidden()
    return _assign_moderator(db, principal, task, user_id, reason, ip)


def take_own_task(db: Session, principal: Principal, task_id: uuid.UUID, ip: str | None) -> Task:
    """The moderator who made a task from their own people takes it at once (D-174)."""
    task = db.get(Task, task_id)
    if (
        task is None
        or task.created_by != principal.user_id
        or not makes_own_tasks(principal, task.project_id)
    ):
        raise forbidden()
    return _assign_moderator(db, principal, task, principal.user_id, None, ip)


def _assign_moderator(
    db: Session,
    principal: Principal,
    task: Task,
    user_id: uuid.UUID,
    reason: str | None,
    ip: str | None,
) -> Task:
    try:
        # Locked and read again (TASK-005): a cancel or a start made meanwhile is seen here.
        lock_task(db, task)
        if task.status not in REASSIGNABLE:
            raise AppError(
                f"A {task.status} task cannot be reassigned", code="TASK_LOCKED", status_code=409
            )
        people = [
            db.get_one(Participant, pid) for pid in (task.participant_a_id, task.participant_b_id)
        ]
        require_agreed(db, task.project_id, people, status_code=409)
        user = require_member_with_role(db, task.project_id, user_id, Role.MODERATOR)
        qc = active_assignee(db, task.id, Role.QC_EXECUTIVE.value)
        if qc is not None and qc.user_id == user.id:
            # The QC Executive of a task cannot also record it, whichever was assigned first
            # (D-088).
            raise AppError(
                "The person who checks a session cannot record it",
                code="SAME_PERSON",
                status_code=422,
            )
        replace_assignee(db, principal, task, user, Role.MODERATOR, reason, ip)
        if task.status == "DRAFT":
            workflow.check(
                task.status,
                "ASSIGNED",
                workflow.SYSTEM,
                held_from=None,
                reason_code=None,
                comment="",
            )
            _record_transition(
                db, task, "ASSIGNED", principal.user_id, None, "Moderator assigned", ip
            )
        elif task.status == "ON_HOLD" and task.held_from == "DRAFT":
            # Put on hold before anyone was assigned (TASK-07): it now has a moderator, so
            # resuming brings it back as Assigned, where the moderator can start it.
            task.held_from = "ASSIGNED"
        db.commit()
    except Exception:
        db.rollback()
        raise
    return task


# Statuses with a recording made: consent missing there stops the recording's approval.
_RECORDED = frozenset({"RECORDED", "AUDIO_QC", "CONSENT_FIX", "SQC_REVIEW"})


def consent_missing_error(missing: list[str], *, approving: bool = False) -> AppError:
    who = f"Participant {' and '.join(missing)} {'has' if len(missing) == 1 else 'have'}"
    return AppError(
        f"{who} no consent that counts in this project now. The recording is passed or approved "
        "only once both have agreed."
        if approving
        else f"{who} not agreed on the consent form yet. Calling and recording wait until both "
        "have agreed.",
        code="CONSENT_MISSING",
        status_code=409,
        details=[{"missing": missing}],
    )


def address_proof_error(missing: list[str]) -> AppError:
    one = len(missing) == 1
    return AppError(
        f"Participant {' and '.join(missing)} {'has' if one else 'have'} no address proof on "
        "file yet. Take a photo of it on the task page first.",
        code="ADDRESS_PROOF_MISSING",
        status_code=409,
        details=[{"missing": missing}],
    )


def require_address_proof(db: Session, task: Task) -> None:
    """D-175: in a project that takes signed forms, calling and recording also wait for both
    people's address proof (409 ADDRESS_PROOF_MISSING)."""
    missing = consent.address_proof_missing(db, task)
    if missing:
        raise address_proof_error(missing)


def require_consent(db: Session, task: Task) -> None:
    """Recording needs consent from both participants first (D-119), and so does passing or
    approving the recording (SECB-03): a project switched from signed forms to online consent
    while the task was in QC can leave a person with no consent that counts."""
    missing = consent.missing(consent.for_task(db, task))
    if missing:
        raise consent_missing_error(missing, approving=task.status in _RECORDED)


def add_comment(
    db: Session, principal: Principal, task_id: uuid.UUID, body: str, ip: str | None
) -> TaskComment:
    task = get_task(db, principal, task_id)
    comment = TaskComment(task_id=task.id, author_id=principal.user_id, body=body.strip())
    db.add(comment)
    audit.record(
        db,
        action="task.commented",
        entity_type="task",
        entity_id=task.id,
        project_id=task.project_id,
        actor_id=principal.user_id,
        ip=ip,
    )
    db.commit()
    return comment


def work_on(db: Session, task: Task) -> list[str]:
    """What has happened on the task that keeps it for the record (D-115), in one query: a
    recording, a phone call, consent noted on it, an audio check. Empty: it may be deleted."""
    from app.modules.audio_qc.models import AudioQcResult
    from app.modules.recordings.models import Recording
    from app.modules.telephony.models import Call

    work = [
        ("a recording", exists().where(Recording.task_id == task.id)),
        ("a phone call", exists().where(Call.task_id == task.id)),
        ("consent noted", exists().where(ConsentRecord.task_id == task.id)),
        ("an audio check", exists().where(AudioQcResult.task_id == task.id)),
    ]
    found = db.execute(select(*(there for _, there in work))).one()
    return [what for (what, _), there in zip(work, found, strict=True) if there]


def can_delete(db: Session, actor: workflow.Actor, task: Task) -> bool:
    """The task page offers Delete (FEW-12): to people who assign tasks, on a Draft, Assigned or
    Cancelled task with nothing on it. The work is only looked up when the rest holds."""
    return actor.can_assign and task.status in DELETABLE and not work_on(db, task)


def delete_task(
    db: Session, principal: Principal, task_id: uuid.UUID, reason: str, ip: str | None
) -> str:
    """Removes a task made by mistake (D-115): only by people who assign tasks, and only while
    nothing has happened on it: no recording, no phone call, no consent noted, no QC result. A
    task with work on it is cancelled instead, so its history stays. Returns the task code."""
    task = get_task(db, principal, task_id)
    if not principal.can_in_project(Perm.TASKS_ASSIGN, task.project_id):
        raise forbidden()
    if not reason.strip():
        raise AppError("Say why the task is deleted", code="REASON_REQUIRED", status_code=422)
    found = work_on(db, task)
    if found:
        raise AppError(
            f"This task already has {' and '.join(found)}, so it is kept for the record."
            + ("" if task.status == "CANCELLED" else " Cancel it instead."),
            code="TASK_HAS_WORK",
            status_code=409,
        )
    code = task.task_code
    for model in (TaskComment, TaskStatusHistory, TaskAssignment):
        db.query(model).filter(model.task_id == task.id).delete(synchronize_session=False)
    db.delete(task)
    audit.record(
        db,
        action="task.deleted",
        entity_type="task",
        entity_id=task_id,
        project_id=task.project_id,
        actor_id=principal.user_id,
        ip=ip,
        before={"task_code": code, "status": task.status, "mode": task.recording_mode},
        after={"reason": reason.strip()},
    )
    db.commit()
    return code


@dataclass(frozen=True)
class TimelineEntry:
    at: datetime
    kind: str
    actor: str | None
    text: str
    # Status changes only: the change itself, so a page need not read it back out of `text`.
    from_status: str | None = None
    to_status: str | None = None
    reason_code: str | None = None
    comment: str | None = None


def timeline(db: Session, principal: Principal, task_id: uuid.UUID) -> list[TimelineEntry]:
    task = get_task(db, principal, task_id)
    history = db.scalars(
        select(TaskStatusHistory).where(TaskStatusHistory.task_id == task.id)
    ).all()
    assignments = db.scalars(select(TaskAssignment).where(TaskAssignment.task_id == task.id)).all()
    comments = db.scalars(select(TaskComment).where(TaskComment.task_id == task.id)).all()
    # Names of the people this task's history mentions, not of every account (O5).
    people = {h.actor_id for h in history} | {c.author_id for c in comments}
    people |= {a.user_id for a in assignments} | {a.assigned_by for a in assignments}
    names = display_names(db, people)
    entries: list[TimelineEntry] = []
    for h in history:
        label = f"{h.from_status or 'created'} -> {h.to_status}"
        extra = " ".join(x for x in (h.reason_code or "", h.comment) if x)
        entries.append(
            TimelineEntry(
                h.created_at,
                "status",
                names.get(h.actor_id) if h.actor_id else "Platform",
                f"{label} {extra}".strip(),
                from_status=h.from_status,
                to_status=h.to_status,
                reason_code=h.reason_code,
                comment=h.comment,
            )
        )
    for a in assignments:
        reason = f" ({a.reason})" if a.reason else ""
        entries.append(
            TimelineEntry(
                a.created_at,
                "assignment",
                names.get(a.assigned_by) if a.assigned_by else None,
                f"{_role_noun(a.role_code)} assigned: {names.get(a.user_id, a.user_id)}{reason}",
            )
        )
    for c in comments:
        entries.append(TimelineEntry(c.created_at, "comment", names.get(c.author_id), c.body))
    return sorted(entries, key=lambda e: e.at)
