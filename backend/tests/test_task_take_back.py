"""A task is taken back from its moderator, by hand or after the project's hours (D-168).

Requirements: TASK-004, TASK-005, TASK-006, TASK-008, PROJ-008

Owner (2026-12-02): "if a person keep a task with him for more than 48 hours it deallocate
automatically or admin can deallocate any task manually". The hours are a project rule (empty =
never; projects made before the rule stay empty), and the take-back never interrupts a recording
or a call under way.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text

from app.modules.audit.models import AuditLog
from app.modules.projects.models import Project
from app.modules.recordings.models import Recording
from app.modules.tasks import service
from app.modules.tasks.models import Task, TaskStatusHistory
from app.modules.telephony.models import CALL_STATES
from tests import test_tasks
from tests.conftest import Api, make_project, make_user, set_status
from tests.test_projects import NEW_PROJECT

pytestmark = pytest.mark.db

world = test_tasks.world


def _assigned(w: dict[str, Any], moderator: str = "mod_user") -> str:
    tid: str = test_tasks._create(w).json()["id"]
    done = w["pa"].post(f"/api/v1/tasks/{tid}/assign", json={"user_id": str(w[moderator].id)})
    assert done.json()["status"] == "ASSIGNED"
    return tid


def _held_for(db: Any, tid: str, hours: int) -> None:
    """The task's moderator has had it this long."""
    db.execute(
        text(
            "UPDATE task_assignments SET created_at = now() - make_interval(hours => :h) "
            "WHERE task_id = :t AND active"
        ),
        {"h": hours, "t": tid},
    )
    db.commit()


def _status(db: Any, tid: str) -> str:
    db.expire_all()
    return str(db.get(Task, uuid.UUID(tid)).status)


def _open_recording(db: Any, w: dict[str, Any], tid: str, state: str = "RECORDING") -> None:
    db.add(
        Recording(
            id=uuid.uuid4(),
            task_id=uuid.UUID(tid),
            mode="FACE_TO_FACE",
            state=state,
            created_by=w["mod_user"].id,
            started_at=datetime.now(UTC),
            native_sample_rate=16000,
            channel_count=1,
            channel_handling="mono",
            device_label="test",
            user_agent="test",
        )
    )
    db.commit()


def test_an_admin_takes_a_task_back_and_the_moderator_loses_it(
    world: dict[str, Any], db: Any
) -> None:
    pa, mod = world["pa"], world["mod"]
    tid = _assigned(world)
    view = pa.get(f"/api/v1/tasks/{tid}").json()
    assert view["can_take_back"] is True
    assert mod.get(f"/api/v1/tasks/{tid}").json()["can_take_back"] is False
    # Only people who assign tasks, and only with a reason.
    assert mod.post(f"/api/v1/tasks/{tid}/unassign", json={"reason": "mine"}).status_code == 403
    assert pa.post(f"/api/v1/tasks/{tid}/unassign", json={"reason": ""}).status_code == 422
    taken = pa.post(f"/api/v1/tasks/{tid}/unassign", json={"reason": "on leave this week"})
    assert taken.status_code == 200, taken.text
    body = taken.json()
    assert (body["status"], body["moderator_id"], body["can_take_back"]) == ("DRAFT", None, False)
    assert mod.get(f"/api/v1/tasks/{tid}").status_code == 404, "the moderator no longer has it"
    last = db.scalars(
        select(TaskStatusHistory)
        .where(TaskStatusHistory.task_id == uuid.UUID(tid))
        .order_by(TaskStatusHistory.created_at.desc())
    ).first()
    assert (last.from_status, last.to_status) == ("ASSIGNED", "DRAFT")
    assert "on leave this week" in last.comment
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "task.moderator_unassigned"))
    assert json.loads(entry.after_summary)["automatic"] is False
    # Unassigned again: it can be given to someone else, who then starts it.
    again = pa.post(f"/api/v1/tasks/{tid}/assign", json={"user_id": str(world["mod2_user"].id)})
    assert again.json()["status"] == "ASSIGNED"
    assert (
        world["mod2"]
        .post(f"/api/v1/tasks/{tid}/transition", json={"to": "IN_PROGRESS"})
        .status_code
        == 200
    )
    # A task being worked on can be taken back too; one with nobody, or recorded, cannot.
    started = pa.post(f"/api/v1/tasks/{tid}/unassign", json={"reason": "not answering"})
    assert started.json()["status"] == "DRAFT"
    refused = pa.post(f"/api/v1/tasks/{tid}/unassign", json={"reason": "again"})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "TASK_LOCKED")
    set_status(db, tid, "RECORDED")
    refused = pa.post(f"/api/v1/tasks/{tid}/unassign", json={"reason": "late"})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "TASK_LOCKED")


def test_draft_is_never_reached_by_a_plain_status_change(world: dict[str, Any]) -> None:
    tid = _assigned(world)
    for api in (world["pa"], world["mod"]):
        moved = api.post(f"/api/v1/tasks/{tid}/transition", json={"to": "DRAFT"})
        assert moved.status_code in (403, 409), moved.text


def test_a_recording_under_way_is_never_interrupted(world: dict[str, Any], db: Any) -> None:
    tid = _assigned(world)
    assert (
        world["mod"].post(f"/api/v1/tasks/{tid}/transition", json={"to": "IN_PROGRESS"}).status_code
        == 200
    )
    _open_recording(db, world, tid)
    refused = world["pa"].post(f"/api/v1/tasks/{tid}/unassign", json={"reason": "too slow"})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "TASK_BUSY")
    # Nor by the clock.
    world["project"].task_hold_hours = 48
    db.commit()
    _held_for(db, tid, 100)
    assert service.take_back_overdue(db) == 0
    assert _status(db, tid) == "IN_PROGRESS"


def test_every_call_that_may_still_bring_a_recording_keeps_the_task() -> None:
    # A call whose download failed is retried by a person: its recording is not lost either.
    done = {"DIAL_FAILED", "CANCELLED", "RECORDED"}
    assert set(service._CALL_IN_FLIGHT) == set(CALL_STATES) - done


def test_tasks_held_longer_than_the_project_allows_are_taken_back(
    world: dict[str, Any], db: Any
) -> None:
    project = world["project"]
    late, recent = _assigned(world), _assigned(world, "mod2_user")
    _held_for(db, late, 49)
    _held_for(db, recent, 47)
    # A project made before the rule has no hours: nothing is taken back.
    assert project.task_hold_hours is None
    assert service.take_back_overdue(db) == 0
    project.task_hold_hours = 48
    db.commit()
    assert service.take_back_overdue(db) == 1
    assert (_status(db, late), _status(db, recent)) == ("DRAFT", "ASSIGNED")
    assert world["mod"].get(f"/api/v1/tasks/{late}").status_code == 404
    last = db.scalars(
        select(TaskStatusHistory)
        .where(TaskStatusHistory.task_id == uuid.UUID(late))
        .order_by(TaskStatusHistory.created_at.desc())
    ).first()
    assert last.actor_id is None
    assert last.comment == "Taken back automatically: with mod for more than 48 hours"
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "task.moderator_unassigned"))
    told = json.loads(entry.after_summary)
    assert (told["automatic"], told["held_hours"]) == (True, 48)
    assert service.take_back_overdue(db) == 0, "once, not again"
    # Given to someone else, the clock starts again from that moment.
    world["pa"].post(f"/api/v1/tasks/{late}/assign", json={"user_id": str(world["mod2_user"].id)})
    assert service.take_back_overdue(db) == 0
    # The clock is read as it is at that moment, and only in a project that is running.
    assert service.take_back_overdue(db, now=datetime.now(UTC) + timedelta(hours=2)) == 1
    assert _status(db, recent) == "DRAFT"
    project.status = "PAUSED"
    db.commit()
    assert service.take_back_overdue(db, now=datetime.now(UTC) + timedelta(hours=100)) == 0


def test_a_resumed_task_starts_the_clock_again(world: dict[str, Any], db: Any) -> None:
    """Time on hold is not time with the moderator: after Resume the hours count from then."""
    world["project"].task_hold_hours = 48
    db.commit()
    tid = _assigned(world)
    _held_for(db, tid, 100)
    pa = world["pa"]
    url = f"/api/v1/tasks/{tid}/transition"
    held = pa.post(url, json={"to": "ON_HOLD", "reason_code": "WAITING_FOR_PARTICIPANT"})
    assert held.status_code == 200, held.text
    assert pa.post(url, json={"to": "ASSIGNED"}).json()["status"] == "ASSIGNED"
    assert service.take_back_overdue(db) == 0
    assert _status(db, tid) == "ASSIGNED"
    later = datetime.now(UTC) + timedelta(hours=49)
    assert service.take_back_overdue(db, now=later) == 1
    assert _status(db, tid) == "DRAFT"


def test_the_hours_are_a_project_rule_kept_when_left_out(db: Any, new_api: Any) -> None:
    make_user(db, "root@example.org", ["SUPER_ADMIN"])
    root: Api = new_api()
    assert root.login("root@example.org").status_code == 200
    made = root.post("/api/v1/projects", json=NEW_PROJECT)
    assert made.status_code == 201, made.text
    pid = made.json()["id"]
    assert made.json()["task_hold_hours"] == 48, "a new project starts at 48 hours"
    body = {k: v for k, v in NEW_PROJECT.items() if k != "code"}

    def save(**change: Any) -> Any:
        return root.patch(f"/api/v1/projects/{pid}", json={**body, **change})

    assert save().json()["task_hold_hours"] == 48, "left out: kept"
    assert save(task_hold_hours=0).json()["task_hold_hours"] is None, "0 is never"
    assert save().json()["task_hold_hours"] is None, "left out: still never"
    assert save(task_hold_hours=24).json()["task_hold_hours"] == 24
    assert save(task_hold_hours=721).status_code == 422
    assert save(task_hold_hours=-1).status_code == 422
    # A project that was there before the rule is untouched until someone sets it.
    old = make_project(db, "OLD")
    assert db.get(Project, old.id).task_hold_hours is None
