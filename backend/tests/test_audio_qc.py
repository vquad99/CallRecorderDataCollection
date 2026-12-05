"""Audio QC end to end: the automatic check after recording, the QC Executive's decision, duplicate
detection across a project, a re-check from storage, recovery, and the details file (D-079).

Requirements: AQC-001, AQC-002, AQC-006, AQC-007, AQC-008, AQC-009, TASK-002, TASK-004, PROJ-007
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, cast

import numpy as np
import pytest
from sqlalchemy import select, update

from app.modules.audio_qc import service as audio_qc
from app.modules.audit.models import AuditLog
from app.modules.projects.models import ProjectAudioRule
from app.modules.recordings import worker_dispatch
from app.modules.recordings.models import AudioAsset
from tests import test_recordings
from tests.conftest import Api, make_user
from tests.test_recordings import BUCKET, chunks

pytestmark = pytest.mark.db

app = test_recordings.app
s3 = test_recordings.s3
world = test_recordings.world


@pytest.fixture(autouse=True)
def audio_rule(world: dict[str, Any]) -> None:
    """The project's face-to-face rule, as a project made through the API gets it (PROJ-007)."""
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


def _record(
    world: dict[str, Any], seconds: int = 6, task_id: str | None = None, *, send: bool = True
) -> str:
    """Record, then (send=True) the moderator listens and sends it to QC, as D-092 requires."""
    mod: Api = world["mod"]
    tid = task_id or world["task"]["id"]
    rid: str = mod.post(f"/api/v1/tasks/{tid}/recordings", json=test_recordings.START).json()["id"]
    parts = chunks(seconds, 0)
    for seq, data in enumerate(parts):
        assert test_recordings.put(mod, rid, seq, data).status_code == 200
    done = mod.post(f"/api/v1/recordings/{rid}/complete", json={"chunk_count": len(parts)})
    assert done.status_code == 200, done.text
    if send:
        assert mod.get(f"/api/v1/tasks/{tid}").json()["status"] == "RECORDED"
        sent = mod.post(f"/api/v1/tasks/{tid}/transition", json={"to": "AUDIO_QC"})
        assert sent.status_code == 200, sent.text
    return rid


def test_a_recorded_task_goes_to_another_moderator_who_sends_it_on(world: dict[str, Any]) -> None:
    """A recording waits for its moderator to listen and send it on; when they cannot, an admin
    gives the task to another moderator, who does it: no task stays stuck at Recorded."""
    db, pa = world["db"], world["pa"]
    tid = world["task"]["id"]
    _record(world, send=False)
    other = make_user(db, "mod.next@example.org", ["MODERATOR"], projects=[world["project"]])
    moved = pa.post(
        f"/api/v1/tasks/{tid}/assign", json={"user_id": str(other.id), "reason": "left the team"}
    )
    assert moved.status_code == 200, moved.text
    old = world["mod"].post(f"/api/v1/tasks/{tid}/transition", json={"to": "AUDIO_QC"})
    assert old.status_code != 200
    new = world["api"]("mod.next@example.org")
    assert new.get(f"/api/v1/tasks/{tid}").json()["status"] == "RECORDED"
    sent = new.post(f"/api/v1/tasks/{tid}/transition", json={"to": "AUDIO_QC"})
    assert sent.status_code == 200, sent.text


def _second_task(world: dict[str, Any], moderator_email: str = "mod@example.org") -> str:
    pa: Api = world["pa"]
    first = pa.get(f"/api/v1/tasks/{world['task']['id']}").json()
    task = pa.post(
        "/api/v1/tasks",
        json={
            "project_id": str(world["project"].id),
            "recording_mode": "FACE_TO_FACE",
            "participant_a_id": first["participant_a"]["id"],
            "participant_b_id": first["participant_b"]["id"],
        },
    ).json()
    user_id = world["api"](moderator_email).get("/api/v1/auth/me").json()["id"]
    assert (
        pa.post(f"/api/v1/tasks/{task['id']}/assign", json={"user_id": user_id}).status_code == 200
    )
    return str(task["id"])


def _qc(world: dict[str, Any]) -> tuple[Api, str]:
    qc = world["api"]("qc@example.org")
    return qc, qc.get("/api/v1/auth/me").json()["id"]


def answers(api: Api, tid: str, *, consent: str | None = "yes") -> dict[str, Any]:
    """Every question of the task's QC checklist answered so that the recording passes (D-146),
    and, where the project takes signed forms, both consent forms checked as `consent`."""
    view = api.get(f"/api/v1/tasks/{tid}/audio-qc/checklist").json()

    def ok(item: dict[str, Any]) -> str:
        return "no" if item["fails_on"] == "yes" else "yes"

    speaker = {i["key"]: ok(i) for i in view["items"] if i["scope"] == "speaker"}
    body: dict[str, Any] = {
        "conversation": {i["key"]: ok(i) for i in view["items"] if i["scope"] == "conversation"},
        "speakers": {"A": dict(speaker), "B": dict(speaker)},
    }
    if view["consent_check"] and consent:
        body["consent"] = {"A": consent, "B": consent}
    return body


def passing(api: Api, tid: str, **extra: Any) -> dict[str, Any]:
    """A PASS decision with every checklist answer that lets it pass (D-146)."""
    return {"outcome": "PASS", "answers": answers(api, tid), **extra}


def _assign_qc(world: dict[str, Any]) -> Api:
    """The task's QC Executive: given by the platform when the task reached QC (D-116), or by
    the project admin here when it has none."""
    qc, qc_id = _qc(world)
    tid = world["task"]["id"]
    if world["pa"].get(f"/api/v1/tasks/{tid}/audio-qc").json().get("qc_name") == "qc":
        return qc
    assigned = world["pa"].post(f"/api/v1/tasks/{tid}/assign-qc", json={"user_id": qc_id})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["qc_name"] == "qc"
    return qc


def test_a_finished_recording_is_checked_and_waits_for_a_decision(world: dict[str, Any]) -> None:
    _record(world)
    tid = world["task"]["id"]
    pa: Api = world["pa"]
    assert pa.get(f"/api/v1/tasks/{tid}").json()["status"] == "AUDIO_QC"
    view = pa.get(f"/api/v1/tasks/{tid}/audio-qc").json()
    assert view["can_assign"] is True
    assert view["can_decide"] is False, "a Project Admin reads QC but does not decide (matrix O(R))"
    [auto] = view["results"]
    assert (auto["automated"], auto["outcome"], auto["reason_code"]) == (True, "PASS", None)
    codes = [c["code"] for c in auto["checks"]]
    for code in (
        "DECODES",
        "CHECKSUM",
        "FORMAT",
        "FILE_SIZE",
        "SAMPLE_RATE",
        "BIT_DEPTH",
        "CHANNELS",
        "DURATION",
        "SILENCE",
        "CLIPPING",
        "LEVELS",
        "DYNAMIC_RANGE",
        "SNR",
        "CHANNEL_LEAKAGE",
        "DUPLICATE",
    ):
        assert code in codes
    assert auto["duration_ms"] == 6000
    assert auto["dynamic_range_db"] is not None
    assert view["reasons"]["FAIL"] == [
        "AUDIO_QUALITY",
        "CONSENT_PROBLEM",
        "OTHER",
        "WRONG_SPEAKERS",
    ]
    body = pa.get("/api/v1/dashboard").json()
    assert (body["qc"]["auto_pass"], body["qc"]["auto_review"], body["qc"]["auto_fail"]) == (
        1,
        0,
        0,
    )


def test_a_qc_pass_picked_for_the_sqc_check_waits_for_the_sqc(world: dict[str, Any]) -> None:
    """D-178: a pass picked for the SQC check waits in SQC_REVIEW; only an SQC of the project
    gives the final word (not an admin, not the QC Executive); the SQC sees the task while it
    waits and after deciding it, and no other task."""
    db = world["db"]
    world["project"].sqc_percent = 100
    db.commit()
    make_user(db, "sqc@example.org", ["SQC"], projects=[world["project"]])
    make_user(db, "far@example.org", ["SQC"])
    _record(world)
    tid = world["task"]["id"]
    qc = _assign_qc(world)
    view = qc.get(f"/api/v1/tasks/{tid}/audio-qc").json()
    assert (view["can_decide"], view["sqc_percent"]) == (True, 100)
    decided = qc.post(
        f"/api/v1/tasks/{tid}/audio-qc/decision", json=passing(qc, tid, comment="Clear")
    )
    assert decided.status_code == 200, decided.text
    latest = decided.json()["results"][0]
    assert (latest["automated"], latest["outcome"], latest["reviewer_name"]) == (
        False,
        "PASS",
        "qc",
    )
    assert decided.json()["task_status"] == "SQC_REVIEW"
    pa: Api = world["pa"]
    sqc, far = world["api"]("sqc@example.org"), world["api"]("far@example.org")
    second = _second_task(world)
    assert [t["id"] for t in sqc.get("/api/v1/tasks").json()["items"]] == [tid]
    assert sqc.get(f"/api/v1/tasks/{second}").status_code == 404
    assert far.get(f"/api/v1/tasks/{tid}").status_code == 404
    assert sqc.get(f"/api/v1/tasks/{tid}").json()["allowed_transitions"] == [
        "APPROVED",
        "REJECTED",
    ]
    assert sqc.get(f"/api/v1/tasks/{tid}/recordings").status_code == 200
    assert sqc.get(f"/api/v1/tasks/{tid}/audio-qc").json()["can_decide"] is False
    for api in (pa, qc):
        tried = api.post(f"/api/v1/tasks/{tid}/transition", json={"to": "APPROVED"})
        assert tried.status_code == 403, tried.text
    approved = sqc.post(f"/api/v1/tasks/{tid}/transition", json={"to": "APPROVED"})
    assert approved.json()["status"] == "APPROVED", approved.text
    assert sqc.get(f"/api/v1/tasks/{tid}").status_code == 200, "still theirs after deciding it"
    moves = [e for e in pa.get(f"/api/v1/tasks/{tid}/timeline").json() if e["kind"] == "status"]
    assert [(e["from_status"], e["to_status"], e["actor"]) for e in moves[-2:]] == [
        ("AUDIO_QC", "SQC_REVIEW", "qc"),
        ("SQC_REVIEW", "APPROVED", "sqc"),
    ]
    assert moves[-2]["comment"] == f"{audio_qc.SQC_NOTE} Clear"
    entry = db.scalar(select(AuditLog.after_summary).where(AuditLog.action == "audio_qc.decision"))
    assert '"sqc": true' in (entry or "")


def test_only_the_assigned_qc_executive_decides(world: dict[str, Any]) -> None:
    db = world["db"]
    make_user(db, "qc2@example.org", ["QC_EXECUTIVE"], projects=[world["project"]])
    db.commit()
    _record(world)
    tid = world["task"]["id"]
    # The platform gave the task to one of the two (D-116); only that one decides.
    given = world["pa"].get(f"/api/v1/tasks/{tid}/audio-qc").json()["qc_name"]
    assert given in ("qc", "qc2")
    other = world["api"]("qc2@example.org" if given == "qc" else "qc@example.org")
    assert other.post(
        f"/api/v1/tasks/{tid}/audio-qc/decision", json={"outcome": "PASS"}
    ).status_code in (403, 404)
    assert (
        world["pa"]
        .post(f"/api/v1/tasks/{tid}/audio-qc/decision", json={"outcome": "PASS"})
        .status_code
        == 403
    )
    assert (
        world["mod"]
        .post(f"/api/v1/tasks/{tid}/audio-qc/decision", json={"outcome": "PASS"})
        .status_code
        == 403
    )


def test_failing_needs_a_reason_from_the_list(world: dict[str, Any]) -> None:
    _record(world)
    tid = world["task"]["id"]
    qc = _assign_qc(world)
    url = f"/api/v1/tasks/{tid}/audio-qc/decision"
    assert qc.post(url, json={"outcome": "FAIL"}).json()["error"]["code"] == "REASON_REQUIRED"
    other = qc.post(url, json={"outcome": "FAIL", "reason_code": "OTHER"})
    assert other.json()["error"]["code"] == "COMMENT_REQUIRED"
    failed = qc.post(
        url, json={"outcome": "FAIL", "reason_code": "AUDIO_QUALITY", "comment": "Hum"}
    )
    assert failed.status_code == 200, failed.text
    task = world["pa"].get(f"/api/v1/tasks/{tid}").json()
    assert (task["status"], task["reason_code"]) == ("REJECTED", "AUDIO_QUALITY")


def test_qc_can_only_pass_or_reject_not_return(world: dict[str, Any]) -> None:
    """D-118: one way to say no, Reject; "return to record again" is gone."""
    _record(world)
    tid = world["task"]["id"]
    qc = _assign_qc(world)
    returned = qc.post(
        f"/api/v1/tasks/{tid}/audio-qc/decision",
        json={"outcome": "RETURN", "reason_code": "RE_RECORD", "comment": "Too much traffic"},
    )
    assert returned.status_code == 422, returned.text
    assert world["pa"].get(f"/api/v1/tasks/{tid}").json()["status"] == "AUDIO_QC"
    assert set(qc.get(f"/api/v1/tasks/{tid}/audio-qc").json()["reasons"]) == {"FAIL"}


def test_a_clipped_recording_cannot_be_sent_to_qc(world: dict[str, Any]) -> None:
    """D-185, the owner's rule: no clipping. A recording clipped beyond the project's limit (0 %,
    the default) fails its automatic check and cannot be sent to QC; recorded again cleanly, it
    can."""
    db, mod = world["db"], world["mod"]
    db.execute(
        update(ProjectAudioRule)
        .where(ProjectAudioRule.project_id == world["project"].id)
        .values(max_clipping_pct=0)
    )
    db.commit()
    tid = world["task"]["id"]
    rid: str = mod.post(f"/api/v1/tasks/{tid}/recordings", json=test_recordings.START).json()["id"]
    parts = chunks(6, 0)
    loud = np.frombuffer(parts[1], dtype="<f4").copy()
    loud[:100] = 1.0  # 100 samples at the top of the range
    parts[1] = loud.tobytes()
    for seq, data in enumerate(parts):
        assert test_recordings.put(mod, rid, seq, data).status_code == 200
    done = mod.post(f"/api/v1/recordings/{rid}/complete", json={"chunk_count": len(parts)})
    assert done.status_code == 200, done.text
    task = mod.get(f"/api/v1/tasks/{tid}").json()
    assert (task["status"], task["recording_clipped"]) == ("RECORDED", True)
    refused = mod.post(f"/api/v1/tasks/{tid}/transition", json={"to": "AUDIO_QC"})
    assert refused.status_code == 422, refused.text
    assert refused.json()["error"]["code"] == "RECORDING_CLIPPED"
    assert mod.get(f"/api/v1/tasks/{tid}").json()["status"] == "RECORDED"
    # Recorded again without clipping: it goes.
    again = mod.post(f"/api/v1/tasks/{tid}/transition", json={"to": "IN_PROGRESS"})
    assert again.status_code == 200, again.text
    _record(world)
    assert mod.get(f"/api/v1/tasks/{tid}").json()["status"] == "AUDIO_QC"


def test_passing_a_failed_automatic_check_needs_a_comment(world: dict[str, Any]) -> None:
    db = world["db"]
    db.execute(
        update(ProjectAudioRule)
        .where(ProjectAudioRule.project_id == world["project"].id)
        .values(min_duration_seconds=10)
    )
    db.commit()
    _record(world, seconds=3)
    tid = world["task"]["id"]
    qc = _assign_qc(world)
    auto = qc.get(f"/api/v1/tasks/{tid}/audio-qc").json()["results"][0]
    assert (auto["outcome"], auto["reason_code"]) == ("FAIL", "TOO_SHORT")
    url = f"/api/v1/tasks/{tid}/audio-qc/decision"
    assert qc.post(url, json=passing(qc, tid)).json()["error"]["code"] == "COMMENT_REQUIRED"
    ok = qc.post(url, json=passing(qc, tid, comment="Client accepts short greetings"))
    assert ok.status_code == 200, ok.text


def test_the_same_recording_twice_in_a_project_is_caught(world: dict[str, Any]) -> None:
    first = _record(world)
    second_task = _second_task(world)
    mod: Api = world["mod"]
    assert (
        mod.post(f"/api/v1/tasks/{second_task}/transition", json={"to": "IN_PROGRESS"}).status_code
        == 200
    )
    _record(world, task_id=second_task)
    auto = world["pa"].get(f"/api/v1/tasks/{second_task}/audio-qc").json()["results"][0]
    assert (auto["outcome"], auto["reason_code"]) == ("FAIL", "DUPLICATE")
    assert auto["duplicate_of_recording_id"] == first


def test_assigning_qc_checks_the_person(world: dict[str, Any]) -> None:
    db = world["db"]
    make_user(db, "outsider.qc@example.org", ["QC_EXECUTIVE"])
    make_user(db, "both@example.org", ["MODERATOR", "QC_EXECUTIVE"], projects=[world["project"]])
    make_user(db, "qc2@example.org", ["QC_EXECUTIVE"], projects=[world["project"]])
    db.commit()
    pa: Api = world["pa"]
    tid = world["task"]["id"]
    url = f"/api/v1/tasks/{tid}/assign-qc"

    def user_id(email: str) -> str:
        return str(world["api"](email).get("/api/v1/auth/me").json()["id"])

    assert pa.post(url, json={"user_id": user_id("mod@example.org")}).json()["error"]["code"] == (
        "NOT_A_QC_EXECUTIVE"
    )
    assert (
        pa.post(url, json={"user_id": user_id("outsider.qc@example.org")}).json()["error"]["code"]
        == "NOT_PROJECT_MEMBER"
    )
    _assign_qc(world)
    swap = pa.post(url, json={"user_id": user_id("qc2@example.org")})
    assert swap.json()["error"]["code"] == "REASON_REQUIRED"
    assert (
        pa.post(url, json={"user_id": user_id("qc2@example.org"), "reason": "Leave"}).status_code
        == 200
    )
    # The person who records a session never checks it.
    own = _second_task(world, "both@example.org")
    same = pa.post(f"/api/v1/tasks/{own}/assign-qc", json={"user_id": user_id("both@example.org")})
    assert same.json()["error"]["code"] == "SAME_PERSON"
    # D-088: nor the other way round. Assign the QC first, then try to make them the moderator.
    other = _second_task(world)
    both = user_id("both@example.org")
    assert pa.post(f"/api/v1/tasks/{other}/assign-qc", json={"user_id": both}).status_code == 200
    swap_mod = pa.post(f"/api/v1/tasks/{other}/assign", json={"user_id": both, "reason": "Cover"})
    assert swap_mod.json()["error"]["code"] == "SAME_PERSON"
    assert world["mod"].post(url, json={"user_id": user_id("qc@example.org")}).status_code == 403


def test_a_recheck_reads_the_stored_file_and_catches_damage(world: dict[str, Any], s3: Any) -> None:
    rid = _record(world)
    tid = world["task"]["id"]
    qc = _assign_qc(world)
    url = f"/api/v1/tasks/{tid}/audio-qc/recheck"
    fresh = qc.post(url)
    assert fresh.status_code == 200, fresh.text
    latest = fresh.json()["results"][0]
    assert (latest["automated"], latest["outcome"], latest["reviewer_name"]) == (True, "PASS", "qc")
    db = world["db"]
    key = db.scalar(
        select(AudioAsset.storage_key).where(
            AudioAsset.recording_id == rid, AudioAsset.kind == "FTF_DERIVED_PCM"
        )
    )
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"overwritten by mistake")
    damaged = qc.post(url).json()["results"][0]
    assert (damaged["outcome"], damaged["reason_code"]) == ("FAIL", "DECODE_ERROR")
    s3.delete_object(Bucket=BUCKET, Key=key)
    gone = qc.post(url).json()["results"][0]
    assert (gone["outcome"], gone["reason_code"]) == ("FAIL", "MISSING_AUDIO")
    assert world["mod"].post(url).status_code == 403


def test_a_check_that_did_not_run_is_run_by_the_recovery_sweep(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("stopped")

    monkeypatch.setattr(audio_qc, "run_automatic", broken)
    _record(world, send=False)
    tid = world["task"]["id"]
    mod: Api = world["mod"]
    assert world["pa"].get(f"/api/v1/tasks/{tid}").json()["status"] == "RECORDED"
    # Nothing for QC to read yet, so the moderator cannot send it on (D-092).
    early = mod.post(f"/api/v1/tasks/{tid}/transition", json={"to": "AUDIO_QC"})
    assert early.json()["error"]["code"] == "CHECK_PENDING"
    monkeypatch.undo()
    assert worker_dispatch.check_pending_audio(world["app"]) == 1
    assert world["pa"].get(f"/api/v1/tasks/{tid}").json()["status"] == "RECORDED"
    assert worker_dispatch.check_pending_audio(world["app"]) == 0, (
        "a checked recording is left alone"
    )
    sent = mod.post(f"/api/v1/tasks/{tid}/transition", json={"to": "AUDIO_QC"})
    assert sent.json()["status"] == "AUDIO_QC"


def test_the_details_file_goes_with_the_recording(world: dict[str, Any]) -> None:
    rid = _record(world)
    pa: Api = world["pa"]
    response = pa.get(f"/api/v1/recordings/{rid}/metadata")
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"].startswith('attachment; filename="metadata_')
    assert "Asha" not in response.text, "codes only, no names"
    assert "Bina" not in response.text
    body = json.loads(response.text)
    assert body["format"] == "ccp.recording-metadata/1"
    assert [p["slot"] for p in body["participants"]] == ["A", "B"]
    assert body["recording"]["device_label"] == "Test mic"
    kinds = {f["kind"]: f for f in body["files"]}
    assert set(kinds) == {"BROWSER_ORIGINAL", "FTF_DERIVED_PCM"}
    derived = kinds["FTF_DERIVED_PCM"]
    assert (derived["sample_rate"], derived["bit_depth"], derived["channels"]) == (16000, 16, 1)
    assert len(derived["sha256"]) == 64
    assert derived["processing"][0]["tool"] == "ccp float32 to int16"
    assert body["audio_qc"]["automatic"]["outcome"] == "PASS"
    assert body["audio_qc"]["decision"] is None
    qc = _assign_qc(world)
    assert qc.get(f"/api/v1/recordings/{rid}/metadata").status_code == 403, "QC cannot download"
    assert world["mod"].get(f"/api/v1/recordings/{rid}/metadata").status_code == 403


def test_a_task_reaching_qc_is_given_to_the_least_busy_qc_executive(
    world: dict[str, Any],
) -> None:
    """D-116: the platform assigns QC as tasks arrive: the QC Executive of the project with the
    fewest tasks waiting, in turn on a tie; never the moderator; nobody fits, nobody is set."""
    from app.modules.audit.models import AuditLog
    from tests.conftest import make_user

    db, pa = world["db"], world["pa"]
    make_user(db, "qc2@example.org", ["QC_EXECUTIVE"], projects=[world["project"]])
    make_user(
        db, "qc.away@example.org", ["QC_EXECUTIVE"], projects=[world["project"]], status="DISABLED"
    )
    make_user(db, "qc.other@example.org", ["QC_EXECUTIVE"])  # not in this project

    def qc_of(tid: str) -> str | None:
        name: str | None = pa.get(f"/api/v1/tasks/{tid}/audio-qc").json().get("qc_name")
        return name

    first = world["task"]["id"]
    _record(world, 3)
    second = _second_task(world)
    world["mod"].post(f"/api/v1/tasks/{second}/transition", json={"to": "IN_PROGRESS"})
    _record(world, 3, second)
    third = _second_task(world)
    world["mod"].post(f"/api/v1/tasks/{third}/transition", json={"to": "IN_PROGRESS"})
    _record(world, 3, third)

    given = [qc_of(t) for t in (first, second, third)]
    # Two QC Executives can take work here: the first two tasks go one to each, the third to
    # whoever has fewer waiting (they are equal), in turn: the one given a task longest ago.
    assert sorted(str(g) for g in given[:2]) == ["qc", "qc2"]
    assert given[2] == given[0]
    assert None not in given
    entries = db.query(AuditLog).filter(AuditLog.action == "task.qc_auto_assigned").all()
    assert len(entries) == 3
    assert all(e.actor_id is None for e in entries)
    # The QC Executive given the task sees it and can decide.
    qc_api = world["api"](f"{given[0]}@example.org")
    assert qc_api.get(f"/api/v1/tasks/{first}/audio-qc").json()["can_decide"] is True


def test_nobody_is_assigned_when_no_qc_executive_can_take_it(world: dict[str, Any]) -> None:
    from sqlalchemy import update

    from app.modules.auth.models import User

    db = world["db"]
    db.execute(update(User).where(User.email == "qc@example.org").values(status="DISABLED"))
    db.commit()
    _record(world, 3)
    tid = world["task"]["id"]
    assert world["pa"].get(f"/api/v1/tasks/{tid}").json()["status"] == "AUDIO_QC"
    assert world["pa"].get(f"/api/v1/tasks/{tid}/audio-qc").json()["qc_name"] is None


def test_the_share_for_the_sqc_check_is_the_projects_and_zero_approves_every_pass(
    world: dict[str, Any],
) -> None:
    """D-178: the share of passes sent to the SQC check is a project setting (0 to 100; a PATCH
    that leaves it out keeps it); a task already waiting for the SQC stays when it changes; at
    0 a pass approves the task."""
    pa: Api = world["pa"]
    pid, tid = world["project"].id, world["task"]["id"]
    project = pa.get(f"/api/v1/projects/{pid}").json()
    assert project["sqc_percent"] == 0, "a test's project (conftest)"
    fields = (
        "name",
        "description",
        "allows_telephony",
        "allows_face_to_face",
        "target_telephony_hours_per_day",
        "target_face_to_face_hours_per_day",
        "phone_visibility_policy",
        "consent_policy_version",
        "consent_text",
        # The project's pairing rules stay as they are (D-143): the next task pairs the same two.
        "max_conversations_per_speaker",
        "unique_pairs",
    )
    body = {k: project[k] for k in fields}
    too_many = pa.patch(f"/api/v1/projects/{pid}", json={**body, "sqc_percent": 101})
    assert too_many.status_code == 422
    turned = pa.patch(f"/api/v1/projects/{pid}", json={**body, "sqc_percent": 100})
    assert turned.json()["sqc_percent"] == 100
    db = world["db"]
    changed = db.scalar(select(AuditLog.after_summary).where(AuditLog.action == "project.updated"))
    assert "sqc_percent" in str(changed)
    assert pa.patch(f"/api/v1/projects/{pid}", json=body).json()["sqc_percent"] == 100
    _record(world)
    qc = _assign_qc(world)
    passed = qc.post(f"/api/v1/tasks/{tid}/audio-qc/decision", json=passing(qc, tid))
    assert passed.json()["task_status"] == "SQC_REVIEW"
    assert pa.patch(f"/api/v1/projects/{pid}", json={**body, "sqc_percent": 0}).status_code == 200
    assert pa.get(f"/api/v1/tasks/{tid}").json()["status"] == "SQC_REVIEW", "stays"

    second = _second_task(world)
    world["mod"].post(f"/api/v1/tasks/{second}/transition", json={"to": "IN_PROGRESS"})
    _record(world, 4, second)
    view = qc.get(f"/api/v1/tasks/{second}/audio-qc").json()
    assert (view["can_decide"], view["sqc_percent"]) == (True, 0)
    decided = qc.post(
        f"/api/v1/tasks/{second}/audio-qc/decision", json=passing(qc, second, comment="Clear")
    )
    assert decided.json()["task_status"] == "APPROVED"
    moves = [e for e in pa.get(f"/api/v1/tasks/{second}/timeline").json() if e["kind"] == "status"]
    assert "SQC_REVIEW" not in [e["to_status"] for e in moves]
    last = moves[-1]
    assert (last["from_status"], last["to_status"], last["actor"]) == ("AUDIO_QC", "APPROVED", "qc")
    assert last["comment"] == f"{audio_qc.QC_FINAL_NOTE} Clear"


def test_the_sqc_rejects_with_a_reason_but_not_a_recording_they_passed_at_qc(
    world: dict[str, Any],
) -> None:
    """D-178: the SQC's reject ends the task like a QC reject, with a reason from the list; a
    person who is both QC Executive and SQC does not check for SQC what they passed at QC."""
    db, pa = world["db"], world["pa"]
    world["project"].sqc_percent = 100
    db.commit()
    make_user(db, "sqc@example.org", ["SQC"], projects=[world["project"]])
    _record(world)
    tid = world["task"]["id"]
    both = make_user(db, "both@example.org", ["QC_EXECUTIVE", "SQC"], projects=[world["project"]])
    handed = pa.post(
        f"/api/v1/tasks/{tid}/assign-qc", json={"user_id": str(both.id), "reason": "test"}
    )
    assert handed.status_code == 200, handed.text
    checker = world["api"]("both@example.org")
    passed = checker.post(f"/api/v1/tasks/{tid}/audio-qc/decision", json=passing(checker, tid))
    assert passed.json()["task_status"] == "SQC_REVIEW", passed.text
    own = checker.post(f"/api/v1/tasks/{tid}/transition", json={"to": "APPROVED"})
    assert (own.status_code, own.json()["error"]["code"]) == (422, "SAME_PERSON")
    sqc = world["api"]("sqc@example.org")
    no_reason = sqc.post(f"/api/v1/tasks/{tid}/transition", json={"to": "REJECTED"})
    assert no_reason.json()["error"]["code"] == "REASON_REQUIRED"
    rejected = sqc.post(
        f"/api/v1/tasks/{tid}/transition",
        json={"to": "REJECTED", "reason_code": "AUDIO_QUALITY", "comment": "Echo"},
    )
    assert rejected.json()["status"] == "REJECTED", rejected.text


def test_the_pick_for_the_sqc_check_follows_the_projects_chance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-178: a pass goes to the SQC check when a draw from 0 to 99 falls below the share."""
    for share, drawn, picked in (
        (10, 0, True),
        (10, 9, True),
        (10, 10, False),
        (10, 99, False),
        (0, 0, False),
        (100, 99, True),
    ):
        monkeypatch.setattr("app.modules.audio_qc.service.secrets.randbelow", lambda n, d=drawn: d)
        project = cast(Any, SimpleNamespace(sqc_percent=share))
        assert audio_qc.picked_for_sqc(project) is picked, (share, drawn)
