"""QC takes at least the recording's length (D-206).

Where `projects.qc_takes_recording_length` is on, the person deciding a task's QC sends their
decision (Pass, Reject or Send back for consent) only once the recording's length has passed since
they first opened that recording's QC checklist: a 10-minute recording waits 10 minutes. The time is
kept per recording and person (`audio_qc_starts`): the same recording sent back for its consent
form and returned keeps its time, a new recording or another QC Executive starts again. The length
is the automatic check's (`duration_ms`); a recording whose length could not be measured has no
wait. Only openings while the project asks it count; a Super Admin viewing as the QC Executive
(D-100) starts nothing.
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.audio_qc.models import AudioQcStart
from app.modules.projects.models import Project


def note_opened(
    db: Session,
    task_id: uuid.UUID,
    recording_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    now: datetime | None = None,
) -> None:
    """Keeps when this person first opened this recording; a later opening changes nothing. Two
    openings at once both succeed and keep the first."""
    db.execute(
        insert(AudioQcStart)
        .values(
            id=uuid.uuid4(),
            task_id=task_id,
            recording_id=recording_id,
            reviewer_id=reviewer_id,
            started_at=now or datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=["recording_id", "reviewer_id"])
    )


def _started(db: Session, recording_id: uuid.UUID, reviewer_id: uuid.UUID) -> datetime | None:
    return db.scalar(
        select(AudioQcStart.started_at).where(
            AudioQcStart.recording_id == recording_id, AudioQcStart.reviewer_id == reviewer_id
        )
    )


def wait_ms(
    db: Session,
    project: Project,
    recording_id: uuid.UUID,
    length_ms: int | None,
    reviewer_id: uuid.UUID,
    now: datetime | None = None,
) -> int | None:
    """How long this person still waits before deciding, in ms (0: they may decide now); None
    where the project does not ask it or the length is not known. Not opened yet: the whole
    length."""
    if not project.qc_takes_recording_length or not length_ms or length_ms <= 0:
        return None
    started = _started(db, recording_id, reviewer_id)
    if started is None:
        return length_ms
    passed = ((now or datetime.now(UTC)) - started).total_seconds() * 1000
    return max(0, math.ceil(length_ms - passed))


def seconds(ms: int) -> int:
    """Whole seconds, rounded up: a wait of 0.2 s is 1 s, never 0."""
    return math.ceil(ms / 1000)


def say(ms: int) -> str:
    """'10 min 12 s', '45 s', '2 min'."""
    total = seconds(ms)
    minutes, secs = divmod(total, 60)
    if minutes and secs:
        return f"{minutes} min {secs} s"
    return f"{minutes} min" if minutes else f"{secs} s"


def require_listened(
    db: Session,
    project: Project,
    recording_id: uuid.UUID,
    length_ms: int | None,
    reviewer_id: uuid.UUID,
) -> None:
    """409 QC_TOO_SOON while this person still waits (D-206), saying how long; or, when they never
    opened the recording's checklist, that the time starts there."""
    left = wait_ms(db, project, recording_id, length_ms, reviewer_id)
    if not left or length_ms is None:
        return
    rule = f"QC takes at least as long as the recording ({say(length_ms)})."
    opened = _started(db, recording_id, reviewer_id) is not None
    raise AppError(
        f"{rule} You can send your decision in {say(left)}."
        if opened
        else f"{rule} Open the task's QC checklist first: the time counts from then.",
        code="QC_TOO_SOON",
        status_code=409,
        details=[{"length_seconds": seconds(length_ms), "wait_seconds": seconds(left)}],
    )
