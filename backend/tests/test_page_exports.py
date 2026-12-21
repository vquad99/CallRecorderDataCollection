"""Exports from the Tasks, Participants and user pages (D-216, owner 2026-12-21: "add task export
options with all details ... and add export for participant and user page also"): the task list
under its filters, a project's participants with their details (no phone, email or bank
details), a person's tasks with their part, and their activity. CSV or Excel; each audited.

Requirements: TASK-005, PART-008, USER-006, SEC-001
"""

from __future__ import annotations

import csv
import io
from typing import Any

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.exports.service import PARTICIPANT_DETAIL_COLUMNS, TASK_EXPORT_COLUMNS
from tests.conftest import make_participant, make_project, make_user

pytestmark = pytest.mark.db

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def world(db: Any, new_api: Any) -> dict[str, Any]:
    own = make_project(db, "OWN")
    other = make_project(db, "OTHER")
    mod = make_user(db, "mod@example.org", ["MODERATOR"], projects=[own])
    make_user(db, "pa@example.org", ["PROJECT_ADMIN"], projects=[own])
    make_user(db, "root@example.org", ["SUPER_ADMIN"])
    apis = {n: new_api() for n in ("root", "pa", "mod")}
    for n, a in apis.items():
        assert a.login(f"{n}@example.org").status_code == 200
    a = make_participant(apis["pa"], own.id, "Asha", "+919876543210")
    b = make_participant(apis["pa"], own.id, "Bina", "+919876543211")
    c = make_participant(apis["root"], other.id, "Chitra", "+919876543212")
    d = make_participant(apis["root"], other.id, "Devi", "+919876543213")
    return {"own": own, "other": other, "mod_user": mod, "a": a, "b": b, "c": c, "d": d, **apis}


def _task(api: Any, project: Any, a: Any, b: Any) -> Any:
    response = api.post(
        "/api/v1/tasks",
        json={
            "project_id": str(project.id),
            "recording_mode": "FACE_TO_FACE",
            "participant_a_id": a["id"],
            "participant_b_id": b["id"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _rows(response: Any) -> list[dict[str, str]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert response.text.startswith("\ufeff")  # read as UTF-8 by spreadsheet software
    return list(csv.DictReader(io.StringIO(response.text.lstrip("\ufeff"))))


def _header(response: Any) -> list[str]:
    return next(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))


def test_the_task_list_with_all_its_details(world: dict[str, Any], db: Any) -> None:
    pa, root = world["pa"], world["root"]
    held = _task(pa, world["own"], world["a"], world["b"])
    pa.post(f"/api/v1/tasks/{held['id']}/assign", json={"user_id": str(world["mod_user"].id)})
    draft = _task(pa, world["own"], world["b"], world["a"])
    foreign = _task(root, world["other"], world["c"], world["d"])

    mine = pa.get("/api/v1/tasks/export")
    assert _header(mine) == list(TASK_EXPORT_COLUMNS)
    rows = {r["task_code"]: r for r in _rows(mine)}
    # A Project Admin's file holds their projects' tasks only.
    assert set(rows) == {held["task_code"], draft["task_code"]}
    row = rows[held["task_code"]]
    assert row["project_code"] == "OWN"
    assert row["status"] == "ASSIGNED"
    assert row["mode"] == "FACE_TO_FACE"
    assert row["participant_a"] == world["a"]["participant_code"]
    assert row["moderator"] == "mod"
    assert row["created_by"] == "pa"
    assert row["last_change_at"]
    # No participant's name, phone number or email.
    assert "Asha" not in mine.text
    assert "9876543210" not in mine.text

    # The list's filters apply.
    assigned = _rows(pa.get("/api/v1/tasks/export", params={"status": "ASSIGNED"}))
    assert [r["task_code"] for r in assigned] == [held["task_code"]]
    # A Super Admin sees every project.
    every = {r["task_code"] for r in _rows(root.get("/api/v1/tasks/export"))}
    assert foreign["task_code"] in every
    assert held["task_code"] in every

    # Excel, as one sheet.
    book = pa.get("/api/v1/tasks/export", params={"format": "xlsx"})
    assert book.status_code == 200
    assert book.headers["content-type"] == XLSX
    assert book.content[:2] == b"PK"
    assert 'filename="tasks_' in book.headers["content-disposition"]

    # Another project's tasks: none, and nothing lands in that project's log.
    assert (
        _rows(pa.get("/api/v1/tasks/export", params={"project_id": str(world["other"].id)})) == []
    )

    # Only the people who assign tasks; each download is noted.
    assert world["mod"].get("/api/v1/tasks/export").status_code == 403
    noted = db.scalars(
        select(AuditLog).where(AuditLog.action == "tasks.exported").order_by(AuditLog.created_at)
    ).all()
    assert len(noted) == 5
    assert '"rows": 1' in (noted[1].after_summary or "")
    assert noted[4].project_id is None
    assert '"rows": 0' in (noted[4].after_summary or "")


def test_a_projects_participants_with_their_details(world: dict[str, Any]) -> None:
    pa = world["pa"]
    _task(pa, world["own"], world["a"], world["b"])
    url = f"/api/v1/projects/{world['own'].id}/participants/export/details"
    response = pa.get(url)
    assert _header(response) == list(PARTICIPANT_DETAIL_COLUMNS)
    rows = {r["participant_code"]: r for r in _rows(response)}
    assert set(rows) == {world["a"]["participant_code"], world["b"]["participant_code"]}
    asha = rows[world["a"]["participant_code"]]
    assert asha["name"] == "Asha"
    assert asha["age"] == "34"
    assert asha["gender"] == "FEMALE"
    assert asha["native_district"] == "North Goa"
    assert asha["recording_pincode"] == "403001"
    assert asha["consent"] == "GIVEN"
    assert asha["address_proof"] == "no"
    assert asha["tasks"] == "1"
    assert asha["recorded_minutes"] == "0"
    # Never their phone number, email or bank details.
    assert "9876543210" not in response.text
    assert "@example.org" not in response.text

    assert pa.get(url, params={"format": "xlsx"}).content[:2] == b"PK"
    # Not a moderator; not another project's admin (as if it did not exist).
    assert world["mod"].get(url).status_code in (403, 404)
    other = f"/api/v1/projects/{world['other'].id}/participants/export/details"
    assert pa.get(other).status_code == 404


def test_a_persons_tasks_and_activity(world: dict[str, Any]) -> None:
    pa, root, mod = world["pa"], world["root"], world["mod_user"]
    held = _task(pa, world["own"], world["a"], world["b"])
    pa.post(f"/api/v1/tasks/{held['id']}/assign", json={"user_id": str(mod.id)})
    started = world["mod"].post(
        f"/api/v1/tasks/{held['id']}/transition", json={"to": "IN_PROGRESS"}
    )
    assert started.status_code == 200, started.text
    _task(pa, world["own"], world["b"], world["a"])  # never theirs

    response = root.get(f"/api/v1/users/{mod.id}/tasks/export")
    assert _header(response) == [*TASK_EXPORT_COLUMNS, "their_part"]
    rows = _rows(response)
    assert [r["task_code"] for r in rows] == [held["task_code"]]
    assert rows[0]["their_part"] == "MODERATOR (now); STATUS_CHANGED"
    assert 'filename="tasks_mod_' in response.headers["content-disposition"]
    assert pa.get(f"/api/v1/users/{mod.id}/tasks/export").status_code == 403

    activity = _rows(root.get("/api/v1/audit-logs/export", params={"actor_id": str(mod.id)}))
    assert {r["who"] for r in activity} == {mod.email}
    assert "auth.login" in {r["action"] for r in activity}
    assert any(
        r["action"] == "task.status_changed" and r["project_code"] == "OWN" for r in activity
    )
    # A Project Admin's file holds their projects' entries only.
    theirs = _rows(pa.get("/api/v1/audit-logs/export"))
    assert theirs
    assert all(r["project_code"] == "OWN" for r in theirs)
    assert world["mod"].get("/api/v1/audit-logs/export").status_code == 403
