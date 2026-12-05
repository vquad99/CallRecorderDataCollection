"""An admin approves the people a moderator adds, where the project asks it (D-177): such a
person waits, no task is made with them meanwhile, the admins list who waits and approve them;
off by default, and people added before or by an admin never wait.

Requirements: PART-001, PART-016, TASK-001, ROLE-008
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from tests.conftest import Api, make_participant, make_project, make_user

pytestmark = pytest.mark.db


@pytest.fixture
def world(db: Any, new_api: Any) -> dict[str, Any]:
    """A project that asks for approval, with a Super Admin, a Project Admin and a moderator."""
    project = make_project(db, "OKAY")
    project.moderator_participants_need_approval = True
    db.commit()
    apis: dict[str, Api] = {}
    for name, role in (("sa", "SUPER_ADMIN"), ("pa", "PROJECT_ADMIN"), ("ravi", "MODERATOR")):
        make_user(
            db,
            f"{name}@example.org",
            [role],
            projects=[project],
            adds_participants=True,
            creates_tasks=True,
        )
        api = new_api()
        assert api.login(f"{name}@example.org").status_code == 200
        apis[name] = api
    return {"db": db, "project": project, **apis}


def _base(project: Any) -> str:
    return f"/api/v1/projects/{project.id}/participants"


def _task(api: Api, project: Any, a: Any, b: Any) -> Any:
    return api.post(
        "/api/v1/tasks",
        json={
            "project_id": str(project.id),
            "recording_mode": "FACE_TO_FACE",
            "participant_a_id": a["id"],
            "participant_b_id": b["id"],
        },
    )


def test_a_moderators_new_person_waits_for_an_admins_approval(world: dict[str, Any]) -> None:
    project, db, pa, ravi = world["project"], world["db"], world["pa"], world["ravi"]
    asha = make_participant(ravi, project.id, "Asha")
    anil = make_participant(ravi, project.id, "Anil")
    assert (asha["waiting_approval"], anil["waiting_approval"]) == (True, True)
    # No task with them, by the moderator or by an admin.
    for api in (ravi, pa):
        refused = _task(api, project, asha, anil)
        assert refused.status_code == 422, refused.text
        assert refused.json()["error"]["code"] == "PARTICIPANT_NOT_APPROVED"
        assert refused.json()["error"]["message"] == (
            f"{asha['participant_code']} is waiting for an admin's approval"
        )
    # The admins list who waits; the moderator sees it on their own list too.
    waiting = pa.get(_base(project) + "?waiting=true").json()["items"]
    assert sorted(p["participant_code"] for p in waiting) == sorted(
        p["participant_code"] for p in (asha, anil)
    )
    assert [p["waiting_approval"] for p in ravi.get(_base(project)).json()["items"]] == [
        True,
        True,
    ]
    # Only someone who manages participants approves.
    url = f"{_base(project)}/{asha['id']}/approve"
    assert ravi.post(url).status_code == 403
    approved = pa.post(url)
    assert approved.status_code == 200, approved.text
    assert approved.json()["waiting_approval"] is False
    assert pa.post(url).status_code == 200  # again: nothing changes, nothing recorded
    assert pa.post(f"{_base(project)}/{anil['id']}/approve").status_code == 200
    made = _task(ravi, project, asha, anil)
    assert made.status_code == 201, made.text
    entries = db.scalars(select(AuditLog).where(AuditLog.action == "participant.approved")).all()
    assert len(entries) == 2
    created = db.scalar(
        select(AuditLog.after_summary).where(
            AuditLog.action == "participant.created", AuditLog.entity_id == asha["id"]
        )
    )
    assert '"waiting_approval": true' in (created or "")
    assert [
        p["participant_code"] for p in pa.get(_base(project) + "?waiting=true").json()["items"]
    ] == []


def test_a_task_file_says_who_waits_before_anything_is_added(world: dict[str, Any]) -> None:
    """The check of a file of tasks gives the answer the import would: a row with someone who
    waits for approval is not ready."""
    project, pa, ravi = world["project"], world["pa"], world["ravi"]
    asha = make_participant(ravi, project.id, "Asha")
    anil = make_participant(ravi, project.id, "Anil")
    body = {
        "project_id": str(project.id),
        "csv": "participant_a,participant_b\n"
        f"{asha['participant_code']},{anil['participant_code']}\n",
    }
    check = pa.post("/api/v1/tasks/import", json=body)
    assert check.status_code == 200, check.text
    assert [(r["ok"], r["message"]) for r in check.json()["rows"]] == [
        (False, f"{asha['participant_code']} is waiting for an admin's approval")
    ]
    assert check.json()["ready"] == 0


def test_an_admins_people_never_wait_and_the_rule_is_on_by_default(
    world: dict[str, Any],
) -> None:
    project, db, pa, sa = world["project"], world["db"], world["pa"], world["sa"]
    chitra = make_participant(pa, project.id, "Chitra")
    dev = make_participant(pa, project.id, "Dev")
    assert chitra["waiting_approval"] is False
    assert _task(pa, project, chitra, dev).status_code == 201
    # A new project asks (D-183); its admins turn it off and on.
    one_type = {"allows_telephony": False, "allows_face_to_face": True}
    made = sa.post("/api/v1/projects", json={"name": "Open", **one_type}).json()
    assert made["moderator_participants_need_approval"] is True
    off = sa.patch(
        f"/api/v1/projects/{made['id']}",
        json={"name": "Open", **one_type, "moderator_participants_need_approval": False},
    )
    assert off.json()["moderator_participants_need_approval"] is False
    kept = sa.patch(f"/api/v1/projects/{made['id']}", json={"name": "Open", **one_type})
    assert kept.json()["moderator_participants_need_approval"] is False
    # Turned off, nobody waits any more: the people added meanwhile go on tasks.
    ravi = world["ravi"]
    eka = make_participant(ravi, project.id, "Eka")
    project.moderator_participants_need_approval = False
    db.commit()
    shown = ravi.get(f"{_base(project)}/{eka['id']}").json()
    assert shown["waiting_approval"] is False
    assert pa.get(_base(project) + "?waiting=true").json()["items"] == []


def test_people_a_moderator_added_while_the_rule_was_off_do_not_wait(db: Any, new_api: Any) -> None:
    project = make_project(db, "LATER")
    make_user(
        db,
        "mo@example.org",
        ["MODERATOR"],
        projects=[project],
        adds_participants=True,
        creates_tasks=True,
    )
    mo = new_api()
    assert mo.login("mo@example.org").status_code == 200
    asha = make_participant(mo, project.id, "Asha")
    bina = make_participant(mo, project.id, "Bina")
    project.moderator_participants_need_approval = True
    db.commit()
    assert mo.get(f"{_base(project)}/{asha['id']}").json()["waiting_approval"] is False
    assert _task(mo, project, asha, bina).status_code == 201
