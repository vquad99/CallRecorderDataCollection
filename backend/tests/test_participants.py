"""Participants: IDs, phone handling, duplicates, field visibility per role, correction, deletion,
export, consent history.

Requirements: PART-001, PART-002, PART-003, PART-004, PART-005, PART-006, PART-007, PART-008, PART-009, PART-011, PART-012, ROLE-007, SEC-010
"""

import uuid
from typing import Any

import pytest
from sqlalchemy import select, update

from app.modules.audit.models import AuditLog
from app.modules.participants.models import ConsentRecord, Participant
from app.modules.projects.models import Project
from tests.conftest import Api, make_participant, make_project, make_user

pytestmark = pytest.mark.db


@pytest.fixture
def world(db: Any, new_api: Any) -> dict[str, Any]:
    project = make_project(db, "VOICE")
    other = make_project(db, "OTHER")
    make_user(db, "root@example.org", ["SUPER_ADMIN"])
    make_user(db, "pa@example.org", ["PROJECT_ADMIN"], projects=[project])
    mod = make_user(db, "mod@example.org", ["MODERATOR"], projects=[project])
    make_user(db, "qc@example.org", ["QC_EXECUTIVE"], projects=[project])
    make_user(db, "cv@example.org", ["CLIENT_VIEWER"], projects=[project])
    apis = {}
    for name in ("root", "pa", "mod", "qc", "cv"):
        apis[name] = new_api()
        assert apis[name].login(f"{name}@example.org").status_code == 200
    return {"project": project, "other": other, "mod_user": mod, **apis}


def test_create_assigns_code_and_normalises_phone(world: dict[str, Any], db: Any) -> None:
    pa: Api = world["pa"]
    p = make_participant(pa, world["project"].id, "Asha", "+91 98765-43210")
    assert p["participant_code"].startswith("P")
    assert p["phone"] == "+919876543210"
    stored = db.get(Participant, p["id"])
    assert "9876543210" not in (stored.phone_e164_enc or "")
    assert stored.phone_hint == "10"
    bad = pa.post(
        f"/api/v1/projects/{world['project'].id}/participants",
        json={"display_label": "X", "language_code": "hi", "phone": "98765"},
    )
    assert bad.json()["error"]["code"] == "INVALID_PHONE"


def test_duplicate_phone_is_detected(world: dict[str, Any]) -> None:
    pa: Api = world["pa"]
    first = make_participant(pa, world["project"].id, "Asha", "+919876543210")
    dup = pa.post(
        f"/api/v1/projects/{world['project'].id}/participants",
        json={"display_label": "Asha again", "language_code": "hi", "phone": "0091 98765 43210"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["details"] == [{"participant_code": first["participant_code"]}]


def test_language_must_be_one_of_the_projects(world: dict[str, Any], db: Any) -> None:
    from app.modules.projects.models import ProjectLanguage

    db.add(ProjectLanguage(project_id=world["project"].id, language_code="ta", dialect=""))
    db.commit()
    response = world["pa"].post(
        f"/api/v1/projects/{world['project'].id}/participants",
        json={"display_label": "X", "language_code": "hi"},
    )
    assert response.json()["error"]["code"] == "LANGUAGE_NOT_IN_PROJECT"


def _view(api: Api, project_id: Any, participant_id: str) -> dict[str, Any]:
    response = api.get(f"/api/v1/projects/{project_id}/participants/{participant_id}")
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def test_fields_shown_per_role_and_assignment(world: dict[str, Any], db: Any) -> None:
    pid = world["project"].id
    a = make_participant(world["pa"], pid, "Asha", "+919876543210")
    b = make_participant(world["pa"], pid, "Bina", "+919876543211")
    for name in ("qc", "cv"):
        seen = _view(world[name], pid, a["id"])
        assert (seen["display_label"], seen["phone"], seen["notes"]) == (None, None, None), name
        assert seen["participant_code"] == a["participant_code"]
    # An admin's person is not there for a moderator until they are on the moderator's task
    # (D-174).
    unassigned = world["mod"].get(f"/api/v1/projects/{pid}/participants/{a['id']}")
    assert unassigned.status_code == 404, unassigned.text

    task = (
        world["pa"]
        .post(
            "/api/v1/tasks",
            json={
                "project_id": str(pid),
                "recording_mode": "TELEPHONY",
                "participant_a_id": a["id"],
                "participant_b_id": b["id"],
            },
        )
        .json()
    )
    assert (
        world["pa"]
        .post(f"/api/v1/tasks/{task['id']}/assign", json={"user_id": str(world["mod_user"].id)})
        .status_code
        == 200
    )
    assigned = _view(world["mod"], pid, a["id"])
    assert assigned["display_label"] == "Asha"
    assert assigned["phone"] == "••••••10"
    db.execute(
        update(Project)
        .where(Project.id == pid)
        .values(phone_visibility_policy="ASSIGNED_MODERATOR")
    )
    db.commit()
    assert _view(world["mod"], pid, a["id"])["phone"] == "+919876543210"


def test_correction_is_audited_without_the_phone_number(world: dict[str, Any], db: Any) -> None:
    pid = world["project"].id
    p = make_participant(world["pa"], pid, "Asha", "+919876543210")
    body = {"display_label": "Asha K", "language_code": "hi", "phone": "+919876500000"}
    assert (
        world["pa"]
        .patch(f"/api/v1/projects/{pid}/participants/{p['id']}", json=body)
        .json()["display_label"]
        == "Asha K"
    )
    db.expire_all()
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "participant.corrected")).one()
    logged = (entry.before_summary or "") + (entry.after_summary or "")
    # The append-only log never holds the name: a removal must erase it everywhere (PART-07).
    assert "Asha" not in logged
    assert '"name_changed": true' in (entry.after_summary or "")
    assert '"phone_changed": true' in (entry.after_summary or "")
    assert '"language_code": "hi"' in (entry.before_summary or "")
    assert "9876500000" not in logged


def test_the_same_person_is_not_added_twice(world: dict[str, Any]) -> None:
    """PART-05: the phone is optional, so the same name with the same email is someone already in
    the project; a family sharing one address (different names) is not."""
    pid = world["project"].id
    url = f"/api/v1/projects/{pid}/participants"
    body = {"display_label": "Tara Naik", "language_code": "hi", "email": "tara.naik@example.org"}
    first = world["pa"].post(url, json=body)
    assert first.status_code == 201, first.text
    for again in (body, {**body, "display_label": " tara naik ", "email": "Tara.Naik@EXAMPLE.org"}):
        twice = world["pa"].post(url, json=again)
        assert twice.status_code == 409, twice.text
        error = twice.json()["error"]
        assert error["code"] == "DUPLICATE_PARTICIPANT"
        assert error["message"] == f"Already in this project as {first.json()['participant_code']}"
        assert error["details"] == [{"participant_code": first.json()["participant_code"]}]
    family = world["pa"].post(url, json={**body, "display_label": "Usha Naik"})
    assert family.status_code == 201, "the same address with another name"
    # Nor is someone corrected into a person already there; a person's own name may change case.
    fix = {"language_code": "hi", "email": body["email"]}
    usha = f"{url}/{family.json()['id']}"
    into = world["pa"].patch(usha, json={**fix, "display_label": "Tara Naik"})
    assert (into.status_code, into.json()["error"]["code"]) == (409, "DUPLICATE_PARTICIPANT")
    assert world["pa"].get(usha).json()["display_label"] == "Usha Naik"
    tara = f"{url}/{first.json()['id']}"
    assert world["pa"].patch(tara, json={**fix, "display_label": "TARA NAIK"}).status_code == 200
    other_address = world["pa"].post(url, json={**body, "email": "tara.n@example.org"})
    assert other_address.status_code == 201, "the same name with another address"
    # The check is per project: elsewhere they are someone new there.
    elsewhere = world["root"].post(f"/api/v1/projects/{world['other'].id}/participants", json=body)
    assert elsewhere.status_code == 201, elsewhere.text
    assert world["pa"].get(url).json()["total"] == 3


def test_add_existing_offers_only_the_projects_dialects(world: dict[str, Any], db: Any) -> None:
    """PART-10: the list offers only people Add would take: the project's exact language and
    dialect pairs."""
    from app.modules.projects.models import ProjectLanguage

    root: Api = world["root"]
    source, target = world["other"].id, world["project"].id
    url = f"/api/v1/projects/{source}/participants"
    people = {}
    for name, dialect in (("Goan", "Goan"), ("Mangalorean", "Mangalorean"), ("Plain", "")):
        made = root.post(
            url,
            json={
                "display_label": name,
                "language_code": "kok",
                "dialect": dialect,
                "email": f"{name.lower()}@example.org",
            },
        )
        assert made.status_code == 201, made.text
        people[name] = made.json()["participant_code"]
    db.add(ProjectLanguage(project_id=target, language_code="kok", dialect="Goan"))
    db.commit()
    offered = root.get(f"/api/v1/projects/{target}/participants/link-candidates")
    assert offered.status_code == 200, offered.text
    assert [c["participant_code"] for c in offered.json()] == [people["Goan"]]
    added = root.post(
        f"/api/v1/projects/{target}/participants/link", json={"participant_code": people["Goan"]}
    )
    assert added.status_code == 201, added.text


def test_a_consent_link_sent_to_an_address_put_on_file_for_a_while_shows(
    world: dict[str, Any], db: Any, db_app: Any, new_api: Any, outbox: Any
) -> None:
    """SECB-02: staff can point a participant's email at their own mailbox, send the link, answer
    and put the address back. Every step names the address as a keyed fingerprint, so the log
    proves where the link went; the consent record names it masked."""
    from app.modules.participants import service as participants
    from tests.conftest import read_outbox

    pa: Api = world["pa"]
    pid = world["project"].id
    db.execute(update(Project).where(Project.id == pid).values(consent_text="I agree."))
    db.commit()
    real, staff = "esha.real@example.org", "pa.mailbox@example.org"
    made = pa.post(
        f"/api/v1/projects/{pid}/participants",
        json={"display_label": "Esha", "language_code": "hi", "email": real},
    )
    assert made.status_code == 201, made.text
    base = f"/api/v1/projects/{pid}/participants/{made.json()['id']}"
    plain = {"display_label": "Esha", "language_code": "hi"}
    assert pa.patch(base, json={**plain, "email": staff}).status_code == 200
    sent = pa.post(f"{base}/portal-link/email")
    assert sent.status_code == 200, sent.text
    [mail] = [m for m in read_outbox(outbox) if f"To: {staff}" in m]
    token = mail.split("/portal#", 1)[1].split()[0]
    visitor: Api = new_api()  # no session: a participant has no account
    visitor.client.get("/api/v1/auth/csrf")
    given = visitor.post(
        "/api/v1/portal/consent", json={"decision": "GIVEN"}, headers={"X-Portal-Token": token}
    )
    assert given.status_code == 200, given.text
    assert pa.patch(base, json={**plain, "email": real}).status_code == 200

    settings = db_app.state.settings
    real_fp = participants.address_fingerprint(settings, real)
    staff_fp = participants.address_fingerprint(settings, staff)
    db.expire_all()

    def entries(action: str) -> list[AuditLog]:
        return list(
            db.scalars(
                select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at)
            )
        )

    away, back = entries("participant.corrected")
    assert f'"email": "{real_fp}"' in (away.before_summary or "")
    assert f'"email": "{staff_fp}"' in (away.after_summary or "")
    assert f'"email": "{real_fp}"' in (back.after_summary or "")
    assert [e.after_summary for e in entries("participant.portal_link_emailed")][-1] == (
        f'{{"to": "{staff_fp}"}}'
    )
    [answer] = entries("consent.self_recorded")
    assert f'"emailed_to": "{staff_fp}"' in (answer.after_summary or "")
    for entry in db.scalars(select(AuditLog)):
        text = (entry.before_summary or "") + (entry.after_summary or "")
        assert real not in text, entry.action
        assert staff not in text, entry.action
    history = pa.get(f"{base}/consent").json()
    assert history[0]["note"].endswith("(link emailed to pa•••@example.org)")


def test_delete_removes_personal_data_and_is_blocked_by_open_tasks(world: dict[str, Any]) -> None:
    pid = world["project"].id
    a = make_participant(world["pa"], pid, "Asha", "+919876543210")
    b = make_participant(world["pa"], pid, "Bina", "+919876543211")
    task = (
        world["pa"]
        .post(
            "/api/v1/tasks",
            json={
                "project_id": str(pid),
                "recording_mode": "FACE_TO_FACE",
                "participant_a_id": a["id"],
                "participant_b_id": b["id"],
            },
        )
        .json()
    )
    blocked = world["pa"].post(
        f"/api/v1/projects/{pid}/participants/{a['id']}/delete",
        json={"reason": "Asked to be removed"},
    )
    assert blocked.json()["error"]["code"] == "PARTICIPANT_IN_OPEN_TASK"
    world["pa"].post(
        f"/api/v1/tasks/{task['id']}/transition",
        json={"to": "CANCELLED", "reason_code": "CLIENT_REQUEST"},
    )
    gone = (
        world["pa"]
        .post(
            f"/api/v1/projects/{pid}/participants/{a['id']}/delete",
            json={"reason": "Asked to be removed"},
        )
        .json()
    )
    assert gone["deleted"] is True
    assert gone["phone"] is None
    assert gone["display_label"].startswith("Deleted participant")
    assert world["pa"].get(f"/api/v1/projects/{pid}/participants").json()["total"] == 1


def test_contact_export_needs_its_own_permission(world: dict[str, Any]) -> None:
    pid = world["project"].id
    make_participant(world["pa"], pid, "=cmd()", "+919876543210")
    assert world["pa"].get(f"/api/v1/projects/{pid}/participants/export").status_code == 403
    response = world["root"].get(f"/api/v1/projects/{pid}/participants/export")
    assert response.status_code == 200
    assert "+919876543210" in response.text
    assert "'=cmd()" in response.text


def test_consent_is_separate_history_and_access_controlled(world: dict[str, Any], db: Any) -> None:
    """The consent history lists the participant's own answers and, from before D-129, the
    consent a moderator noted for a task; only for the people who may see it."""
    pid = world["project"].id
    a = make_participant(world["pa"], pid, "Asha", "+919876543210")
    b = make_participant(world["pa"], pid, "Bina", "+919876543211")
    task = (
        world["pa"]
        .post(
            "/api/v1/tasks",
            json={
                "project_id": str(pid),
                "recording_mode": "TELEPHONY",
                "participant_a_id": a["id"],
                "participant_b_id": b["id"],
            },
        )
        .json()
    )
    world["pa"].post(
        f"/api/v1/tasks/{task['id']}/assign", json={"user_id": str(world["mod_user"].id)}
    )
    db.add(
        ConsentRecord(
            participant_id=uuid.UUID(a["id"]),
            project_id=pid,
            task_id=uuid.UUID(task["id"]),
            status="WITHDRAWN",
            method="VERBAL_RECORDED",
            policy_version="1",
            captured_by=world["mod_user"].id,
        )
    )
    db.commit()
    history = world["pa"].get(f"/api/v1/projects/{pid}/participants/{a['id']}/consent").json()
    assert [(h["status"], h["method"]) for h in history] == [
        ("WITHDRAWN", "VERBAL_RECORDED"),
        ("GIVEN", "DIGITAL"),
    ]
    assert history[0]["policy_version"] == "1"
    assert history[0]["captured_by"] == str(world["mod_user"].id)
    assert history[1]["captured_by"] is None, "their own answer"
    on_task = world["mod"].get(f"/api/v1/projects/{pid}/participants/{a['id']}/consent")
    assert on_task.status_code == 200, "the moderator of an open task with them"
    assert (
        world["qc"].get(f"/api/v1/projects/{pid}/participants/{a['id']}/consent").status_code == 403
    )
    assert (
        world["cv"].get(f"/api/v1/projects/{pid}/participants/{a['id']}/consent").status_code == 403
    )


def test_link_existing_participant_to_another_project(world: dict[str, Any], db: Any) -> None:
    from app.modules.projects.models import ProjectMembership

    p = make_participant(world["pa"], world["project"].id, "Asha", "+919876543210")
    db.add(ProjectMembership(user_id=world["mod_user"].id, project_id=world["other"].id))
    db.commit()
    root: Api = world["root"]
    linked = root.post(
        f"/api/v1/projects/{world['other'].id}/participants/link",
        json={"participant_code": p["participant_code"]},
    )
    assert linked.status_code == 201
    again = root.post(
        f"/api/v1/projects/{world['other'].id}/participants/link",
        json={"participant_code": p["participant_code"]},
    )
    assert again.json()["error"]["code"] == "ALREADY_LINKED"
    assert (
        world["pa"]
        .post(
            f"/api/v1/projects/{world['other'].id}/participants/link",
            json={"participant_code": p["participant_code"]},
        )
        .status_code
        == 404
    )
    # D-088: once shared, an admin of only one of the projects can no longer change or remove the
    # participant for both; a Super Admin (who manages both) still can.
    base = f"/api/v1/projects/{world['project'].id}/participants/{p['id']}"
    edit = {"display_label": "Asha R", "language_code": "hi"}
    assert world["pa"].patch(base, json=edit).json()["error"]["code"] == "SHARED_PARTICIPANT"
    gone = world["pa"].post(f"{base}/delete", json={"reason": "test"})
    assert gone.json()["error"]["code"] == "SHARED_PARTICIPANT"
    assert root.patch(base, json=edit).status_code == 200


def test_existing_participants_can_be_found_and_added_to_another_project(
    world: dict[str, Any], db: Any
) -> None:
    """D-090: add someone who already exists instead of creating them again."""
    from app.modules.projects.models import ProjectMembership

    root: Api = world["root"]
    pa: Api = world["pa"]
    voice, other = world["project"].id, world["other"].id
    p = make_participant(pa, voice, "Asha")
    q = make_participant(root, other, "Quinn")

    def candidates(api: Api, project_id: Any, search: str = "") -> list[str]:
        got = api.get(f"/api/v1/projects/{project_id}/participants/link-candidates?search={search}")
        assert got.status_code == 200, got.text
        return [c["participant_code"] for c in got.json()]

    assert p["participant_code"] in candidates(root, other)
    assert q["participant_code"] not in candidates(root, other), "already in that project"
    assert candidates(pa, voice) == [], "nobody from a project the caller does not manage"
    assert world["mod"].get(
        f"/api/v1/projects/{voice}/participants/link-candidates"
    ).status_code == (403)
    db.add(ProjectMembership(user_id=pa_user_id(db), project_id=other))
    db.commit()
    assert candidates(pa, voice) == [q["participant_code"]]
    assert candidates(pa, voice, "quin") == [q["participant_code"]]
    assert candidates(pa, voice, "zzz") == []
    added = pa.post(
        f"/api/v1/projects/{voice}/participants/link",
        json={"participant_code": q["participant_code"]},
    )
    assert added.status_code == 201, added.text
    assert candidates(pa, voice) == []


def pa_user_id(db: Any) -> Any:
    from sqlalchemy import select

    from app.modules.auth.models import User

    return db.scalar(select(User.id).where(User.email == "pa@example.org"))
