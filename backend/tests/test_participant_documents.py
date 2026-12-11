"""Consent online or by upload, and participants' scanned documents (D-144): the project option,
the signed consent form and the address proof (upload, replace, history, view links), the file
checks and the size limit, the one consent rule for tasks, calls and recording, who may do what,
and what removing a participant does to the files.

Requirements: PART-006, PART-008, PART-009, PART-016, SEC-001, SEC-006, SEC-010, STOR-005, PROJ-001
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from sqlalchemy import select

from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.participants import consent, documents
from app.modules.participants.models import ParticipantDocument
from app.modules.recordings import service as recordings
from tests.conftest import (
    Api,
    build_settings,
    make_participant,
    make_project,
    make_user,
    read_outbox,
    set_status,
)

pytestmark = pytest.mark.db
BUCKET = "ccp-docs"
ROOT = Path(__file__).resolve().parents[2]
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
# Complete files: the upload checks what follows the first bytes too (D-160).
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64 + b"\xff\xd9"
PNG = (
    b"\x89PNG\r\n\x1a\n"
    + b"\x00\x00\x00\x0dIHDR"
    + b"\x00" * 13
    + b"\x00" * 4
    + b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


@pytest.fixture
def app(migrated_db: str, s3: Any, outbox: Path) -> Any:
    return create_app(
        build_settings(
            database_url=migrated_db,
            email_file_dir=str(outbox),
            storage_bucket=BUCKET,
            storage_access_key_id="test-key",
            storage_secret_access_key="test-secret",
        )
    )


@pytest.fixture
def world(app: Any) -> Iterator[dict[str, Any]]:
    """An Upload project (KOK) with its admin, two moderators, a QC Executive and a Client Viewer,
    and an Online project (ONL) with an admin of its own."""
    clients: list[TestClient] = []

    def api(email: str) -> Api:
        client = TestClient(app)
        clients.append(client)
        a = Api(client)
        assert a.login(email).status_code == 200
        return a

    with app.state.session_factory() as db:
        kok = make_project(db, "KOK")
        kok.consent_mode = "UPLOAD"
        onl = make_project(db, "ONL")
        db.commit()
        users = {
            "pa": make_user(db, "pa@example.org", ["PROJECT_ADMIN"], projects=[kok]),
            "mod": make_user(db, "mod@example.org", ["MODERATOR"], projects=[kok]),
            "mod2": make_user(db, "mod2@example.org", ["MODERATOR"], projects=[kok]),
            "qc": make_user(db, "qc@example.org", ["QC_EXECUTIVE"], projects=[kok]),
            "qc2": make_user(db, "qc2@example.org", ["QC_EXECUTIVE"], projects=[kok]),
            "cv": make_user(db, "cv@example.org", ["CLIENT_VIEWER"], projects=[kok]),
            "opa": make_user(db, "opa@example.org", ["PROJECT_ADMIN"], projects=[onl]),
        }
        yield {
            "app": app,
            "db": db,
            "kok": kok,
            "onl": onl,
            "users": users,
            "api": api,
            "pa": api("pa@example.org"),
        }
    for c in clients:
        c.close()


def docs_url(project_id: Any, participant_id: Any) -> str:
    return f"/api/v1/projects/{project_id}/participants/{participant_id}/documents"


def put(
    api: Api,
    project_id: Any,
    participant_id: Any,
    kind: str,
    data: bytes,
    name: str = "scan.pdf",
    content_type: str = "application/pdf",
) -> Any:
    return api.post(
        f"{docs_url(project_id, participant_id)}/{kind}",
        json=None,
        content=data,
        headers={"Content-Type": content_type, "X-File-Name": name},
    )


def new_task(world: dict[str, Any], a: Any, b: Any) -> Any:
    return world["pa"].post(
        "/api/v1/tasks",
        json={
            "project_id": str(world["kok"].id),
            "recording_mode": "FACE_TO_FACE",
            "participant_a_id": a["id"],
            "participant_b_id": b["id"],
        },
    )


def signed_pair(world: dict[str, Any], *, proofs: bool = True) -> tuple[Any, Any]:
    """Two participants of the Upload project, each with a signed consent form uploaded (and an
    address proof, which calling and recording wait for there too, D-175)."""
    kok = world["kok"].id
    a = make_participant(world["pa"], kok, "Asha", agreed=False)
    b = make_participant(world["pa"], kok, "Bina", agreed=False)
    for p in (a, b):
        assert put(world["pa"], kok, p["id"], "consent-form", PDF).status_code == 201
        if proofs:
            assert put(world["pa"], kok, p["id"], "address-proof", JPEG).status_code == 201
    return a, b


def task_with_staff(world: dict[str, Any]) -> tuple[Any, Any, Any]:
    """A task of the Upload project with its moderator (mod) and QC Executive (qc)."""
    a, b = signed_pair(world)
    task = new_task(world, a, b).json()
    users = world["users"]
    assigned = world["pa"].post(
        f"/api/v1/tasks/{task['id']}/assign", json={"user_id": str(users["mod"].id)}
    )
    assert assigned.status_code == 200, assigned.text
    qc = world["pa"].post(
        f"/api/v1/tasks/{task['id']}/assign-qc", json={"user_id": str(users["qc"].id)}
    )
    assert qc.status_code == 200, qc.text
    return task, a, b


def audits(db: Any, action: str) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


# ---------------------------------------------------------------- the project option


def test_projects_take_consent_online_unless_made_upload_and_it_never_changes(
    world: dict[str, Any],
) -> None:
    """Chosen when the project is made (D-173): left out it is ONLINE; a save that sends another
    is refused, and one that leaves it out keeps the project's own."""
    pa, db = world["pa"], world["db"]
    sa_email = "sa@example.org"
    make_user(db, sa_email, ["SUPER_ADMIN"])
    sa = world["api"](sa_email)
    new = {"allows_telephony": True, "allows_face_to_face": False}
    made = sa.post("/api/v1/projects", json={"name": "New", **new})
    assert made.status_code == 201, made.text
    assert made.json()["consent_mode"] == "ONLINE"
    signed = sa.post("/api/v1/projects", json={"name": "Signed", **new, "consent_mode": "UPLOAD"})
    assert signed.status_code == 201, signed.text
    assert signed.json()["consent_mode"] == "UPLOAD"
    [created] = [
        e for e in audits(db, "project.created") if str(e.project_id) == signed.json()["id"]
    ]
    assert '"consent_mode": "UPLOAD"' in (created.after_summary or "")
    project = pa.get(f"/api/v1/projects/{world['kok'].id}").json()
    assert project["consent_mode"] == "UPLOAD"
    body = {
        k: project[k]
        for k in (
            "name",
            "description",
            "allows_telephony",
            "allows_face_to_face",
            "phone_visibility_policy",
            "consent_policy_version",
            "consent_text",
        )
    }
    address = f"/api/v1/projects/{world['kok'].id}"
    bad = pa.patch(address, json={**body, "consent_mode": "PAPER"})
    assert bad.status_code == 422
    refused = pa.patch(address, json={**body, "consent_mode": "ONLINE"})
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["code"] == "SET_AT_CREATION"
    assert refused.json()["error"]["details"] == [{"field": "consent_mode"}]
    for same in ({**body, "consent_mode": "UPLOAD"}, {**body, "description": "Left out"}):
        saved = pa.patch(address, json=same)
        assert saved.status_code == 200, saved.text
        assert saved.json()["consent_mode"] == "UPLOAD"
    assert audits(db, "project.updated")  # the description changed


def test_nothing_is_emailed_in_an_upload_project(world: dict[str, Any], outbox: Path) -> None:
    pa, kok = world["pa"], world["kok"].id
    world["kok"].consent_text = "Please agree."
    world["db"].commit()
    added = pa.post(
        f"/api/v1/projects/{kok}/participants",
        json={
            "display_label": "Asha",
            "language_code": "hi",
            "email": "asha@example.org",
        },
    )
    assert added.status_code == 201, added.text
    assert added.json()["consent_email"] == consent.BY_UPLOAD
    assert added.json()["has_consent_form"] is False
    pid = added.json()["id"]
    again = pa.post(f"/api/v1/projects/{kok}/participants/{pid}/portal-link/email")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "CONSENT_BY_UPLOAD"
    bulk = pa.post(
        f"/api/v1/projects/{kok}/participants/bulk",
        json={"action": "send_consent", "participant_ids": [pid]},
    )
    assert bulk.status_code == 409
    assert bulk.json()["error"]["code"] == "CONSENT_BY_UPLOAD"
    imported = pa.post(
        f"/api/v1/projects/{kok}/participants/import",
        json={"csv": "name,phone,email,language\nBina,,bina@example.org,hi\n", "confirm": True},
    )
    assert imported.status_code == 200, imported.text
    assert consent.BY_UPLOAD in imported.json()["rows"][0]["message"]
    assert read_outbox(outbox) == []


# ---------------------------------------------------------------- upload, replace, view


def test_a_signed_form_is_stored_privately_and_replacing_it_keeps_the_history(
    world: dict[str, Any], s3: Any
) -> None:
    pa, db, kok = world["pa"], world["db"], world["kok"].id
    p = make_participant(pa, kok, "Asha", agreed=False)
    first = put(pa, kok, p["id"], "consent-form", PDF, name="Asha%20form.pdf")
    assert first.status_code == 201, first.text
    out = first.json()
    assert out["kind"] == "CONSENT_FORM"
    assert out["file_name"] == "Asha form.pdf"
    assert out["content_type"] == "application/pdf"
    assert out["size_bytes"] == len(PDF)
    assert out["uploaded_by"] == "pa"
    assert out["replaced_at"] is None
    stored = db.get(ParticipantDocument, uuid.UUID(out["id"]))
    body = s3.get_object(Bucket=BUCKET, Key=stored.storage_key)
    assert body["Body"].read() == PDF
    assert body["ContentType"] == "application/pdf"
    assert stored.storage_key.startswith("documents/")
    assert "Asha" not in stored.storage_key

    second = put(pa, kok, p["id"], "consent-form", JPEG, name="photo.jpg", content_type="image/png")
    assert second.status_code == 201, second.text
    assert second.json()["content_type"] == "image/jpeg"  # from the bytes, not the browser
    listed = pa.get(docs_url(kok, p["id"])).json()
    assert listed["consent_mode"] == "UPLOAD"
    assert listed["consent_form"]["id"] == second.json()["id"]
    assert [d["id"] for d in listed["earlier"]] == [out["id"]]
    assert listed["earlier"][0]["replaced_by"] == "pa"
    assert listed["earlier"][0]["replaced_at"] is not None
    assert listed["may_upload_consent_form"]
    assert listed["may_upload_address_proof"]
    assert listed["max_bytes"] == documents.MAX_DOCUMENT_BYTES
    db.expire_all()
    current = db.scalars(
        select(ParticipantDocument).where(ParticipantDocument.replaced_at.is_(None))
    ).all()
    assert [d.id for d in current] == [uuid.UUID(second.json()["id"])]
    # The older file stays in storage for the record.
    assert s3.get_object(Bucket=BUCKET, Key=stored.storage_key)["Body"].read() == PDF

    [uploaded] = audits(db, "participant.document_uploaded")
    [replaced] = audits(db, "participant.document_replaced")
    assert uploaded.entity_id == out["id"]
    assert out["id"] in (replaced.before_summary or "")
    for entry in (uploaded, replaced):
        text = (entry.before_summary or "") + (entry.after_summary or "")
        assert "%PDF" not in text
        assert "JFIF" not in text
        assert "Asha" not in text
        assert "CONSENT_FORM" in text


def test_a_view_link_is_short_lived_opens_in_the_browser_and_is_audited(
    world: dict[str, Any],
) -> None:
    pa, db, kok = world["pa"], world["db"], world["kok"].id
    p = make_participant(pa, kok, "Asha", agreed=False)
    doc = put(pa, kok, p["id"], "address-proof", PNG, name="proof.png").json()
    link = pa.post(f"{docs_url(kok, p['id'])}/{doc['id']}/url")
    assert link.status_code == 200, link.text
    assert link.json()["expires_in"] == world["app"].state.settings.signed_url_seconds
    assert "X-Amz-Expires" in link.json()["url"]
    assert "attachment" not in link.json()["url"]
    [entry] = audits(db, "participant.document_view_link")
    assert entry.entity_id == doc["id"]
    assert "ADDRESS_PROOF" in (entry.after_summary or "")


def test_only_pdf_jpeg_and_png_are_taken_whatever_the_name_or_type_says(
    world: dict[str, Any],
) -> None:
    pa, kok = world["pa"], world["kok"].id
    p = make_participant(pa, kok, "Asha", agreed=False)
    for data, name, content_type in (
        (b"<html><script>alert(1)</script></html>", "form.pdf", "application/pdf"),
        (b"GIF89a" + b"\x00" * 20, "form.gif", "image/gif"),
        (b"PK\x03\x04" + b"\x00" * 20, "form.docx", "application/octet-stream"),
        (b"hello", "form.txt", "text/plain"),
    ):
        refused = put(pa, kok, p["id"], "consent-form", data, name, content_type)
        assert refused.status_code == 422, (name, refused.text)
        assert refused.json()["error"]["code"] == "INVALID_FILE_TYPE"
        assert "PDF, JPEG or PNG" in refused.json()["error"]["message"]
    empty = put(pa, kok, p["id"], "consent-form", b"")
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "INVALID_FILE"
    assert pa.get(docs_url(kok, p["id"])).json()["consent_form"] is None
    unknown = put(pa, kok, p["id"], "passport", PDF)
    assert unknown.status_code == 422


def test_ten_mb_is_taken_and_one_byte_more_is_refused(world: dict[str, Any]) -> None:
    pa, kok = world["pa"], world["kok"].id
    p = make_participant(pa, kok, "Asha", agreed=False)
    limit = documents.MAX_DOCUMENT_BYTES
    assert limit == 10 * 1024 * 1024
    biggest = PDF + b"\x00" * (limit - len(PDF))
    assert put(pa, kok, p["id"], "consent-form", biggest).status_code == 201
    too_big = put(pa, kok, p["id"], "consent-form", biggest + b"\x00")
    assert too_big.status_code == 413
    assert too_big.json()["error"]["message"] == documents.TOO_LARGE
    assert "10 MB" in documents.TOO_LARGE
    with pytest.raises(Exception, match="larger than 10 MB"):
        documents.file_type(biggest + b"\x00")
    # Other requests keep their own, smaller limit.
    json_too_big = pa.post(
        f"/api/v1/projects/{kok}/participants/import",
        json={"csv": "x" * (3 * 1024 * 1024), "confirm": False},
    )
    assert json_too_big.status_code == 413


def test_the_web_server_lets_the_site_use_the_camera_and_microphone() -> None:
    """D-181: `camera=()` made every browser refuse the camera before asking, so photos of
    signed forms (D-175) showed "blocked" on every phone."""
    conf = (ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    policy = re.search(r'add_header Permissions-Policy "([^"]*)"', conf)
    assert policy, "the web server names what the site may use"
    rules = dict(part.strip().split("=", 1) for part in policy.group(1).split(","))
    assert (rules["camera"], rules["microphone"], rules["geolocation"]) == (
        "(self)",
        "(self)",
        "()",
    )


def test_the_web_server_and_the_form_allow_the_same_10_mb() -> None:
    conf = (ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    block = re.search(r"documents/\(consent-form\|address-proof\)\$ \{(.*?)\}", conf, re.S)
    assert block, "nginx needs its own location for document uploads"
    size = re.search(r"client_max_body_size (\d+)m;", block.group(1))
    assert size
    assert int(size.group(1)) * 1024 * 1024 == documents.MAX_DOCUMENT_BYTES
    assert "client_max_body_size 9m;" in conf  # everything else stays as it was
    form = (ROOT / "frontend" / "src" / "api" / "work.ts").read_text(encoding="utf-8")
    mb = re.search(r"MAX_DOCUMENT_MB = (\d+);", form)
    assert mb
    assert int(mb.group(1)) * 1024 * 1024 == documents.MAX_DOCUMENT_BYTES


def test_a_consent_form_is_uploaded_only_where_the_project_takes_uploads(
    world: dict[str, Any],
) -> None:
    onl, db = world["onl"].id, world["db"]
    opa = world["api"]("opa@example.org")
    p = make_participant(opa, onl, "Ola", agreed=False)
    refused = put(opa, onl, p["id"], "consent-form", PDF)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "CONSENT_ONLINE"
    assert put(opa, onl, p["id"], "address-proof", PDF).status_code == 201
    listed = opa.get(docs_url(onl, p["id"])).json()
    assert listed["consent_mode"] == "ONLINE"
    assert listed["may_upload_consent_form"] is False
    assert listed["address_proof"] is not None
    row = opa.get(f"/api/v1/projects/{onl}/participants").json()["items"][0]
    assert row["has_address_proof"] is True
    assert row["has_consent_form"] is False
    assert db.scalar(select(ParticipantDocument.kind)) == "ADDRESS_PROOF"


# ---------------------------------------------------------------- consent that counts


def test_an_uploaded_form_is_consent_for_tasks(world: dict[str, Any]) -> None:
    pa, kok = world["pa"], world["kok"].id
    a, b = signed_pair(world, proofs=False)
    made = new_task(world, a, b)
    assert made.status_code == 201, made.text
    task = made.json()
    assert task["consent_mode"] == "UPLOAD"
    assert task["consent_missing"] == []
    assert task["address_proof_missing"] == ["A", "B"]
    # D-200: the camera asks for 2 pages of the address proof, page 2 optional.
    assert (task["address_proof_pages"], task["address_proof_pages_required"]) == (2, 1)
    for party in (task["participant_a"], task["participant_b"]):
        assert party["consent_status"] == "UPLOADED"
        assert party["may_record"] is True
        assert party["consent_at"] is not None
        assert party["consent_form"]["kind"] == "CONSENT_FORM"
        assert party["can_upload_consent_form"] is True
        assert party["has_address_proof"] is False
        assert party["can_upload_address_proof"] is True
    rows = pa.get(f"/api/v1/projects/{kok}/participants").json()["items"]
    assert {r["consent_status"] for r in rows} == {"UPLOADED"}
    assert {r["has_consent_form"] for r in rows} == {True}
    assert {r["has_address_proof"] for r in rows} == {False}


def test_a_session_starts_with_the_photos_of_both_papers(world: dict[str, Any]) -> None:
    """D-175: in an Upload project a task is made and assigned before anyone's papers are on
    file; once the session starts its moderator photographs each person's signed form and
    address proof, and the recorder waits for all four. The moderator does not see the address
    proof afterwards; another moderator can do nothing."""
    pa, db, kok = world["pa"], world["db"], world["kok"].id
    a = make_participant(pa, kok, "Asha", agreed=False)
    b = make_participant(pa, kok, "Bina", agreed=False)
    made = new_task(world, a, b)
    assert made.status_code == 201, made.text
    task = made.json()
    assert (task["consent_missing"], task["address_proof_missing"]) == (["A", "B"], ["A", "B"])
    tid = task["id"]
    assigned = pa.post(
        f"/api/v1/tasks/{tid}/assign", json={"user_id": str(world["users"]["mod"].id)}
    )
    assert assigned.status_code == 200, assigned.text
    mod = world["api"]("mod@example.org")
    assert (
        mod.post(f"/api/v1/tasks/{tid}/transition", json={"to": "IN_PROGRESS"}).status_code == 200
    )
    no_form = mod.post(f"/api/v1/tasks/{tid}/recordings", json=RECORDER)
    assert (no_form.status_code, no_form.json()["error"]["code"]) == (409, "CONSENT_MISSING")
    for p in (a, b):
        sent = put(mod, kok, p["id"], "consent-form", JPEG, "consent-form.jpg", "image/jpeg")
        assert sent.status_code == 201, sent.text
    no_proof = mod.post(f"/api/v1/tasks/{tid}/recordings", json=RECORDER)
    assert (no_proof.status_code, no_proof.json()["error"]["code"]) == (
        409,
        "ADDRESS_PROOF_MISSING",
    )
    assert no_proof.json()["error"]["details"] == [{"missing": ["A", "B"]}]
    # Another moderator of the project has no part in it.
    other = world["api"]("mod2@example.org")
    assert put(other, kok, a["id"], "address-proof", JPEG).status_code in (403, 404)
    proof = put(mod, kok, a["id"], "address-proof", JPEG, "address-proof.jpg", "image/jpeg")
    assert proof.status_code == 201, proof.text
    detail = mod.get(f"/api/v1/tasks/{tid}").json()
    assert detail["address_proof_missing"] == ["B"]
    assert detail["participant_a"]["has_address_proof"] is True
    # Taken, not seen: the address proof stays for the project's admins.
    assert mod.get(docs_url(kok, a["id"])).json()["address_proof"] is None
    assert mod.post(f"{docs_url(kok, a['id'])}/{proof.json()['id']}/url").status_code == 404
    assert put(mod, kok, b["id"], "address-proof", JPEG).status_code == 201
    started = mod.post(f"/api/v1/tasks/{tid}/recordings", json=RECORDER)
    assert started.status_code == 201, started.text
    assert mod.get(f"/api/v1/tasks/{tid}").json()["address_proof_missing"] == []
    entry = audits(db, "participant.document_uploaded")
    assert sum("ADDRESS_PROOF" in (e.after_summary or "") for e in entry) == 2
    # Where the project takes consent online the moderator takes no address proof.
    world["kok"].consent_mode = "ONLINE"
    db.commit()
    assert mod.get(docs_url(kok, a["id"])).json()["may_upload_address_proof"] is False
    assert mod.get(f"/api/v1/tasks/{tid}").json()["address_proof_missing"] == []


def test_an_online_agreement_still_counts_in_an_upload_project(world: dict[str, Any]) -> None:
    pa, kok = world["pa"], world["kok"].id
    a = make_participant(pa, kok, "Asha")  # agreed online
    b = make_participant(pa, kok, "Bina", agreed=False)
    put(pa, kok, b["id"], "consent-form", PDF)
    made = new_task(world, a, b)
    assert made.status_code == 201, made.text
    assert made.json()["participant_a"]["consent_status"] == "GIVEN"
    assert made.json()["participant_a"]["consent_form"] is None
    assert made.json()["participant_b"]["consent_status"] == "UPLOADED"


RECORDER = {
    "native_sample_rate": 16000,
    "channel_count": 1,
    "echo_cancellation": False,
    "noise_suppression": False,
    "auto_gain_control": False,
}


def test_a_form_counts_only_while_the_project_takes_uploads(world: dict[str, Any]) -> None:
    """The recorder (like a call) checks the same rule: it opens on uploaded forms, and not once
    the project is back to taking consent online."""
    pa, db = world["pa"], world["db"]
    task, _, _ = task_with_staff(world)
    mod = world["api"]("mod@example.org")
    started = mod.post(f"/api/v1/tasks/{task['id']}/transition", json={"to": "IN_PROGRESS"})
    assert started.status_code == 200, started.text
    first = mod.post(f"/api/v1/tasks/{task['id']}/recordings", json=RECORDER)
    assert first.status_code == 201, first.text
    mod.post(f"/api/v1/recordings/{first.json()['id']}/discard", json={"reason": "test"})
    world["kok"].consent_mode = "ONLINE"
    db.commit()
    detail = pa.get(f"/api/v1/tasks/{task['id']}").json()
    assert detail["consent_missing"] == ["A", "B"]
    assert detail["participant_a"]["consent_status"] is None
    assert detail["participant_a"]["consent_form"] is None
    again = mod.post(f"/api/v1/tasks/{task['id']}/recordings", json=RECORDER)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "CONSENT_MISSING"
    a, b = (detail["participant_a"], detail["participant_b"])
    refused = new_task(world, a, b)
    assert refused.status_code == 422
    assert "not agreed" in refused.json()["error"]["message"]
    # Nothing was thrown away: back to Upload, the forms count again.
    world["kok"].consent_mode = "UPLOAD"
    db.commit()
    assert pa.get(f"/api/v1/tasks/{task['id']}").json()["consent_missing"] == []


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _personal_link(world: dict[str, Any], participant_id: str) -> Api:
    """A visitor holding the participant's personal link (one emailed while the project took
    consent online: links last 30 days), with the link's secret in its header."""
    from app.modules.participants.models import Participant
    from app.modules.portal import service as portal

    db = world["db"]
    person = db.get_one(Participant, uuid.UUID(participant_id))
    url, _ = portal._issue(
        db, world["app"].state.settings, world["kok"], person, world["users"]["pa"].id, None
    )
    visitor = Api(TestClient(world["app"]))
    visitor.client.get("/api/v1/auth/csrf")
    visitor.client.headers["X-Portal-Token"] = url.split("#", 1)[1]
    return visitor


def test_the_personal_page_shows_a_signed_form_on_file_and_takes_no_answer_over_it(
    world: dict[str, Any],
) -> None:
    """PART-01: a signed form counts like an online "I agree" (D-129, D-144). The person's page
    says it is on file, and an online "I do not agree" cannot quietly sit beside it."""
    from app.modules.participants.models import ConsentRecord

    pa, db, kok = world["pa"], world["db"], world["kok"]
    kok.consent_text = "I agree to be recorded."
    db.commit()
    p = make_participant(pa, kok.id, "Asha", agreed=False)
    visitor = _personal_link(world, p["id"])
    assert visitor.get("/api/v1/portal/me").json()["consent_status"] is None
    form = put(pa, kok.id, p["id"], "consent-form", PDF)
    assert form.status_code == 201, form.text
    page = visitor.get("/api/v1/portal/me").json()
    assert page["consent_status"] == "UPLOADED"
    assert _instant(page["consent_at"]) == _instant(form.json()["uploaded_at"])
    for decision in ("REFUSED", "GIVEN"):
        refused = visitor.post("/api/v1/portal/consent", json={"decision": decision})
        assert refused.status_code == 409, refused.text
        assert refused.json()["error"]["code"] == "CONSENT_FORM_ON_FILE"
    db.expire_all()
    stored = db.scalars(
        select(ConsentRecord).where(ConsentRecord.participant_id == uuid.UUID(p["id"]))
    ).all()
    assert stored == [], "nothing that changes nothing is kept"
    row = pa.get(f"/api/v1/projects/{kok.id}/participants").json()["items"][0]
    assert row["consent_status"] == "UPLOADED"
    # Back to online consent: the form no longer counts, and the page asks for an answer.
    kok.consent_mode = "ONLINE"
    db.commit()
    assert visitor.get("/api/v1/portal/me").json()["consent_status"] is None
    answered = visitor.post("/api/v1/portal/consent", json={"decision": "REFUSED"})
    assert answered.status_code == 200, answered.text
    assert answered.json()["consent_status"] == "REFUSED"


def test_the_rule_is_the_same_in_the_consent_module(world: dict[str, Any]) -> None:
    db, kok = world["db"], world["kok"]
    a, b = signed_pair(world)
    standing = consent.standings(db, kok, [uuid.UUID(a["id"]), uuid.UUID(b["id"])])
    assert {s.status for s in standing.values()} == {"UPLOADED"}
    assert all(s.consented for s in standing.values())
    assert consent.Standing().status is None
    assert not consent.Standing().consented


# ---------------------------------------------------------------- who may do what


def test_the_task_moderator_replaces_the_consent_form_and_cannot_see_the_address_proof(
    world: dict[str, Any],
) -> None:
    pa, kok = world["pa"], world["kok"].id
    task, a, _ = task_with_staff(world)
    proof = put(pa, kok, a["id"], "address-proof", PDF).json()
    mod = world["api"]("mod@example.org")
    listed = mod.get(docs_url(kok, a["id"]))
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["consent_form"] is not None
    assert body["address_proof"] is None
    assert body["may_view_address_proof"] is False
    assert body["may_upload_consent_form"] is True
    # D-175: they photograph it at the session, without seeing the one on file.
    assert body["may_upload_address_proof"] is True
    assert all(d["kind"] == "CONSENT_FORM" for d in body["earlier"])
    replaced = put(mod, kok, a["id"], "consent-form", JPEG, name="better.jpg")
    assert replaced.status_code == 201, replaced.text
    assert replaced.json()["uploaded_by"] == "mod"
    assert mod.post(f"{docs_url(kok, a['id'])}/{replaced.json()['id']}/url").status_code == 200
    assert mod.post(f"{docs_url(kok, a['id'])}/{proof['id']}/url").status_code == 404
    detail = mod.get(f"/api/v1/tasks/{task['id']}").json()
    assert detail["participant_a"]["consent_form"]["id"] == replaced.json()["id"]
    assert detail["participant_a"]["can_upload_consent_form"] is True


def _can_upload(api: Api, task_id: str, side: str = "participant_a") -> bool:
    flag: bool = api.get(f"/api/v1/tasks/{task_id}").json()[side]["can_upload_consent_form"]
    return flag


def test_a_moderator_puts_a_form_right_only_before_qc_or_at_a_consent_fix(
    world: dict[str, Any],
) -> None:
    """SECB-01: a form QC checked is not swapped behind QC's back. While a task with the person is
    at Audio QC nobody replaces it (QC's decision records the form on file); after QC passed a
    task with them, only an admin or QC's send-back does."""
    pa, db, kok = world["pa"], world["db"], world["kok"].id
    task, a, b = task_with_staff(world)
    tid = uuid.UUID(task["id"])
    mod = world["api"]("mod@example.org")
    assert put(mod, kok, a["id"], "consent-form", PDF, name="before.pdf").status_code == 201
    assert _can_upload(mod, task["id"]) is True, "Assigned: before the recording goes to QC"

    set_status(db, tid, "AUDIO_QC")
    frozen = put(mod, kok, a["id"], "consent-form", JPEG, name="swap.jpg")
    assert (frozen.status_code, frozen.json()["error"]["code"]) == (409, "CONSENT_FORM_IN_QC")
    assert frozen.json()["error"]["message"] == documents.FORM_IN_QC
    admin = put(pa, kok, b["id"], "consent-form", JPEG, name="swap.jpg")
    assert (admin.status_code, admin.json()["error"]["code"]) == (409, "CONSENT_FORM_IN_QC")
    listed = mod.get(docs_url(kok, a["id"]))
    assert listed.status_code == 200, "the moderator still sees the form"
    assert listed.json()["consent_form"]["file_name"] == "before.pdf"
    assert listed.json()["may_upload_consent_form"] is False
    assert listed.json()["consent_form_held_by_qc"] == [], "no upload after QC either"
    held = pa.get(docs_url(kok, a["id"])).json()
    assert held["may_upload_consent_form"] is False
    assert held["consent_form_held_by_qc"] == [task["task_code"]], "D-201: the admin is told why"
    assert held["consent_form_held_by_other_tasks"] == 0
    assert _can_upload(mod, task["id"]) is False
    assert _can_upload(pa, task["id"], "participant_b") is False
    # The address proof is not what QC checks: the admin still uploads it.
    assert put(pa, kok, a["id"], "address-proof", PDF).status_code == 201

    set_status(db, tid, "SQC_REVIEW")
    late = put(mod, kok, a["id"], "consent-form", JPEG, name="swap.jpg")
    assert late.status_code == 403, "QC passed it: only an admin replaces it now"
    assert mod.get(docs_url(kok, a["id"])).json()["may_upload_consent_form"] is False
    assert pa.get(docs_url(kok, a["id"])).json()["consent_form_held_by_qc"] == []
    assert put(pa, kok, a["id"], "consent-form", PDF, name="admin.pdf").status_code == 201

    set_status(db, tid, "CONSENT_FIX")
    assert _can_upload(mod, task["id"]) is True, "QC sent the task back for its form"
    assert put(mod, kok, a["id"], "consent-form", JPEG, name="fixed.jpg").status_code == 201

    # Approved, then a second task with the same person and moderator: still no swap.
    set_status(db, tid, "APPROVED")
    c = make_participant(pa, kok, "Chitra", agreed=False)
    assert put(pa, kok, c["id"], "consent-form", PDF).status_code == 201
    second = new_task(world, a, c)
    assert second.status_code == 201, second.text
    assigned = pa.post(
        f"/api/v1/tasks/{second.json()['id']}/assign",
        json={"user_id": str(world["users"]["mod"].id)},
    )
    assert assigned.json()["status"] == "ASSIGNED", assigned.text
    assert put(mod, kok, a["id"], "consent-form", PDF, name="after.pdf").status_code == 403
    assert _can_upload(mod, second.json()["id"]) is False
    assert _can_upload(mod, second.json()["id"], "participant_b") is True, "Chitra: nothing passed"
    assert put(mod, kok, c["id"], "consent-form", PDF).status_code == 201
    current = pa.get(docs_url(kok, a["id"])).json()["consent_form"]
    assert current["file_name"] == "fixed.jpg"


def test_a_moderator_is_told_of_another_moderators_task_with_qc_without_its_code(
    world: dict[str, Any],
) -> None:
    """D-202: the reason a signed form cannot be replaced names only tasks the caller may see. A
    moderator sees their own tasks, not another moderator's; a project admin sees them all."""
    pa, db, kok = world["pa"], world["db"], world["kok"].id
    task, a, _ = task_with_staff(world)
    set_status(db, uuid.UUID(task["id"]), "AUDIO_QC")
    c = make_participant(pa, kok, "Chitra", agreed=False)
    assert put(pa, kok, c["id"], "consent-form", PDF).status_code == 201
    second = new_task(world, a, c)
    assert second.status_code == 201, second.text
    assigned = pa.post(
        f"/api/v1/tasks/{second.json()['id']}/assign",
        json={"user_id": str(world["users"]["mod2"].id)},
    )
    assert assigned.json()["status"] == "ASSIGNED", assigned.text

    other = world["api"]("mod2@example.org").get(docs_url(kok, a["id"])).json()
    assert other["may_upload_consent_form"] is False
    assert (other["consent_form_held_by_qc"], other["consent_form_held_by_other_tasks"]) == ([], 1)
    admin = pa.get(docs_url(kok, a["id"])).json()
    assert admin["consent_form_held_by_qc"] == [task["task_code"]]
    assert admin["consent_form_held_by_other_tasks"] == 0
    own = world["api"]("mod@example.org").get(docs_url(kok, a["id"])).json()
    assert (own["consent_form_held_by_qc"], own["consent_form_held_by_other_tasks"]) == ([], 0), (
        "the task's own moderator could not upload after QC anyway"
    )


def test_the_moderator_loses_access_when_the_task_is_closed(world: dict[str, Any]) -> None:
    kok, db = world["kok"].id, world["db"]
    task, a, _ = task_with_staff(world)
    mod = world["api"]("mod@example.org")
    for status in ("APPROVED", "REJECTED", "CANCELLED"):
        set_status(db, uuid.UUID(task["id"]), status)
        assert mod.get(docs_url(kok, a["id"])).status_code == 403, status
        assert put(mod, kok, a["id"], "consent-form", PDF).status_code == 403, status
    set_status(db, uuid.UUID(task["id"]), "ON_HOLD", held_from="ASSIGNED")
    assert mod.get(docs_url(kok, a["id"])).status_code == 200


def test_the_qc_executive_of_the_task_may_look_but_not_upload(world: dict[str, Any]) -> None:
    pa, kok = world["pa"], world["kok"].id
    task, a, b = task_with_staff(world)
    proof = put(pa, kok, a["id"], "address-proof", PDF).json()
    qc = world["api"]("qc@example.org")
    for person in (a, b):
        listed = qc.get(docs_url(kok, person["id"]))
        assert listed.status_code == 200, listed.text
        assert listed.json()["consent_form"] is not None
        assert listed.json()["address_proof"] is None
        assert listed.json()["may_upload_consent_form"] is False
        form_id = listed.json()["consent_form"]["id"]
        assert qc.post(f"{docs_url(kok, person['id'])}/{form_id}/url").status_code == 200
        assert put(qc, kok, person["id"], "consent-form", PDF).status_code == 403
    assert qc.post(f"{docs_url(kok, a['id'])}/{proof['id']}/url").status_code == 404
    detail = qc.get(f"/api/v1/tasks/{task['id']}").json()
    assert detail["participant_a"]["consent_form"] is not None
    assert detail["participant_a"]["can_upload_consent_form"] is False


def test_everyone_else_in_the_project_is_refused(world: dict[str, Any]) -> None:
    pa, kok = world["pa"], world["kok"].id
    task, a, _ = task_with_staff(world)
    form = pa.get(docs_url(kok, a["id"])).json()["consent_form"]
    for email in ("mod2@example.org", "qc2@example.org", "cv@example.org"):
        other = world["api"](email)
        # Another moderator does not find the person at all (D-174); the others are refused.
        refused = {404} if email.startswith("mod") else {403}
        assert other.get(docs_url(kok, a["id"])).status_code in refused, email
        url = f"{docs_url(kok, a['id'])}/{form['id']}/url"
        assert other.post(url).status_code in refused, email
        assert put(other, kok, a["id"], "consent-form", PDF).status_code in (403, 404), email
        party = other.get(f"/api/v1/tasks/{task['id']}")
        if party.status_code == 200:  # the Client Viewer does not see tasks at all
            assert party.json()["participant_a"]["consent_form"] is None
            assert party.json()["participant_a"]["can_upload_consent_form"] is False


def test_ids_from_another_project_answer_not_found(world: dict[str, Any]) -> None:
    pa, kok, onl = world["pa"], world["kok"].id, world["onl"].id
    opa = world["api"]("opa@example.org")
    ours = make_participant(pa, kok, "Asha", agreed=False)
    form = put(pa, kok, ours["id"], "consent-form", PDF).json()
    theirs = make_participant(opa, onl, "Ola", agreed=False)
    proof = put(opa, onl, theirs["id"], "address-proof", PDF).json()
    # Not a member of the other project: like a project that does not exist.
    assert pa.get(docs_url(onl, theirs["id"])).status_code == 404
    assert opa.get(docs_url(kok, ours["id"])).status_code == 404
    assert put(opa, kok, ours["id"], "address-proof", PDF).status_code == 404
    assert opa.post(f"{docs_url(kok, ours['id'])}/{form['id']}/url").status_code == 404
    # Their participant through our project, and their document through our participant.
    assert pa.get(docs_url(kok, theirs["id"])).status_code == 404
    assert put(pa, kok, theirs["id"], "address-proof", PDF).status_code == 404
    assert pa.post(f"{docs_url(kok, ours['id'])}/{proof['id']}/url").status_code == 404
    assert pa.post(f"{docs_url(kok, ours['id'])}/{uuid.uuid4()}/url").status_code == 404


def test_the_address_proof_is_the_persons_in_every_project(world: dict[str, Any]) -> None:
    """One address proof for the person; a consent form belongs to its project only."""
    pa, db, kok, onl = world["pa"], world["db"], world["kok"], world["onl"]
    p = make_participant(pa, kok.id, "Asha", agreed=False)
    put(pa, kok.id, p["id"], "consent-form", PDF)
    put(pa, kok.id, p["id"], "address-proof", PNG, name="p.png", content_type="image/png")
    make_user(db, "both@example.org", ["PROJECT_ADMIN"], projects=[kok, onl])
    both = world["api"]("both@example.org")
    assert (
        both.post(
            f"/api/v1/projects/{onl.id}/participants/link",
            json={"participant_code": p["participant_code"]},
        ).status_code
        == 201
    )
    there = both.get(docs_url(onl.id, p["id"])).json()
    assert there["address_proof"] is not None
    assert there["consent_form"] is None


def test_an_address_proof_on_file_is_replaced_only_by_who_manages_all_its_projects(
    world: dict[str, Any],
) -> None:
    """D-187 (security audit 2026-12-08): the address proof counts in every project the person is
    in. A moderator's photo at the session's start replaced one even when one was on file: the
    proof an admin had checked, in projects the moderator is not part of, without seeing it. Now a
    moderator adds one only where none is on file, and replacing one is for someone who manages
    every project the person is in, as an edit of the person is (D-088)."""
    pa, db, kok, onl = world["pa"], world["db"], world["kok"], world["onl"]
    a = make_participant(pa, kok.id, "Asha", agreed=False)
    b = make_participant(pa, kok.id, "Bina", agreed=False)
    checked = put(pa, kok.id, a["id"], "address-proof", PDF)
    assert checked.status_code == 201, checked.text
    tid = new_task(world, a, b).json()["id"]
    mod_id = str(world["users"]["mod"].id)
    assert pa.post(f"/api/v1/tasks/{tid}/assign", json={"user_id": mod_id}).status_code == 200
    mod = world["api"]("mod@example.org")
    assert (
        mod.post(f"/api/v1/tasks/{tid}/transition", json={"to": "IN_PROGRESS"}).status_code == 200
    )
    # The moderator photographs the one that is missing ...
    photo = put(mod, kok.id, b["id"], "address-proof", JPEG, "address-proof.jpg", "image/jpeg")
    assert photo.status_code == 201, photo.text
    # ... never over one on file: the admin's, or their own once saved.
    for p in (a, b):
        again = put(mod, kok.id, p["id"], "address-proof", JPEG, "proof.jpg", "image/jpeg")
        assert (again.status_code, again.json()["error"]["code"]) == (409, "ADDRESS_PROOF_ON_FILE")
    db.expire_all()
    current = db.scalars(
        select(ParticipantDocument.id).where(
            ParticipantDocument.participant_id == uuid.UUID(a["id"]),
            ParticipantDocument.kind == "ADDRESS_PROOF",
            ParticipantDocument.is_current,
        )
    ).all()
    assert [str(i) for i in current] == [checked.json()["id"]]
    # The project's admin replaces it while the person is in their project only ...
    assert put(pa, kok.id, a["id"], "address-proof", PDF).status_code == 201
    # ... and no longer once the person is in a project they do not manage too.
    make_user(db, "both@example.org", ["PROJECT_ADMIN"], projects=[kok, onl])
    both = world["api"]("both@example.org")
    linked = both.post(
        f"/api/v1/projects/{onl.id}/participants/link",
        json={"participant_code": a["participant_code"]},
    )
    assert linked.status_code == 201, linked.text
    shared = put(pa, kok.id, a["id"], "address-proof", PDF)
    assert (shared.status_code, shared.json()["error"]["code"]) == (403, "SHARED_PARTICIPANT")
    assert put(both, kok.id, a["id"], "address-proof", PDF).status_code == 201


# ---------------------------------------------------------------- removal and storage upkeep


def test_removing_a_participant_deletes_the_address_proof_and_keeps_the_signed_form(
    world: dict[str, Any], s3: Any
) -> None:
    pa, db, kok = world["pa"], world["db"], world["kok"].id
    p = make_participant(pa, kok, "Asha", agreed=False)
    form = put(pa, kok, p["id"], "consent-form", PDF, name="Consent_Asha.pdf").json()
    put(pa, kok, p["id"], "address-proof", PDF, name="Aadhaar_Asha.pdf")
    put(pa, kok, p["id"], "address-proof", PNG, name="p.png", content_type="image/png")
    removed = pa.post(
        f"/api/v1/projects/{kok}/participants/{p['id']}/delete", json={"reason": "Asked to go"}
    )
    assert removed.status_code == 200, removed.text
    db.expire_all()
    docs = {d.id: d for d in db.scalars(select(ParticipantDocument))}
    proofs = [d for d in docs.values() if d.kind == "ADDRESS_PROOF"]
    assert len(proofs) == 2
    assert all(d.removed_at is not None for d in proofs)
    for d in proofs:
        with pytest.raises(Exception, match=r"NoSuchKey|Not Found|404"):
            s3.get_object(Bucket=BUCKET, Key=d.storage_key)
    # The rows stay as the record; the file names, which often carry the name, go (PART-07).
    assert {d.file_name for d in proofs} == {"address_proof"}
    kept = docs[uuid.UUID(form["id"])]
    assert kept.removed_at is None
    assert kept.file_name == "consent_form"  # the file stays; the name with "Asha" goes
    assert s3.get_object(Bucket=BUCKET, Key=kept.storage_key)["Body"].read() == PDF
    listed = pa.get(docs_url(kok, p["id"])).json()
    assert listed["address_proof"] is None
    assert listed["earlier"] == []
    assert listed["consent_form"]["id"] == form["id"]
    assert listed["may_upload_consent_form"] is False
    assert put(pa, kok, p["id"], "consent-form", PDF).status_code == 409


def test_storage_upkeep_keeps_documents_and_replaced_versions(world: dict[str, Any]) -> None:
    pa, db, kok = world["pa"], world["db"], world["kok"].id
    p = make_participant(pa, kok, "Asha", agreed=False)
    put(pa, kok, p["id"], "consent-form", PDF)
    put(pa, kok, p["id"], "consent-form", PNG, name="p.png", content_type="image/png")
    storage = world["app"].state.storage
    storage.put_bytes("documents/stray", PDF, content_type="application/pdf", sha256="x")
    orphans = recordings.storage_orphans(db, storage, timedelta(0))
    assert [o.key for o in orphans] == ["documents/stray"]


def test_a_form_of_several_pages_is_taken_as_one_pdf_only(world: dict[str, Any]) -> None:
    """D-196: the page joins the photos of each page into one PDF; a single photo is refused."""
    kok, pa = world["kok"].id, world["pa"]
    p = make_participant(pa, kok, "Asha", agreed=False)["id"]
    assert pa.get(docs_url(kok, p)).json()["consent_form_pages"] == 1
    world["kok"].consent_form_pages = 2
    world["db"].commit()
    assert pa.get(docs_url(kok, p)).json()["consent_form_pages"] == 2

    photo = put(pa, kok, p, "consent-form", JPEG, "form.jpg", "image/jpeg")
    assert photo.status_code == 422, photo.text
    assert photo.json()["error"]["code"] == "CONSENT_FORM_PAGES"
    assert "2 pages" in photo.json()["error"]["message"]
    assert put(pa, kok, p, "consent-form", PDF).status_code == 201
    # The address proof has pages of its own (D-200): page 2 is optional, so one photo is taken.
    proof = put(pa, kok, p, "address-proof", JPEG, "proof.jpg", "image/jpeg")
    assert proof.status_code == 201, proof.text


def test_an_address_proof_takes_the_pages_the_project_needs(world: dict[str, Any]) -> None:
    """D-200: 2 pages, page 2 optional: one photo (page 1) or one PDF is taken. Where the project
    needs both, a single photo is refused and a PDF taken."""
    kok, pa = world["kok"].id, world["pa"]
    p = make_participant(pa, kok, "Asha", agreed=False)["id"]
    listed = pa.get(docs_url(kok, p)).json()
    assert (listed["address_proof_pages"], listed["address_proof_pages_required"]) == (2, 1)
    assert put(pa, kok, p, "address-proof", JPEG, "front.jpg", "image/jpeg").status_code == 201

    world["kok"].address_proof_pages_required = 2
    world["db"].commit()
    listed = pa.get(docs_url(kok, p)).json()
    assert listed["address_proof_pages_required"] == 2
    photo = put(pa, kok, p, "address-proof", JPEG, "front.jpg", "image/jpeg")
    assert photo.status_code == 422, photo.text
    assert photo.json()["error"]["code"] == "ADDRESS_PROOF_PAGES"
    assert "needs 2 pages" in photo.json()["error"]["message"]
    assert put(pa, kok, p, "address-proof", PDF).status_code == 201
