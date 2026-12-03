"""Fixes from the security assessment of 2026-12-01 (D-163), one test (or a few) per finding.

Requirements: SEC-001, SEC-005, SEC-006, SEC-011, SEC-014, AUTH-009, TASK-004, TASK-005, FTF-009

A recording finished after its task moved on, an admin approving their own recording, a reset
link used twice at once, the same phone number added twice at once, database clashes answered
409 without personal data in the log, a line break after a PIN code, a provider file that unpacks
into hours of audio, redirects built from the Host header, requests from other sites, adding a
member by id alone, the session cookie after a password change, and two production settings.
The ids in API paths ("..") are tested in the frontend (src/api/paths.test.ts).
"""

from __future__ import annotations

import logging
import sys
import threading
import uuid
import wave
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core import filecheck
from app.core.config import ConfigError, load_settings
from app.core.errors import AppError, register_exception_handlers
from app.core.logging import JsonFormatter
from app.modules.auth.models import User
from app.modules.operations.service import find_problems
from app.modules.participants import speakers
from app.modules.participants.models import Participant
from app.modules.projects.models import ProjectAudioRule
from app.modules.recordings import media
from app.modules.recordings.models import Recording
from tests import test_audio_qc, test_recordings
from tests.conftest import (
    SPEAKER_DETAILS,
    TEST_PASSWORD,
    Api,
    link_token,
    make_user,
    read_outbox,
    set_status,
)
from tests.test_config import VALID, _set
from tests.test_security_review_4 import people  # noqa: F401  (a fixture)

pytestmark = pytest.mark.db

app = test_recordings.app
s3 = test_recordings.s3
world = test_recordings.world

# ---------------------------------------------------------------- no database


def test_a_line_break_after_a_pin_code_is_cleaned_not_a_server_error() -> None:
    assert speakers.clean("native_pincode", "403001\n") == "403001"
    assert speakers.clean("native_pincode", " 403 001 ") == "403001"
    with pytest.raises(AppError):
        speakers.clean("native_pincode", "4030011")
    with pytest.raises(AppError):
        speakers.clean("native_pincode", "40300a")


def test_database_details_never_reach_the_log() -> None:
    try:
        raise IntegrityError(
            "INSERT INTO users ...",
            {},
            Exception(
                'duplicate key value violates unique constraint "uq_users_email"\n'
                "DETAIL:  Key (email)=(asha.k@example.org) already exists."
            ),
        )
    except IntegrityError:
        record = logging.LogRecord("app", logging.ERROR, "x", 1, "failed", None, sys.exc_info())
    line = JsonFormatter([]).format(record)
    assert "asha.k@example.org" not in line
    assert "uq_users_email" in line  # the rule's name stays: it says what clashed


def test_a_database_clash_is_a_409_not_a_server_error() -> None:
    clash = FastAPI()
    register_exception_handlers(clash)

    @clash.get("/clash")
    def boom() -> None:
        raise IntegrityError("INSERT ...", {}, Exception("duplicate key"))

    response = TestClient(clash).get("/clash")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT"


def test_a_pdf_made_to_keep_the_check_busy_is_refused_quickly() -> None:
    """A small file of a million names, or one whose object stream unpacks to tens of megabytes,
    used to take seconds and hundreds of megabytes to check; it is refused at the limit (D-163)."""
    names = b"%PDF-1.4\n1 0 obj << " + b"/A " * 1_000_000 + b">> endobj\n%%EOF\n"
    with pytest.raises(AppError) as many:
        filecheck.check_document(names, "application/pdf")
    assert many.value.code == "INVALID_FILE_CONTENT"
    packed = zlib.compress(b"/B " * (4 * 1024 * 1024))  # 12 MB once unpacked
    bomb = (
        b"%PDF-1.5\n1 0 obj << /Type /ObjStm /Filter /FlateDecode >>\nstream\n"
        + packed
        + b"\nendstream endobj\n%%EOF\n"
    )
    with pytest.raises(AppError):
        filecheck.check_document(bomb, "application/pdf")
    plain = b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n%%EOF\n"
    filecheck.check_document(plain, "application/pdf")  # an ordinary file passes


def _wav(path: Path, seconds: int, rate: int = 8000) -> Path:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(np.zeros(seconds * rate, dtype="<i2").tobytes())
    return path


def test_a_provider_file_longer_than_the_limit_is_refused_before_it_fills_the_disk(
    tmp_path: Path,
) -> None:
    long_one = _wav(tmp_path / "long.wav", seconds=5)
    with pytest.raises(ValueError, match="longer than 2 seconds"):
        media.decode_to_float_wav(long_one, tmp_path / "out.wav", max_seconds=2)
    heard = media.decode_to_float_wav(long_one, tmp_path / "ok.wav", max_seconds=10)
    assert (heard.sample_rate, heard.channels) == (8000, 1)


def test_debug_logs_are_refused_and_two_step_off_is_allowed_but_reported(
    monkeypatch: pytest.MonkeyPatch, db: Any
) -> None:
    """D-163 refuses DEBUG logs in production. Two-step sign-in may still be switched off in an
    emergency (OPERATIONS_RUNBOOK.md section 3): the site starts, and the self-check reports it
    until it is back on (D-166)."""
    _set(
        monkeypatch,
        **{
            **VALID,
            "APP_ENV": "production",
            "CORS_ALLOWED_ORIGINS": "https://app.example.org",
            "REDIS_URL": "redis://127.0.0.1:1/0",
            "EMAIL_BACKEND": "smtp",
            "SMTP_HOST": "smtp.example.org",
            "PUBLIC_APP_URL": "https://app.example.org",
            "STORAGE_BUCKET": "ccp-prod",
            "STORAGE_ACCESS_KEY_ID": "key-id",
            "STORAGE_SECRET_ACCESS_KEY": "secret-access-key",
        },
    )
    assert load_settings().admin_mfa_required is True
    assert "ADMIN_TWO_STEP_OFF" not in {p.code for p in find_problems(db, load_settings(), {})}
    _set(monkeypatch, REQUIRE_ADMIN_MFA="false")
    switched_off = load_settings()
    assert switched_off.admin_mfa_required is False
    assert "ADMIN_TWO_STEP_OFF" in {p.code for p in find_problems(db, switched_off, {})}
    _set(monkeypatch, REQUIRE_ADMIN_MFA="true", LOG_LEVEL="DEBUG")
    with pytest.raises(ConfigError, match="LOG_LEVEL"):
        load_settings()


# ---------------------------------------------------------------- recordings and approval


@pytest.fixture
def qc_world(world: dict[str, Any]) -> dict[str, Any]:
    """The recordings world with the project's face-to-face rule, as test_audio_qc sets it."""
    db = world["db"]
    db.add(
        ProjectAudioRule(
            project_id=world["project"].id,
            mode="FACE_TO_FACE",
            sample_rate=16000,
            bit_depth=16,
            channels=1,
            max_silence_pct=25,
            max_clipping_pct=None,
            min_duration_seconds=0,
            max_duration_seconds=None,
        )
    )
    db.commit()
    return world


def _recording_ids(db: Any, task_id: str) -> list[Any]:
    return list(db.scalars(select(Recording.id).where(Recording.task_id == uuid.UUID(task_id))))


def test_a_recording_cannot_be_finished_after_its_task_moved_on(
    qc_world: dict[str, Any],
) -> None:
    world, db, mod = qc_world, qc_world["db"], qc_world["mod"]
    tid = world["task"]["id"]
    test_audio_qc._record(world, send=False)  # the first recording: the task is Recorded
    # Record again (D-092), and leave the second one open.
    set_status(db, tid, "IN_PROGRESS")
    started = mod.post(f"/api/v1/tasks/{tid}/recordings", json=test_recordings.START)
    assert started.status_code == 201, started.text
    rid = started.json()["id"]
    parts = test_recordings.chunks(2, 0)
    assert test_recordings.put(mod, rid, 0, parts[0]).status_code == 200
    # Meanwhile the task goes on to approval with the first recording.
    set_status(db, tid, "APPROVED")
    late = test_recordings.put(mod, rid, 1, parts[1])
    assert (late.status_code, late.json()["error"]["code"]) == (409, "TASK_NOT_RECORDING")
    done = mod.post(f"/api/v1/recordings/{rid}/complete", json={"chunk_count": 1})
    assert (done.status_code, done.json()["error"]["code"]) == (409, "TASK_NOT_RECORDING")
    db.expire_all()
    assert db.get(Recording, uuid.UUID(rid)).state == "RECORDING"  # never finished, never current


def test_no_second_recording_while_the_last_one_is_being_processed(
    qc_world: dict[str, Any],
) -> None:
    world, db, mod = qc_world, qc_world["db"], qc_world["mod"]
    tid = world["task"]["id"]
    test_audio_qc._record(world, send=False)
    [first] = _recording_ids(db, tid)
    set_status(db, tid, "IN_PROGRESS")
    db.execute(text("UPDATE recordings SET state = 'PROCESSING' WHERE id = :i"), {"i": first})
    db.commit()
    refused = mod.post(f"/api/v1/tasks/{tid}/recordings", json=test_recordings.START)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "RECORDING_PROCESSING"


def test_the_person_who_recorded_a_task_cannot_give_it_the_final_approval(
    qc_world: dict[str, Any],
) -> None:
    # The final word is the SQC's since D-178: every pass is picked for the check here.
    world, db = qc_world, qc_world["db"]
    world["project"].sqc_percent = 100
    db.commit()
    tid = world["task"]["id"]
    test_audio_qc._record(world)
    qc = test_audio_qc._assign_qc(world)
    passed = qc.post(f"/api/v1/tasks/{tid}/audio-qc/decision", json=test_audio_qc.passing(qc, tid))
    assert passed.json()["task_status"] == "SQC_REVIEW", passed.text
    # The SQC is also the one who made the recording.
    recorder = make_user(db, "sqc-rec@example.org", ["SQC"], projects=[world["project"]])
    db.execute(
        text("UPDATE recordings SET created_by = :u WHERE task_id = :t"),
        {"u": str(recorder.id), "t": tid},
    )
    db.commit()
    sqc = world["api"]("sqc-rec@example.org")
    for target in ("APPROVED", "REJECTED"):
        body: dict[str, Any] = {"to": target}
        if target == "REJECTED":
            body |= {"reason_code": "AUDIO_QUALITY"}
        refused = sqc.post(f"/api/v1/tasks/{tid}/transition", json=body)
        assert refused.status_code == 422, refused.text
        assert refused.json()["error"]["code"] == "SAME_PERSON"
    # Another SQC gives the final word.
    make_user(db, "sqc-other@example.org", ["SQC"], projects=[world["project"]])
    other = world["api"]("sqc-other@example.org")
    approved = other.post(f"/api/v1/tasks/{tid}/transition", json={"to": "APPROVED"})
    assert approved.status_code == 200, approved.text


# ---------------------------------------------------------------- at the same moment


def _at_once(calls: list[Any]) -> list[int]:
    """Runs the calls at the same moment; their status codes."""
    barrier = threading.Barrier(len(calls))
    statuses: list[int] = []

    def run(call: Any) -> None:
        barrier.wait()
        statuses.append(call().status_code)

    threads = [threading.Thread(target=run, args=(c,)) for c in calls]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return sorted(statuses)


def test_a_reset_link_used_twice_at_once_sets_the_password_once(
    db: Any, new_api: Any, outbox: Path
) -> None:
    make_user(db, "rita@example.org", ["MODERATOR"])
    api: Api = new_api()
    api.client.get("/api/v1/auth/csrf")
    assert (
        api.post("/api/v1/auth/password/forgot", json={"email": "rita@example.org"}).status_code
        == 202
    )
    token = link_token(read_outbox(outbox)[-1])
    users = [new_api() for _ in range(2)]
    for u in users:
        u.client.get("/api/v1/auth/csrf")
    statuses = _at_once(
        [
            lambda u=u, i=i: u.post(
                "/api/v1/auth/password/reset",
                json={"token": token, "new_password": f"another long passphrase {i}"},
            )
            for i, u in enumerate(users)
        ]
    )
    assert statuses == [204, 400]


def test_the_same_phone_number_added_at_once_is_added_once(
    people: dict[str, Any],  # noqa: F811
    new_api: Any,
) -> None:
    db, own = people["db"], people["own"]
    callers: list[Api] = []
    for _ in range(4):
        api: Api = new_api()
        assert api.login("pa@example.org").status_code == 200
        callers.append(api)
    body = {
        "display_label": "Same Number",
        "language_code": "hi",
        "phone": "+919000000077",
        "email": "same.number@example.org",
        **SPEAKER_DETAILS,
    }
    statuses = _at_once(
        [lambda c=c: c.post(f"/api/v1/projects/{own.id}/participants", json=body) for c in callers]
    )
    assert statuses.count(201) == 1, statuses
    assert set(statuses) <= {201, 409}
    assert db.scalar(select(Participant).where(Participant.display_label == "Same Number"))


# ---------------------------------------------------------------- requests and sessions


def test_a_trailing_slash_is_not_redirected_to_the_host_the_client_named(
    people: dict[str, Any],  # noqa: F811
) -> None:
    api: Api = people["pa"]
    response = api.client.get(
        "/api/v1/version/", headers={"Host": "evil.example"}, follow_redirects=False
    )
    assert response.status_code == 404
    assert "location" not in response.headers


def test_a_change_sent_from_another_site_is_refused(people: dict[str, Any]) -> None:  # noqa: F811
    api: Api = people["pa"]
    own = people["own"]
    body = {
        "display_label": "From Elsewhere",
        "language_code": "hi",
        "email": "elsewhere@example.org",
        **_speaker(),
    }
    for site in ("cross-site", "same-site"):
        refused = api.post(
            f"/api/v1/projects/{own.id}/participants",
            json=body,
            headers={"Sec-Fetch-Site": site},
        )
        assert (refused.status_code, refused.json()["error"]["code"]) == (403, "CSRF_FAILED")
    allowed = api.post(
        f"/api/v1/projects/{own.id}/participants",
        json=body,
        headers={"Sec-Fetch-Site": "same-origin"},
    )
    assert allowed.status_code == 201, allowed.text


def _speaker() -> dict[str, Any]:
    return dict(SPEAKER_DETAILS)


def test_a_project_admin_adds_a_member_only_with_their_email(
    people: dict[str, Any],  # noqa: F811
) -> None:
    db, own, pa = people["db"], people["own"], people["pa"]
    mod = db.scalar(select(User).where(User.email == "mod@example.org"))
    url = f"/api/v1/projects/{own.id}/members"
    assert pa.post(url, json={"user_id": str(mod.id)}).status_code == 404
    assert pa.post(url, json={"user_id": str(mod.id), "email": "x@example.org"}).status_code == 404
    added = pa.post(url, json={"user_id": str(mod.id), "email": "MOD@example.org "})
    assert added.status_code == 204, added.text


def test_a_password_change_gives_the_session_a_new_cookie(people: dict[str, Any]) -> None:  # noqa: F811
    api: Api = people["cv"]
    old = api.client.cookies.get("ccp_session")
    changed = api.post(
        "/api/v1/auth/password/change",
        json={"current_password": TEST_PASSWORD, "new_password": "a new long passphrase 9"},
    )
    assert changed.status_code == 204, changed.text
    new = api.client.cookies.get("ccp_session")
    assert new
    assert new != old
    assert api.get("/api/v1/auth/me").status_code == 200
    stale = TestClient(api.client.app)
    stale.cookies.set("ccp_session", old or "")
    assert stale.get("/api/v1/auth/me").status_code == 401
