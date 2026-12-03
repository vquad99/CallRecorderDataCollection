"""The one place that decides which task status changes are allowed, and by whom.

Requirements: TASK-002..004, TASK-009.

Kinds of actor:
- "assign": a user holding tasks.assign in the task's project (Project Admin, Super Admin)
- "moderator": the task's active moderator assignee
- "moderator_or_assign": either of the two (a consent form put right goes back to QC, D-146)
- "sqc": a user holding sqc.review in the task's project (the SQC, D-178)
- "system": only the platform's own modules (recording, audio QC); never reachable through the
  generic transition API, so a status cannot be faked by hand.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.errors import AppError, forbidden

TERMINAL = frozenset({"APPROVED", "REJECTED", "CANCELLED"})

# Exception states need a reason code from a fixed list; OTHER also needs a comment.
REASONS: dict[str, frozenset[str]] = {
    "ON_HOLD": frozenset(
        {"WAITING_FOR_PARTICIPANT", "TECHNICAL_PROBLEM", "CLIENT_REQUEST", "OTHER"}
    ),
    "CANCELLED": frozenset(
        {"PARTICIPANT_UNAVAILABLE", "CONSENT_REFUSED", "DUPLICATE_TASK", "CLIENT_REQUEST", "OTHER"}
    ),
    "REJECTED": frozenset({"AUDIO_QUALITY", "CONSENT_PROBLEM", "WRONG_SPEAKERS", "OTHER"}),
}

_T: dict[str, dict[str, str]] = {
    "DRAFT": {"ASSIGNED": "system", "ON_HOLD": "assign", "CANCELLED": "assign"},
    # Back to DRAFT (D-168): the task is taken back from its moderator, by someone who assigns
    # tasks or by the platform after the project's hours (tasks/service.take_back): never by a
    # plain status change.
    "ASSIGNED": {
        "IN_PROGRESS": "moderator",
        "ON_HOLD": "assign",
        "CANCELLED": "assign",
        "DRAFT": "system",
    },
    "IN_PROGRESS": {
        "RECORDED": "system",
        "ON_HOLD": "assign",
        "CANCELLED": "assign",
        "DRAFT": "system",
    },
    # D-092: the moderator listens first and sends the recording on, or records it again.
    "RECORDED": {"AUDIO_QC": "moderator", "IN_PROGRESS": "moderator", "CANCELLED": "assign"},
    # A pass at audio QC approves the task, or, for the project's random share, waits for the SQC
    # (D-178: the SQC check replaced the admin review of D-092 and D-138); a reject is the QC
    # Executive's decision (D-062: no manual transcription). D-118: no "return to record again"
    # from QC or the SQC, only reject; tasks returned before went back to Assigned (0026).
    # D-146: the audio is fine but a signed consent form is not: QC sends the task to CONSENT_FIX,
    # and once a new form is uploaded its moderator (or a project admin) sends the same recording
    # back to QC (audio_qc/service.send_back_to_qc checks the forms were replaced).
    "AUDIO_QC": {
        "SQC_REVIEW": "system",
        "APPROVED": "system",
        "REJECTED": "system",
        "CONSENT_FIX": "system",
    },
    "CONSENT_FIX": {"AUDIO_QC": "moderator_or_assign", "CANCELLED": "assign"},
    "SQC_REVIEW": {"APPROVED": "sqc", "REJECTED": "sqc"},
    "ON_HOLD": {"CANCELLED": "assign"},  # resuming to the held status is handled below
}

FORWARD_PATH = (
    "DRAFT",
    "ASSIGNED",
    "IN_PROGRESS",
    "RECORDED",
    "AUDIO_QC",
    "SQC_REVIEW",
    "APPROVED",
)


@dataclass(frozen=True)
class Actor:
    system: bool = False
    can_assign: bool = False
    is_moderator: bool = False
    can_sqc: bool = False


SYSTEM = Actor(system=True)


def required_kind(current: str, target: str, held_from: str | None) -> str | None:
    if current == "ON_HOLD" and target == held_from:
        return "assign"
    return _T.get(current, {}).get(target)


def _may(kind: str, actor: Actor) -> bool:
    """A person (not the platform) may make a move of this kind."""
    return (
        (kind == "assign" and actor.can_assign)
        or (kind == "moderator" and actor.is_moderator)
        or (kind == "moderator_or_assign" and (actor.can_assign or actor.is_moderator))
        or (kind == "sqc" and actor.can_sqc)
    )


def check(
    current: str,
    target: str,
    actor: Actor,
    *,
    held_from: str | None,
    reason_code: str | None,
    comment: str,
) -> None:
    kind = required_kind(current, target, held_from)
    if kind is None:
        raise AppError(
            f"A task cannot move from {current} to {target}",
            code="INVALID_TRANSITION",
            status_code=409,
        )
    if kind == "system" and not actor.system:
        raise AppError(
            f"{target} is set automatically by the platform, not by hand",
            code="INVALID_TRANSITION",
            status_code=409,
        )
    if not actor.system and not _may(kind, actor):
        raise forbidden()
    if target in REASONS:
        if reason_code not in REASONS[target]:
            raise AppError(
                f"Choose a reason: {', '.join(sorted(REASONS[target]))}",
                code="REASON_REQUIRED",
                status_code=422,
            )
        if reason_code == "OTHER" and not comment.strip():
            raise AppError(
                "Explain the reason in the comment", code="COMMENT_REQUIRED", status_code=422
            )


def user_options(current: str, held_from: str | None, actor: Actor) -> list[str]:
    """Statuses this user may move the task to now (drives the UI; the server re-checks)."""
    options = []
    targets = dict(_T.get(current, {}))
    if current == "ON_HOLD" and held_from:
        targets[held_from] = "assign"
    for target, kind in targets.items():
        if _may(kind, actor):
            options.append(target)
    return sorted(options)
