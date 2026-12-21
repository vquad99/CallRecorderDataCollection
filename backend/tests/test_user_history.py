"""A person's tasks and activity on their page under Users (D-214, owner 2026-12-21: "if we click
user we should be able to see all their task history and activities"): every task they made,
held (now or before) or moved, the one touched last first, and their entries in the audit log.
Super Admin only, like every route under /users.

Requirements: USER-001, USER-009, SEC-001
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import make_participant, make_project, make_user

pytestmark = pytest.mark.db


@pytest.fixture
def world(db: Any, new_api: Any) -> dict[str, Any]:
    project = make_project(db, "HIST")
    mod = make_user(db, "mod@example.org", ["MODERATOR"], projects=[project])
    mod2 = make_user(db, "mod2@example.org", ["MODERATOR"], projects=[project])
    pa_user = make_user(db, "pa@example.org", ["PROJECT_ADMIN"], projects=[project])
    root_user = make_user(db, "root@example.org", ["SUPER_ADMIN"])
    apis = {n: new_api() for n in ("root", "pa", "mod")}
    for n, a in apis.items():
        assert a.login(f"{n}@example.org").status_code == 200
    a = make_participant(apis["pa"], project.id, "Asha", "+919876543210")
    b = make_participant(apis["pa"], project.id, "Bina", "+919876543211")
    return {
        "project": project,
        "mod_user": mod,
        "mod2_user": mod2,
        "pa_user": pa_user,
        "root_user": root_user,
        "a": a,
        "b": b,
        **apis,
    }


def _task(w: dict[str, Any]) -> Any:
    response = w["pa"].post(
        "/api/v1/tasks",
        json={
            "project_id": str(w["project"].id),
            "recording_mode": "TELEPHONY",
            "participant_a_id": w["a"]["id"],
            "participant_b_id": w["b"]["id"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _history(w: dict[str, Any], user: Any, **params: Any) -> Any:
    response = w["root"].get(f"/api/v1/users/{user.id}/tasks", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_moderators_tasks_now_and_before(world: dict[str, Any]) -> None:
    pa = world["pa"]
    held = _task(world)
    pa.post(f"/api/v1/tasks/{held['id']}/assign", json={"user_id": str(world["mod_user"].id)})
    started = world["mod"].post(
        f"/api/v1/tasks/{held['id']}/transition", json={"to": "IN_PROGRESS"}
    )
    assert started.status_code == 200, started.text
    # A second task they held, then given to someone else: still theirs to see, as before.
    left = _task(world)
    pa.post(f"/api/v1/tasks/{left['id']}/assign", json={"user_id": str(world["mod_user"].id)})
    pa.post(
        f"/api/v1/tasks/{left['id']}/assign",
        json={"user_id": str(world["mod2_user"].id), "reason": "on leave"},
    )
    _task(world)  # never theirs

    page = _history(world, world["mod_user"])
    assert page["total"] == 2
    # Touched last first: the hand-over is newer than their start.
    first, second = page["items"]
    assert first["task_code"] == left["task_code"]
    assert first["parts"] == ["MODERATOR"]
    assert first["assigned_now"] is False
    assert second["task_code"] == held["task_code"]
    assert second["parts"] == ["MODERATOR", "STATUS_CHANGED"]
    assert second["assigned_now"] is True
    assert second["status"] == "IN_PROGRESS"
    assert second["project_code"] == "HIST"
    assert second["recording_mode"] == "TELEPHONY"

    # The admin made all three and moved two of them to Assigned.
    admin = _history(world, world["pa_user"])
    assert admin["total"] == 3
    assert all("CREATED" in t["parts"] for t in admin["items"])

    # Paged: one a page, the total stays.
    one = _history(world, world["mod_user"], page=2, page_size=1)
    assert one["total"] == 2
    assert [t["task_code"] for t in one["items"]] == [held["task_code"]]

    # Someone who has done nothing has an empty list.
    assert _history(world, world["root_user"])["items"] == []


def test_only_super_admin_and_only_people_who_exist(world: dict[str, Any]) -> None:
    mod_id = world["mod_user"].id
    assert world["pa"].get(f"/api/v1/users/{mod_id}/tasks").status_code == 403
    assert world["mod"].get(f"/api/v1/users/{mod_id}/tasks").status_code == 403
    nobody = world["root"].get("/api/v1/users/00000000-0000-0000-0000-000000000000/tasks")
    assert nobody.status_code == 404


def test_activity_is_the_audit_log_of_one_person(world: dict[str, Any]) -> None:
    task = _task(world)
    world["pa"].post(
        f"/api/v1/tasks/{task['id']}/assign", json={"user_id": str(world["mod_user"].id)}
    )
    world["mod"].post(f"/api/v1/tasks/{task['id']}/transition", json={"to": "IN_PROGRESS"})

    def actions(user: Any) -> list[str]:
        response = world["root"].get("/api/v1/audit-logs", params={"actor_id": str(user.id)})
        assert response.status_code == 200, response.text
        entries = response.json()["items"]
        assert {e["actor_email"] for e in entries} == {user.email}
        return [e["action"] for e in entries]

    mod = actions(world["mod_user"])
    assert "auth.login" in mod
    assert "task.created" not in mod
    admin = actions(world["pa_user"])
    assert "task.created" in admin
    assert "participant.created" in admin
    # Without the filter, everyone's entries.
    every = world["root"].get("/api/v1/audit-logs").json()
    assert every["total"] > len(mod)
