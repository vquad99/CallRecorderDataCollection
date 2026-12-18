"""Speaking time per speaker (D-213, the client 2026-12-18): at most N minutes in a project,
each conversation counting half the length of its current recording for each of its two
speakers; checked when a task is made and before its recording or call starts. The project
option, the task form's figures and the progress tab's count.

Requirements: TASK-001, PROJ-001, PROJ-011, PART-016
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.core.errors import AppError
from app.modules.audit.models import AuditLog
from app.modules.tasks import pairing
from app.modules.tasks.models import Task
from tests.conftest import (
    Api,
    make_participant,
    make_project,
    make_user,
    recorded_task,
    set_status,
)

pytestmark = pytest.mark.db


@pytest.fixture
def world(db: Any, new_api: Any) -> dict[str, Any]:
    project = make_project(db, "TALK", max_speaking_minutes_per_speaker=30)
    # No limit on conversations: an UPDATE stores it (an INSERT of None takes the column's 3).
    project.max_conversations_per_speaker = None
    db.commit()
    make_user(db, "root@example.org", ["SUPER_ADMIN"])
    make_user(db, "pa@example.org", ["PROJECT_ADMIN"], projects=[project])
    pa: Api = new_api()
    assert pa.login("pa@example.org").status_code == 200
    root: Api = new_api()
    assert root.login("root@example.org").status_code == 200
    people = {name: make_participant(pa, project.id, name) for name in "ABCDEF"}
    return {"db": db, "pa": pa, "root": root, "project": project, **people}


def _id(world: dict[str, Any], name: str) -> uuid.UUID:
    return uuid.UUID(world[name]["id"])


def _code(world: dict[str, Any], name: str) -> str:
    code: str = world[name]["participant_code"]
    return code


def _talk(world: dict[str, Any], a: str, b: str, minutes: float, status: str = "APPROVED") -> Any:
    """A conversation of A and B recorded `minutes` long."""
    return recorded_task(
        world["db"], world["project"].id, _id(world, a), _id(world, b), minutes, status
    )


def _task(world: dict[str, Any], a: str, b: str) -> Any:
    return world["pa"].post(
        "/api/v1/tasks",
        json={
            "project_id": str(world["project"].id),
            "recording_mode": "FACE_TO_FACE",
            "participant_a_id": world[a]["id"],
            "participant_b_id": world[b]["id"],
        },
    )


def _error(response: Any) -> tuple[int, str, str]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["message"]


def test_the_clients_example_30_minutes_and_no_new_task(world: dict[str, Any], db: Any) -> None:
    # The client's table: A with B 10 minutes, with C 20, with D 30: (10 + 20 + 30) / 2 = 30.
    _talk(world, "A", "B", 10)
    _talk(world, "A", "C", 20)
    last = _talk(world, "A", "D", 30)
    a = _code(world, "A")
    assert _error(_task(world, "A", "E")) == (
        409,
        "SPEAKER_TIME_REACHED",
        f"Participant {a} already has 30 minutes of speaking time in this project, the most for "
        "one speaker (so far: 30:00).",
    )
    refused = _task(world, "E", "A")  # as Speaker 2 too
    assert refused.json()["error"]["details"] == [{"participants": [a], "limit_minutes": 30}]
    # B (5 minutes), C (10) and D (15) may still talk.
    assert _task(world, "B", "E").status_code == 201
    # A rejected or cancelled conversation frees its time.
    set_status(db, last, "REJECTED")
    assert _task(world, "A", "F").status_code == 201  # A: 15 minutes
    # Both over: both named, each with their time.
    _talk(world, "E", "F", 62)
    e, f = _code(world, "E"), _code(world, "F")
    assert _error(_task(world, "E", "F"))[2] == (
        f"Participants {e} and {f} already have 30 minutes of speaking time in this project, "
        f"the most for one speaker (so far: {e} 31:00 and {f} 31:00)."
    )


def test_just_under_the_limit_may_take_one_more(world: dict[str, Any]) -> None:
    _talk(world, "A", "B", 59.9)  # 29:57 each
    assert _task(world, "A", "C").status_code == 201
    # A task not recorded yet adds nothing.
    assert _task(world, "A", "D").status_code == 201


def test_a_task_made_before_is_not_recorded_once_a_speaker_has_the_time(
    world: dict[str, Any], db: Any
) -> None:
    """Tasks may be made long before they are recorded: the recording or call checks again."""
    made = _task(world, "A", "B").json()
    task = db.get(Task, uuid.UUID(made["id"]))
    pairing.check_time(db, task)  # nothing spoken yet
    _talk(world, "A", "C", 60)
    with pytest.raises(AppError) as refused:
        pairing.check_time(db, task)
    assert refused.value.code == "SPEAKER_TIME_REACHED"
    assert refused.value.message.endswith(
        "(so far: 30:00). This task cannot be recorded: cancel it, or pair someone else."
    )
    # Recorded again, a task's own earlier recording is replaced: it does not count against it.
    again = db.get(Task, _talk(world, "D", "E", 60, status="IN_PROGRESS"))
    pairing.check_time(db, again)
    # A project without the limit asks nothing.
    world["project"].max_speaking_minutes_per_speaker = None
    db.commit()
    pairing.check_time(db, task)


def _rules(world: dict[str, Any], **rules: Any) -> Any:
    root: Api = world["root"]
    pid = world["project"].id
    project = root.get(f"/api/v1/projects/{pid}").json()
    body = {
        key: project[key]
        for key in (
            "name",
            "allows_telephony",
            "allows_face_to_face",
            "max_conversations_per_speaker",
            "unique_pairs",
        )
    }
    return root.patch(f"/api/v1/projects/{pid}", json={**body, **rules})


def test_the_project_option(world: dict[str, Any], db: Any) -> None:
    """A new project gets 30 minutes; 0 means no limit; left out, the project keeps its own."""
    new = (
        world["root"]
        .post(
            "/api/v1/projects",
            json={"name": "New", "allows_telephony": False, "allows_face_to_face": True},
        )
        .json()
    )
    assert new["max_speaking_minutes_per_speaker"] == 30
    assert (
        _rules(world, max_speaking_minutes_per_speaker=45).json()[
            "max_speaking_minutes_per_speaker"
        ]
        == 45
    )
    assert _rules(world).json()["max_speaking_minutes_per_speaker"] == 45  # kept
    assert (
        _rules(world, max_speaking_minutes_per_speaker=0).json()["max_speaking_minutes_per_speaker"]
        is None
    )
    assert _rules(world).json()["max_speaking_minutes_per_speaker"] is None  # kept
    for wrong in (-1, 6001, "long"):
        assert _rules(world, max_speaking_minutes_per_speaker=wrong).status_code == 422, wrong
    _rules(world, max_speaking_minutes_per_speaker=20)
    entry = db.scalars(
        select(AuditLog)
        .where(AuditLog.action == "project.updated")
        .order_by(AuditLog.created_at.desc())
        .limit(1)
    ).one()
    assert '"max_speaking_minutes_per_speaker": 20' in (entry.after_summary or "")


def test_the_task_form_and_the_progress_tab_see_it(world: dict[str, Any]) -> None:
    _talk(world, "A", "B", 60)  # A and B: 30 minutes each
    _talk(world, "C", "D", 7.5)  # 3:45 each
    pid = world["project"].id
    pa: Api = world["pa"]
    listed = {
        p["display_label"]: p["pairing"]["speaking_seconds"]
        for p in pa.get(f"/api/v1/projects/{pid}/participants").json()["items"]
    }
    assert listed == {"A": 1800, "B": 1800, "C": 225, "D": 225, "E": 0, "F": 0}
    speakers = pa.get(f"/api/v1/projects/{pid}/progress").json()["speakers"]
    assert (speakers["time_limit"], speakers["at_time_limit"]) == (30, 2)
    _rules(world, max_speaking_minutes_per_speaker=0)
    speakers = pa.get(f"/api/v1/projects/{pid}/progress").json()["speakers"]
    assert (speakers["time_limit"], speakers["at_time_limit"]) == (None, None)
    item = pa.get(f"/api/v1/projects/{pid}/participants").json()["items"][0]
    assert item["pairing"]["speaking_seconds"] is None
