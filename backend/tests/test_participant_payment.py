"""Bank details and UPI ID on the participant form (D-176): a project needs one or the other for
each person added (on unless its admins turn it off on the Rules tab); they are checked as typed,
stored encrypted and never written to the audit log; people who manage participants and the
moderator who added the person see them whole, another moderator on a task with them sees the
last four digits; the Payments download carries them, to pay from.

Requirements: PART-008, PART-009, PART-012, EXP-007
"""

from __future__ import annotations

import csv
import io
import uuid
from typing import Any

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select, update

from app import cli
from app.core.errors import AppError
from app.modules.audit.models import AuditLog
from app.modules.auth.security import FieldCipher
from app.modules.participants import payment
from app.modules.participants.models import Participant, ParticipantProjectLink
from app.modules.participants.payment import PaymentDetails
from app.modules.projects.models import Project
from tests.conftest import (
    SPEAKER_DETAILS,
    TEST_FERNET_KEY,
    Api,
    build_settings,
    email_for,
    make_participant,
    make_project,
    make_user,
)

pytestmark = pytest.mark.db

BANK = {"account_holder": " Bala  Devi ", "account_number": "1234 5678 9012", "ifsc": "sbin0001234"}
UPI = {"upi_id": "bala.d@okaxis"}
WHOLE = {
    "account_holder": "Bala Devi",
    "account_number": "123456789012",
    "ifsc": "SBIN0001234",
    "upi_id": "bala.d@okaxis",
    "masked": False,
    "upi_masked": False,
}
SECRETS = ("123456789012", "SBIN0001234", "bala.d@okaxis", "Bala Devi")


@pytest.fixture
def world(db: Any, db_app: Any, new_api: Any) -> dict[str, Any]:
    """A project that needs bank details or a UPI ID, with a Super Admin, a Project Admin, two
    moderators and a QC Executive, each signed in."""
    project = make_project(db, "PAY", payment_details_required=True)
    apis: dict[str, Api] = {}
    ids: dict[str, str] = {}
    for name, role in (
        ("sa", "SUPER_ADMIN"),
        ("pa", "PROJECT_ADMIN"),
        ("ravi", "MODERATOR"),
        ("meena", "MODERATOR"),
        ("qc", "QC_EXECUTIVE"),
    ):
        user = make_user(
            db, f"{name}@example.org", [role], projects=[project], adds_participants=True
        )
        ids[name] = str(user.id)
        api = new_api()
        assert api.login(f"{name}@example.org").status_code == 200
        apis[name] = api
    return {"db": db, "app": db_app, "project": project, "ids": ids, **apis}


def _base(project: Any) -> str:
    return f"/api/v1/projects/{project.id}/participants"


def _error(response: Any) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def _audit_text(db: Any) -> str:
    return " ".join(f"{a.before_summary} {a.after_summary}" for a in db.scalars(select(AuditLog)))


def test_the_details_are_checked_as_typed() -> None:
    assert payment.clean(" Bala  Devi ", "1234 5678-9012", "sbin0001234", "") == PaymentDetails(
        "Bala Devi", "123456789012", "SBIN0001234", ""
    )
    assert payment.clean(None, None, None, " bala.d@ybl ") == PaymentDetails(upi_id="bala.d@ybl")
    assert payment.clean("", "", "", "").empty
    wrong = (
        (("Bala", "123456789012", "", ""), "ifsc"),
        (("", "123456789012", "SBIN0001234", ""), "account_holder"),
        (("Bala", "", "SBIN0001234", ""), "account_number"),
        (("Bala", "12345678", "SBIN0001234", ""), "account_number"),
        (("Bala", "1234567890123456789", "SBIN0001234", ""), "account_number"),
        (("Bala", "12345678A012", "SBIN0001234", ""), "account_number"),
        (("Bala", "123456789012", "SBIN1001234", ""), "ifsc"),
        (("Bala", "123456789012", "SBI0001234", ""), "ifsc"),
        (("B" * 101, "123456789012", "SBIN0001234", ""), "account_holder"),
        (("", "", "", "bala"), "upi_id"),
        (("", "", "", "bala@"), "upi_id"),
        (("", "", "", "b@okaxis"), "upi_id"),
        (("", "", "", "ba la@okaxis"), "upi_id"),
    )
    for given, field in wrong:
        with pytest.raises(AppError) as caught:
            payment.clean(*given)
        assert (caught.value.code, caught.value.details) == (
            "INVALID_PAYMENT_DETAILS",
            [{"field": field}],
        ), given
    shown = payment.masked(PaymentDetails("Bala Devi", "123456789012", "SBIN0001234", "bala.d@ok"))
    assert shown == PaymentDetails(account_number="••••9012", upi_id="ba••••@ok")


def test_each_person_needs_bank_details_or_a_upi_id(world: dict[str, Any]) -> None:
    project, db, pa = world["project"], world["db"], world["pa"]
    body = {
        "display_label": "Asha",
        "language_code": "hi",
        "email": email_for("Asha"),
        **SPEAKER_DETAILS,
    }
    assert _error(pa.post(_base(project), json=body)) == (422, "PAYMENT_DETAILS_REQUIRED")
    half = pa.post(_base(project), json={**body, "account_number": "123456789012"})
    assert _error(half) == (422, "INVALID_PAYMENT_DETAILS")
    assert half.json()["error"]["details"] == [{"field": "account_holder"}]
    # Either is enough; a moderator adding their own person needs them too.
    asha = make_participant(pa, project.id, "Asha", payment={"upi_id": "asha@ybl"})
    assert asha["has_payment_details"] is True
    assert asha["payment"] == {
        "account_holder": "",
        "account_number": "",
        "ifsc": "",
        "upi_id": "asha@ybl",
        "masked": False,
        "upi_masked": False,
    }
    refused = world["ravi"].post(
        _base(project),
        json={**body, "display_label": "Bala", "email": email_for("Bala")},
    )
    assert _error(refused) == (422, "PAYMENT_DETAILS_REQUIRED")
    bala = make_participant(world["ravi"], project.id, "Bala", payment={**BANK, **UPI})
    assert bala["payment"] == WHOLE
    # Stored encrypted; the audit log says they were given, never what they are.
    stored = db.scalar(select(Participant.payment_enc).where(Participant.id == bala["id"]))
    assert stored
    for secret in SECRETS:
        assert secret not in stored
        assert secret not in _audit_text(db)
    created = db.scalar(
        select(AuditLog.after_summary).where(
            AuditLog.action == "participant.created", AuditLog.entity_id == bala["id"]
        )
    )
    assert '"has_payment_details": true' in (created or "")


def test_admins_and_the_moderator_who_added_them_see_them_whole_others_masked(
    world: dict[str, Any],
) -> None:
    project, base = world["project"], _base(world["project"])
    bala = make_participant(world["ravi"], project.id, "Bala", payment={**BANK, **UPI})
    anil = make_participant(world["ravi"], project.id, "Anil", payment={"upi_id": "anil@ybl"})
    for who in ("ravi", "pa", "sa"):
        api = world[who]
        assert api.get(f"{base}/{bala['id']}").json()["payment"] == WHOLE, who
        listed = {p["id"]: p for p in api.get(base).json()["items"]}
        assert listed[bala["id"]]["payment"] == WHOLE, who
    # Another moderator given a task with them sees who they are, and the last four digits.
    task = world["pa"].post(
        "/api/v1/tasks",
        json={
            "project_id": str(project.id),
            "recording_mode": "FACE_TO_FACE",
            "participant_a_id": bala["id"],
            "participant_b_id": anil["id"],
            "moderator_id": world["ids"]["meena"],
        },
    )
    assert task.status_code == 201, task.text
    seen = world["meena"].get(f"{base}/{bala['id']}")
    assert seen.status_code == 200, seen.text
    assert seen.json()["display_label"] == "Bala"
    assert seen.json()["payment"] == {
        "account_holder": "",
        "account_number": "••••9012",
        "ifsc": "",
        "upi_id": "ba••••@okaxis",
        "masked": True,
        "upi_masked": False,
    }
    for secret in SECRETS:
        assert secret not in seen.text
    # Someone who does not see the person's name sees nothing of them.
    qc = world["qc"].get(f"{base}/{bala['id']}")
    for secret in (*SECRETS, "9012"):
        assert secret not in qc.text


def test_a_moderator_moved_to_another_role_no_longer_has_their_people(
    world: dict[str, Any],
) -> None:
    """D-187 (security audit 2026-12-08): a moderator moved to QC, SQC or Client Viewer kept the
    people they had added, and saw their bank details whole. Their people go back to the
    project's admins, and a person still marked as theirs counts only while they moderate."""
    project, base, db = world["project"], _base(world["project"]), world["db"]
    ravi = world["ids"]["ravi"]
    bala = make_participant(world["ravi"], project.id, "Bala", payment={**BANK, **UPI})
    assert world["ravi"].get(f"{base}/{bala['id']}").json()["payment"] == WHOLE
    moved = world["sa"].put(f"/api/v1/users/{ravi}/roles", json={"roles": ["QC_EXECUTIVE"]})
    assert moved.status_code == 200, moved.text

    def nothing_seen() -> None:
        for url in (f"{base}/{bala['id']}", f"{base}/{bala['id']}/details"):
            answer = world["ravi"].get(url)
            for secret in (*SECRETS, "9012"):
                assert secret not in answer.text, url

    nothing_seen()
    db.expire_all()
    mine = select(ParticipantProjectLink.added_by_moderator_id).where(
        ParticipantProjectLink.participant_id == uuid.UUID(bala["id"])
    )
    assert db.scalar(mine) is None  # the admins' again
    changed = db.scalars(
        select(AuditLog.after_summary)
        .where(AuditLog.action == "user.roles_changed", AuditLog.entity_id == ravi)
        .order_by(AuditLog.created_at.desc())
    ).first()
    assert '"participants_returned": 1' in (changed or "")
    # A link that still names them gives them nothing while they are not a moderator.
    db.execute(
        update(ParticipantProjectLink)
        .where(ParticipantProjectLink.participant_id == uuid.UUID(bala["id"]))
        .values(added_by_moderator_id=uuid.UUID(ravi))
    )
    db.commit()
    nothing_seen()


def test_a_upi_id_holding_a_phone_number_is_kept_where_the_phone_is(
    world: dict[str, Any],
) -> None:
    """D-187 (security audit 2026-12-08): a UPI ID is often the phone number (9876543210@ybl).
    Where the project shows phone numbers to its admins only, the moderator a person was given to
    saw the bank details whole (D-184), the number the phone rule hides with them. Now that UPI
    ID shows its bank only; the bank account stays whole, as the owner decided. Masked views no
    longer show two digits of it either."""
    project, base, db = world["project"], _base(world["project"]), world["db"]
    numbered = {**BANK, "upi_id": "9876543210@ybl"}
    chitra = make_participant(world["pa"], project.id, "Chitra", payment=numbered)
    given = world["pa"].put(
        f"{base}/{chitra['id']}/moderator", json={"moderator_id": world["ids"]["ravi"]}
    )
    assert given.status_code == 200, given.text
    expected = {**WHOLE, "upi_id": "••••@ybl", "upi_masked": True}
    assert world["ravi"].get(f"{base}/{chitra['id']}").json()["payment"] == expected
    listed = world["ravi"].get(base)
    assert "9876543210" not in listed.text
    assert world["pa"].get(f"{base}/{chitra['id']}").json()["payment"]["upi_id"] == (
        "9876543210@ybl"
    )
    # Where the project shows the phone to the person's moderator, the UPI ID is whole too.
    db.execute(
        update(Project)
        .where(Project.id == project.id)
        .values(phone_visibility_policy="ASSIGNED_MODERATOR")
    )
    db.commit()
    shown = world["ravi"].get(f"{base}/{chitra['id']}").json()["payment"]
    assert (shown["upi_id"], shown["upi_masked"]) == ("9876543210@ybl", False)
    # Someone who sees the details in part sees the bank only, never digits of the number.
    part = payment.masked(PaymentDetails(account_number="123456789012", upi_id="9876543210@ybl"))
    assert part == PaymentDetails(account_number="••••9012", upi_id="••••@ybl")
    assert payment.masked(PaymentDetails(upi_id="bala.d@okaxis")).upi_id == "ba••••@okaxis"


def test_a_correction_keeps_or_replaces_them_and_asks_for_them_when_missing(
    world: dict[str, Any],
) -> None:
    project, db, pa = world["project"], world["db"], world["pa"]
    bala = make_participant(pa, project.id, "Bala", payment=BANK)
    url = f"{_base(project)}/{bala['id']}"
    kept = pa.patch(url, json={"display_label": "Bala D", "language_code": "hi"})
    assert kept.status_code == 200, kept.text
    assert kept.json()["payment"]["account_number"] == "123456789012"
    # Any of the four sent replaces them all: here the bank details go and the UPI ID stays.
    by_upi = pa.patch(
        url,
        json={
            "display_label": "Bala D",
            "language_code": "hi",
            "account_holder": "",
            "account_number": "",
            "ifsc": "",
            **UPI,
        },
    )
    assert by_upi.status_code == 200, by_upi.text
    assert (by_upi.json()["payment"]["account_number"], by_upi.json()["payment"]["upi_id"]) == (
        "",
        "bala.d@okaxis",
    )
    none = pa.patch(url, json={"display_label": "Bala D", "language_code": "hi", "upi_id": ""})
    assert _error(none) == (422, "PAYMENT_DETAILS_REQUIRED")
    changes = [
        a.after_summary or ""
        for a in db.scalars(
            select(AuditLog)
            .where(AuditLog.action == "participant.corrected", AuditLog.entity_id == bala["id"])
            .order_by(AuditLog.created_at, AuditLog.id)
        )
    ]
    assert ['"payment_details_changed": true' in c for c in changes] == [False, True]
    for secret in SECRETS:
        assert secret not in _audit_text(db)
    # Someone saved without them gets them with their next correction.
    db.execute(update(Participant).where(Participant.id == bala["id"]).values(payment_enc=None))
    db.commit()
    again = pa.patch(url, json={"display_label": "Bala D", "language_code": "hi"})
    assert _error(again) == (422, "PAYMENT_DETAILS_REQUIRED")
    # Removing the person removes them.
    gone = pa.post(f"{url}/delete", json={"reason": "left the study"})
    assert gone.status_code == 200, gone.text
    db.expire_all()
    assert db.get(Participant, uuid.UUID(bala["id"])).payment_enc is None


def test_the_rule_is_a_project_setting_on_unless_turned_off(world: dict[str, Any]) -> None:
    sa = world["sa"]
    one_type = {"allows_telephony": False, "allows_face_to_face": True}
    made = sa.post("/api/v1/projects", json={"name": "Paid", **one_type})
    assert made.status_code == 201, made.text
    assert made.json()["payment_details_required"] is True
    pid = made.json()["id"]
    off = sa.patch(
        f"/api/v1/projects/{pid}",
        json={"name": "Paid", **one_type, "payment_details_required": False},
    )
    assert off.status_code == 200, off.text
    assert off.json()["payment_details_required"] is False
    # A save that leaves it out (an older page) keeps it as it is.
    kept = sa.patch(f"/api/v1/projects/{pid}", json={"name": "Paid again", **one_type})
    assert kept.json()["payment_details_required"] is False
    asha = make_participant(sa, pid, "Asha")
    assert (asha["has_payment_details"], asha["payment"]) == (False, None)


def test_a_file_of_people_carries_their_bank_details_or_upi_ids(world: dict[str, Any]) -> None:
    project, pa = world["project"], world["pa"]
    rows = [
        "name,email,language,account_holder,account_number,ifsc,upi_id",
        f"Asha,{email_for('Asha')},hi,Asha K,123456789012,SBIN0001234,",
        f"Bala,{email_for('Bala')},hi,,,,bala@ybl",
        f"Chitra,{email_for('Chitra')},hi,,,,",
        f"Dev,{email_for('Dev')},hi,Dev,12,SBIN0001234,",
    ]
    done = pa.post(f"{_base(project)}/import", json={"csv": "\n".join(rows), "confirm": True})
    assert done.status_code == 200, done.text
    results = done.json()["rows"]
    assert [r["ok"] for r in results] == [True, True, False, False]
    assert results[2]["message"] == payment.REQUIRED
    assert results[3]["message"] == "Account number: 9 to 18 digits."
    people = {p["participant_code"]: p for p in pa.get(_base(project)).json()["items"]}
    assert people[results[0]["participant_code"]]["payment"]["ifsc"] == "SBIN0001234"
    assert people[results[1]["participant_code"]]["payment"]["upi_id"] == "bala@ybl"


def test_the_payments_download_has_them_to_pay_from(world: dict[str, Any]) -> None:
    project, sa = world["project"], world["sa"]
    make_participant(sa, project.id, "Bala", payment={**BANK, **UPI})
    # No approved work yet, so no rows: tests/test_payments.py checks the values in them.
    header = sa.get("/api/v1/payments/participants/export", params={"project_id": str(project.id)})
    assert header.status_code == 200, header.text
    first = next(csv.reader(io.StringIO(header.content.decode("utf-8-sig"))))
    assert first[-4:] == ["account_holder", "account_number", "ifsc", "upi_id"]


def test_a_new_encryption_key_takes_them_along(world: dict[str, Any]) -> None:
    project, db = world["project"], world["db"]
    bala = make_participant(world["pa"], project.id, "Bala", payment={**BANK, **UPI})
    new_key = Fernet.generate_key().decode()
    url = world["app"].state.settings.database_url.get_secret_value()
    counts = cli.rotate_keys(
        build_settings(database_url=url, data_encryption_key=f"{new_key},{TEST_FERNET_KEY}")
    )
    assert counts["participant bank details"] == 1
    db.expire_all()
    stored = db.get(Participant, uuid.UUID(bala["id"])).payment_enc
    assert payment.read(FieldCipher(new_key), stored).account_number == "123456789012"
