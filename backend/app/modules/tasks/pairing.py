"""Who may be paired in a new task (D-143), per project:

- both speakers have the speaker details the project needs (participants/speakers.py, D-145);
- both are within the project's speaker ages (D-145);
- each speaker has at most `projects.max_conversations_per_speaker` conversations in the project
  (empty = no limit);
- each speaker has less than `projects.max_speaking_minutes_per_speaker` minutes of speaking time
  in the project (D-213, empty = no limit): half the length of the current recording of each of
  their tasks that counts, so 10 + 20 + 30 minutes with three others is 30 minutes. A task not
  recorded yet adds nothing, so it is checked again when its recording or call starts
  (`check_time`): tasks may be made long before;
- with `projects.unique_pairs`, the same two people (either way round) never share a second task;
- with `projects.speakers_in_id_order`, participant A (Speaker 1) has the lower speaker ID (D-206,
  `check_order`): the person refused is told to swap the two.

A conversation counts while its task is not CANCELLED or REJECTED: a cancelled or rejected task
frees its place. A deleted task is gone (D-115) and counts for nothing. The rules apply to new
tasks only; tasks made before stay as they are.

create_task checks them (the single form and every file row go through it), inside a lock per
project so two tasks made at the same moment cannot both take the last place. The file check
counts the rows before it too (`Tally.add`), so a file cannot pair the same people twice.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass, field

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.participants import speakers
from app.modules.participants.models import Participant
from app.modules.projects import delivery
from app.modules.projects.models import Project
from app.modules.recordings.models import current_recordings, final_length_subquery
from app.modules.tasks.models import Task

NOT_COUNTED = ("CANCELLED", "REJECTED")


@dataclass
class Tally:
    """The project's rules and the conversations that count against them."""

    project: Project
    conversations: dict[uuid.UUID, int] = field(default_factory=dict)
    # Each pair that shares a counted task, with that task's code.
    pairs: dict[frozenset[uuid.UUID], str] = field(default_factory=dict)
    # Each speaker's speaking time in ms (D-213); only counted where the project limits it.
    spoken_ms: dict[uuid.UUID, int] = field(default_factory=dict)

    @property
    def limit(self) -> int | None:
        return self.project.max_conversations_per_speaker

    @property
    def minutes(self) -> int | None:
        return self.project.max_speaking_minutes_per_speaker

    def add(self, a: uuid.UUID, b: uuid.UUID, task_code: str) -> None:
        for pid in (a, b):
            self.conversations[pid] = self.conversations.get(pid, 0) + 1
        self.pairs.setdefault(frozenset((a, b)), task_code)

    def partners(self, pid: uuid.UUID) -> list[uuid.UUID]:
        """The people this participant already has a counted conversation with."""
        return sorted(
            (other for pair in self.pairs if pid in pair for other in pair - {pid}), key=str
        )


def lock(db: Session, project_id: uuid.UUID) -> None:
    """One new task at a time per project, until the transaction ends."""
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"task-pairs:{project_id}"}
    )


def tally(
    db: Session, project: Project, participant_ids: Collection[uuid.UUID] | None = None
) -> Tally:
    """The counted conversations of the project, of these participants only when given."""
    result = Tally(project)
    query = select(Task.task_code, Task.participant_a_id, Task.participant_b_id).where(
        Task.project_id == project.id, Task.status.not_in(NOT_COUNTED)
    )
    if participant_ids is not None:
        ids = list(participant_ids)
        if not ids:
            return result
        query = query.where(or_(Task.participant_a_id.in_(ids), Task.participant_b_id.in_(ids)))
    for code, a, b in db.execute(query.order_by(Task.created_at)).all():
        result.add(a, b, code)
    if project.max_speaking_minutes_per_speaker is not None:
        result.spoken_ms = spoken_ms(db, project.id, participant_ids)
    return result


def spoken_ms(
    db: Session,
    project_id: uuid.UUID,
    participant_ids: Collection[uuid.UUID] | None = None,
    leave_out: uuid.UUID | None = None,
) -> dict[uuid.UUID, int]:
    """Each speaker's speaking time in the project, in ms (D-213): half the length of the current
    recording of each of their tasks that counts (not cancelled or rejected); a task with no
    finished recording adds nothing. Of these participants only when given; `leave_out`: a task
    not counted (the one about to be recorded again replaces its own recording)."""
    tasks = select(Task.id).where(Task.project_id == project_id, Task.status.not_in(NOT_COUNTED))
    if participant_ids is not None:
        ids = list(participant_ids)
        if not ids:
            return {}
        tasks = tasks.where(or_(Task.participant_a_id.in_(ids), Task.participant_b_id.in_(ids)))
    if leave_out is not None:
        tasks = tasks.where(Task.id != leave_out)
    current = current_recordings(tasks)
    length = final_length_subquery(tasks)
    total: dict[uuid.UUID, int] = {}
    for a, b, ms in db.execute(
        select(Task.participant_a_id, Task.participant_b_id, length.c.ms)
        .join(current, current.c.task_id == Task.id)
        .join(length, length.c.recording_id == current.c.recording_id)
    ).all():
        for pid in (a, b):
            total[pid] = total.get(pid, 0) + int(ms or 0)
    return {pid: ms // 2 for pid, ms in total.items()}


def _clock(ms: int) -> str:
    seconds = ms // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def time_reached(minutes: int, full: list[tuple[str, int]], then: str = "") -> AppError:
    """409 SPEAKER_TIME_REACHED for these (participant code, speaking ms), naming each one's
    time; `then` says what to do."""
    codes = [code for code, _ in full]
    if len(full) == 1:
        spoken = _clock(full[0][1])
    else:
        spoken = " and ".join(f"{code} {_clock(ms)}" for code, ms in full)
    each = "minute" if minutes == 1 else "minutes"
    return AppError(
        f"{_people(codes)} already {'has' if len(codes) == 1 else 'have'} {minutes} {each} of "
        f"speaking time in this project, the most for one speaker (so far: {spoken}).{then}",
        code="SPEAKER_TIME_REACHED",
        status_code=409,
        details=[{"participants": codes, "limit_minutes": minutes}],
    )


def check_time(db: Session, task: Task) -> None:
    """409 SPEAKER_TIME_REACHED when a speaker of `task` already has the project's most speaking
    time in their other tasks (D-213): before its recording or call starts, as the task may have
    been made before they reached it. Its own earlier recording is replaced, so not counted."""
    project = db.get_one(Project, task.project_id)
    minutes = project.max_speaking_minutes_per_speaker
    if minutes is None:
        return
    sides = (task.participant_a_id, task.participant_b_id)
    spoken = spoken_ms(db, project.id, sides, leave_out=task.id)
    full = [
        (db.get_one(Participant, pid).participant_code, spoken[pid])
        for pid in sides
        if spoken.get(pid, 0) >= minutes * 60_000
    ]
    if full:
        raise time_reached(
            minutes, full, " This task cannot be recorded: cancel it, or pair someone else."
        )


def _people(codes: list[str]) -> str:
    return f"{'Participant' if len(codes) == 1 else 'Participants'} {' and '.join(codes)}"


def check(t: Tally, a: Participant, b: Participant) -> None:
    """422 SPEAKER_DETAILS_MISSING, 422 SPEAKER_AGE_OUT_OF_RANGE, 409 SPEAKER_LIMIT_REACHED,
    409 SPEAKER_TIME_REACHED (D-213) or 409 PAIR_ALREADY_USED, in that order, naming the
    people; nothing when A and B may be paired."""
    incomplete = [p.participant_code for p in (a, b) if not speakers.complete(p, t.project)]
    if incomplete:
        raise AppError(
            f"{_people(incomplete)} {'has' if len(incomplete) == 1 else 'have'} no complete "
            "speaker details yet: add them with Edit.",
            code="SPEAKER_DETAILS_MISSING",
            status_code=422,
            details=[{"participants": incomplete}],
        )
    speakers.check_ages(t.project, (a, b))
    limit = t.limit
    if limit is not None:
        full = [p.participant_code for p in (a, b) if t.conversations.get(p.id, 0) >= limit]
        if full:
            each = "conversation" if limit == 1 else "conversations"
            raise AppError(
                f"{_people(full)} already {'has' if len(full) == 1 else 'have'} {limit} "
                f"{each} in this project, the most for one speaker.",
                code="SPEAKER_LIMIT_REACHED",
                status_code=409,
                details=[{"participants": full, "limit": limit}],
            )
    minutes = t.minutes
    if minutes is not None:
        over = [
            (p.participant_code, t.spoken_ms.get(p.id, 0))
            for p in (a, b)
            if t.spoken_ms.get(p.id, 0) >= minutes * 60_000
        ]
        if over:
            raise time_reached(minutes, over)
    used = t.pairs.get(frozenset((a.id, b.id))) if t.project.unique_pairs else None
    if used is not None:
        raise AppError(
            f"{a.participant_code} and {b.participant_code} already have a conversation together "
            f"in this project ({used}): each pair of speakers only once.",
            code="PAIR_ALREADY_USED",
            status_code=409,
            details=[{"participants": [a.participant_code, b.participant_code], "task": used}],
        )


def check_order(project: Project, a: Participant, b: Participant) -> None:
    """422 SPEAKER_ORDER where the project asks it (D-206) and participant A (Speaker 1) has the
    higher speaker ID: the two are to be swapped, so Speaker 1 has the lower one (102 and 105:
    Speaker 1 102, Speaker 2 105). Speaker IDs follow the participant codes' numbers, whatever
    the project's ID style."""
    if not project.speakers_in_id_order:
        return
    if delivery.code_number(a.participant_code) < delivery.code_number(b.participant_code):
        return

    def named(p: Participant) -> str:
        shown = delivery.speaker_id(p.participant_code, project.speaker_id_style)
        code = p.participant_code
        return code if shown == code else f"{code} (speaker ID {shown})"

    raise AppError(
        "Speaker 1 must have the lower speaker ID. Swap them: "
        f"{named(b)} as participant A (Speaker 1), {named(a)} as participant B (Speaker 2).",
        code="SPEAKER_ORDER",
        status_code=422,
        details=[{"participants": [a.participant_code, b.participant_code]}],
    )
