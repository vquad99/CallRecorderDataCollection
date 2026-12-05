"""Moderators add their own participants and make tasks from them (D-174): a moderator sees only
the people they added (and those on their own open tasks); another moderator's people are not
there for them; a task they make from their own people is theirs at once. People an admin adds
are for the project's admins.

Requirements: PART-001, PART-003, TASK-001, ROLE-008
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.participants.models import ParticipantProjectLink
from tests.conftest import Api, email_for, make_participant, make_project, make_user

pytestmark = pytest.mark.db


@pytest.fixture
def world(db: Any, new_api: Any) -> dict[str, Any]:
    """A project with two moderators and a Project Admin, each signed in."""
    project = make_project(db, "OWN")
    other = make_project(db, "ELSE")
    apis: dict[str, Api] = {}
    for name, role, projects in (
        ("pa", "PROJECT_ADMIN", [project]),
        ("ravi", "MODERATOR", [project, other]),
        ("meena", "MODERATOR", [project]),
        ("qc", "QC_EXECUTIVE", [project]),
    ):
        make_user(
            db,
            f"{name}@example.org",
            [role],
            projects=projects,
            adds_participants=True,
            creates_tasks=True,
        )
        api = new_api()
        assert api.login(f"{name}@example.org").status_code == 200
        apis[name] = api
    return {"db": db, "project": project, "other": other, **apis}


def _base(project: Any) -> str:
    return f"/api/v1/projects/{project.id}/participants"


def _codes(api: Api, project: Any, search: str = "") -> list[str]:
    answer = api.get(_base(project) + (f"?search={search}" if search else ""))
    assert answer.status_code == 200, answer.text
    return [p["participant_code"] for p in answer.json()["items"]]


def test_a_moderator_adds_people_who_are_theirs_alone(world: dict[str, Any]) -> None:
    project, db = world["project"], world["db"]
    asha = make_participant(world["ravi"], project.id, "Asha")
    bala = make_participant(world["meena"], project.id, "Bala")
    admins = make_participant(world["pa"], project.id, "Chitra")
    # Each moderator lists their own people, with names; the admin lists everyone.
    assert _codes(world["ravi"], project) == [asha["participant_code"]]
    assert _codes(world["meena"], project) == [bala["participant_code"]]
    assert sorted(_codes(world["pa"], project)) == sorted(
        p["participant_code"] for p in (asha, bala, admins)
    )
    assert asha["display_label"] == "Asha"
    assert _codes(world["ravi"], project, "Asha") == [asha["participant_code"]]
    assert _codes(world["ravi"], project, "Bala") == []
    # Someone else's person is not there for a moderator, by any address.
    for pid in (bala["id"], admins["id"]):
        assert world["ravi"].get(f"{_base(project)}/{pid}").status_code == 404
    assert world["ravi"].get(f"{_base(project)}/{asha['id']}").status_code == 200
    # Everything about their own people, their consent history too; nothing about anyone else's.
    assert world["ravi"].get(f"{_base(project)}/{asha['id']}/details").status_code == 200
    assert world["ravi"].get(f"{_base(project)}/{asha['id']}/consent").status_code == 200
    assert world["ravi"].get(f"{_base(project)}/{bala['id']}/details").status_code == 404
    # The link remembers who added them; an admin's people belong to no moderator.
    links = {
        str(link.participant_id): link.added_by_moderator_id
        for link in db.scalars(
            select(ParticipantProjectLink).where(ParticipantProjectLink.project_id == project.id)
        )
    }
    assert links[admins["id"]] is None
    assert links[asha["id"]] is not None
    assert links[bala["id"]] is not None
    assert links[asha["id"]] != links[bala["id"]]
    entry = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "participant.created", AuditLog.entity_id == asha["id"]
        )
    )
    assert entry is not None
    assert '"added_by_moderator": true' in (entry.after_summary or "")


def test_a_moderator_adds_people_only_where_an_admin_allowed_it(
    db: Any, new_api: Any, world: dict[str, Any]
) -> None:
    """D-183: no moderator adds people until an admin of the project ticks them on the Team tab;
    the people they added before stay theirs when it is unticked."""
    project = world["project"]
    make_user(db, "sita@example.org", ["MODERATOR"], projects=[project])
    sita = new_api()
    assert sita.login("sita@example.org").status_code == 200
    sita_id = sita.get("/api/v1/auth/me").json()["id"]
    body = {"display_label": "Gita", "language_code": "hi", "email": email_for("Gita")}
    refused = sita.post(_base(project), json=body)
    assert refused.status_code == 403, refused.text
    assert refused.json()["error"]["code"] == "ADDING_NOT_ALLOWED"
    assert sita.get(_base(project)).json()["can_add"] is False
    assert world["pa"].get(_base(project)).json()["can_add"] is True

    def team() -> dict[str, bool]:
        members = world["pa"].get(f"/api/v1/projects/{project.id}/members").json()
        return {m["display_name"]: m["may_add_participants"] for m in members}

    assert team()["sita"] is False
    member = f"/api/v1/projects/{project.id}/members/{sita_id}"
    # Only the people who run the team choose; a moderator cannot allow themself.
    assert sita.patch(member, json={"may_add_participants": True}).status_code == 403
    assert world["pa"].patch(member, json={"may_add_participants": True}).status_code == 204
    assert team()["sita"] is True
    assert sita.get(_base(project)).json()["can_add"] is True
    gita = sita.post(_base(project), json=body)
    assert gita.status_code == 201, gita.text
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "project.member_changed"))
    assert entry is not None
    assert '"may_add_participants": true' in (entry.after_summary or "")
    # Unticked: nobody new, but Gita stays theirs.
    assert world["pa"].patch(member, json={"may_add_participants": False}).status_code == 204
    assert sita.post(_base(project), json={**body, "display_label": "Hema"}).status_code == 403
    assert sita.get(f"{_base(project)}/{gita.json()['id']}").status_code == 200
    # Only a moderator adds people of their own: nothing to allow for anyone else.
    qc_id = world["qc"].get("/api/v1/auth/me").json()["id"]
    qc_member = f"/api/v1/projects/{project.id}/members/{qc_id}"
    wrong = world["pa"].patch(qc_member, json={"may_add_participants": True})
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (422, "NOT_A_MODERATOR")


def test_others_still_cannot_list_or_add(world: dict[str, Any]) -> None:
    project = world["project"]
    body = {"display_label": "Dev", "language_code": "hi", "email": email_for("Dev")}
    assert world["qc"].get(_base(project)).status_code == 403
    assert world["qc"].post(_base(project), json=body).status_code == 403
    # A project the moderator is not in stays invisible.
    stranger = make_project(world["db"], "STRANGE")
    assert world["meena"].post(_base(stranger), json=body).status_code == 404


def test_a_moderator_is_not_told_who_another_moderators_person_is(world: dict[str, Any]) -> None:
    project = world["project"]
    bala = make_participant(world["meena"], project.id, "Bala", phone="+919876500001")
    again = world["ravi"].post(
        _base(project),
        json={
            "display_label": "Bala",
            "language_code": "hi",
            "email": email_for("Bala"),
            "phone": "+919876500001",
        },
    )
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "DUPLICATE_PARTICIPANT"
    assert bala["participant_code"] not in again.text
    # Their own duplicate is named.
    mine = make_participant(world["ravi"], project.id, "Asha", phone="+919876500002")
    twice = world["ravi"].post(
        _base(project),
        json={
            "display_label": "Asha 2",
            "language_code": "hi",
            "email": email_for("Asha"),
            "phone": "+919876500002",
        },
    )
    assert twice.status_code == 409
    assert twice.json()["error"]["details"] == [{"participant_code": mine["participant_code"]}]


def _task(api: Api, project: Any, a: Any, b: Any, **extra: Any) -> Any:
    return api.post(
        "/api/v1/tasks",
        json={
            "project_id": str(project.id),
            "recording_mode": "FACE_TO_FACE",
            "participant_a_id": a["id"],
            "participant_b_id": b["id"],
            **extra,
        },
    )


def test_a_moderator_makes_tasks_from_their_own_people_for_themself(
    world: dict[str, Any],
) -> None:
    project = world["project"]
    asha = make_participant(world["ravi"], project.id, "Asha")
    anil = make_participant(world["ravi"], project.id, "Anil")
    bala = make_participant(world["meena"], project.id, "Bala")
    admins = make_participant(world["pa"], project.id, "Chitra")
    made = _task(world["ravi"], project, asha, anil)
    assert made.status_code == 201, made.text
    task = made.json()
    assert (task["status"], task["is_moderator"]) == ("ASSIGNED", True)
    assert world["ravi"].get(f"/api/v1/tasks/{task['id']}").status_code == 200
    assert world["meena"].get(f"/api/v1/tasks/{task['id']}").status_code == 404
    # Never with someone who is not theirs, and never for someone else.
    for other in (bala, admins):
        refused = _task(world["ravi"], project, asha, other)
        assert refused.status_code == 422, refused.text
        assert refused.json()["error"]["code"] == "NOT_YOUR_PARTICIPANT"
    meena_id = str(
        world["db"].scalar(
            select(ParticipantProjectLink.added_by_moderator_id).where(
                ParticipantProjectLink.participant_id == bala["id"]
            )
        )
    )
    assert _task(world["ravi"], project, asha, anil, moderator_id=meena_id).status_code == 403
    # The task's people stay visible to the moderator while it is open.
    assert world["ravi"].get(f"{_base(project)}/{asha['id']}").status_code == 200


def test_the_tasks_moderator_opens_the_details_of_its_people(world: dict[str, Any]) -> None:
    """D-182: the moderator of an open task opens everything about both people on it, people an
    admin added too, but sees only their own sessions with them; another moderator does not find
    them, and the details close with the task."""
    project = world["project"]
    chitra = make_participant(world["pa"], project.id, "Chitra")
    dev = make_participant(world["pa"], project.id, "Dev")
    esha = make_participant(world["pa"], project.id, "Esha")
    ravi_id = world["ravi"].get("/api/v1/auth/me").json()["id"]
    meena_id = world["meena"].get("/api/v1/auth/me").json()["id"]
    mine = _task(world["pa"], project, chitra, dev, moderator_id=ravi_id)
    theirs = _task(world["pa"], project, chitra, esha, moderator_id=meena_id)
    assert mine.status_code == theirs.status_code == 201, (mine.text, theirs.text)
    tid = mine.json()["id"]

    def parties(api: Api) -> list[bool]:
        task = api.get(f"/api/v1/tasks/{tid}").json()
        return [task[side]["can_view_details"] for side in ("participant_a", "participant_b")]

    assert parties(world["ravi"]) == parties(world["pa"]) == [True, True]
    seen = world["ravi"].get(f"{_base(project)}/{chitra['id']}/details")
    assert seen.status_code == 200, seen.text
    body = seen.json()
    assert body["participant"]["display_label"] == "Chitra"
    # Only their own session with the person: not the one with another moderator.
    assert [s["task_code"] for s in body["sessions"]] == [mine.json()["task_code"]]
    assert body["sessions_total"] == 1
    assert world["pa"].get(f"{_base(project)}/{chitra['id']}/details").json()["sessions_total"] == 2
    assert world["ravi"].get(f"{_base(project)}/{dev['id']}/details").status_code == 200
    # Not someone on another moderator's task only.
    assert world["ravi"].get(f"{_base(project)}/{esha['id']}/details").status_code == 404
    assert world["meena"].get(f"{_base(project)}/{dev['id']}/details").status_code == 404
    # Once the task is closed the task names them by code only.
    cancel = {"to": "CANCELLED", "reason_code": "CLIENT_REQUEST"}
    assert world["pa"].post(f"/api/v1/tasks/{tid}/transition", json=cancel).status_code == 200
    assert parties(world["ravi"]) == [False, False]
    assert world["ravi"].get(f"{_base(project)}/{dev['id']}/details").status_code == 403


def test_an_admin_gives_people_to_a_moderator_who_makes_tasks_where_allowed(
    db: Any, new_api: Any, world: dict[str, Any]
) -> None:
    """D-184: an admin gives people they added to a moderator of the project; the moderator then
    has them as their own and makes tasks with them, once an admin lets them create tasks."""
    project, pa = world["project"], world["pa"]
    make_user(db, "tara@example.org", ["MODERATOR"], projects=[project])
    tara = new_api()
    assert tara.login("tara@example.org").status_code == 200
    tara_id = tara.get("/api/v1/auth/me").json()["id"]
    chitra = make_participant(pa, project.id, "Chitra")
    dev = make_participant(pa, project.id, "Dev")
    assert _codes(tara, project) == []

    def give(api: Api, person: Any, moderator: str | None) -> Any:
        return api.put(
            f"{_base(project)}/{person['id']}/moderator", json={"moderator_id": moderator}
        )

    # Only someone who manages participants gives people, and only to a moderator of the project.
    assert give(tara, chitra, tara_id).status_code == 404
    qc_id = world["qc"].get("/api/v1/auth/me").json()["id"]
    assert give(pa, chitra, qc_id).json()["error"]["code"] == "NOT_A_MODERATOR"
    outsider = make_user(db, "out@example.org", ["MODERATOR"])
    assert give(pa, chitra, str(outsider.id)).json()["error"]["code"] == "NOT_PROJECT_MEMBER"
    for person in (chitra, dev):
        given = give(pa, person, tara_id)
        assert given.status_code == 200, given.text
    assert sorted(_codes(tara, project)) == sorted(p["participant_code"] for p in (chitra, dev))
    listed = {p["participant_code"]: p for p in pa.get(_base(project)).json()["items"]}
    assert listed[chitra["participant_code"]]["moderator_name"] == "tara"
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "participant.moderator_changed"))
    assert entry is not None
    # Another moderator still does not find them.
    assert world["meena"].get(f"{_base(project)}/{chitra['id']}").status_code == 404
    # No tasks until an admin lets them create tasks here.
    assert tara.get(_base(project)).json()["can_create_task"] is False
    refused = _task(tara, project, chitra, dev)
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "CREATING_NOT_ALLOWED")
    member = f"/api/v1/projects/{project.id}/members/{tara_id}"
    assert pa.patch(member, json={"may_create_tasks": True}).status_code == 204
    team = {m["display_name"]: m for m in pa.get(f"/api/v1/projects/{project.id}/members").json()}
    assert (team["tara"]["may_create_tasks"], team["tara"]["may_add_participants"]) == (True, False)
    assert tara.get(_base(project)).json()["can_create_task"] is True
    made = _task(tara, project, chitra, dev)
    assert made.status_code == 201, made.text
    assert (made.json()["status"], made.json()["is_moderator"]) == ("ASSIGNED", True)
    # Back to the admins: no longer theirs for new tasks.
    assert give(pa, dev, None).status_code == 200
    eka = make_participant(pa, project.id, "Eka")
    assert give(pa, eka, tara_id).status_code == 200
    again = _task(tara, project, eka, dev)
    assert again.json()["error"]["code"] == "NOT_YOUR_PARTICIPANT"


def test_an_admin_still_makes_any_task(world: dict[str, Any]) -> None:
    project = world["project"]
    asha = make_participant(world["ravi"], project.id, "Asha")
    bala = make_participant(world["meena"], project.id, "Bala")
    made = _task(world["pa"], project, asha, bala)
    assert made.status_code == 201, made.text
    assert made.json()["status"] == "DRAFT"
