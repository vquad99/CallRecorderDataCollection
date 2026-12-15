"""QC takes at least the recording's length (D-206): where the project asks it, the person deciding
a task's QC sends their decision only once the recording's length has passed since they first
opened its QC checklist. Each person counts from their own first opening; opening again changes
nothing. A project that does not ask it decides at once.

Requirements: AQC-008, PROJ-001
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update

from app.modules.audio_qc.models import AudioQcStart
from app.modules.projects.models import Project
from tests import test_audio_qc, test_recordings
from tests.conftest import Api, make_user
from tests.test_audio_qc import _assign_qc, _record, passing

pytestmark = pytest.mark.db

app = test_recordings.app
s3 = test_recordings.s3
world = test_recordings.world
audio_rule = test_audio_qc.audio_rule

SECONDS = 6
REJECT = {"outcome": "FAIL", "reason_code": "AUDIO_QUALITY", "comment": "Hum"}


def _ask(world: dict[str, Any], on: bool = True) -> None:
    db = world["db"]
    db.get(Project, world["project"].id).qc_takes_recording_length = on
    db.commit()


def _url(world: dict[str, Any], part: str) -> str:
    return f"/api/v1/tasks/{world['task']['id']}/audio-qc/{part}"


def _min_time(api: Api, world: dict[str, Any]) -> Any:
    view = api.get(_url(world, "checklist"))
    assert view.status_code == 200, view.text
    return view.json()["min_time"]


def _listened(world: dict[str, Any], seconds: float) -> None:
    """As if every opening of this task's recordings was this many seconds earlier."""
    db = world["db"]
    db.execute(
        update(AudioQcStart).values(started_at=AudioQcStart.started_at - timedelta(seconds=seconds))
    )
    db.commit()


def _starts(world: dict[str, Any]) -> int:
    count: int = world["db"].scalar(select(func.count()).select_from(AudioQcStart))
    return count


def test_qc_decides_only_after_the_recordings_length(world: dict[str, Any]) -> None:
    _ask(world)
    _record(world, seconds=SECONDS)
    qc = _assign_qc(world)
    # Not opened yet: the time starts when they open the checklist.
    early = qc.post(_url(world, "decision"), json=REJECT)
    assert early.status_code == 409, early.text
    error = early.json()["error"]
    assert error["code"] == "QC_TOO_SOON"
    assert error["message"] == (
        f"QC takes at least as long as the recording ({SECONDS} s). "
        "Open the task's QC checklist first: the time counts from then."
    )
    assert error["details"] == [{"length_seconds": SECONDS, "wait_seconds": SECONDS}]
    # Opening the checklist starts the time; its answer says how long is left.
    first = _min_time(qc, world)
    assert first["length_seconds"] == SECONDS
    assert 0 < first["wait_seconds"] <= SECONDS
    body = passing(qc, world["task"]["id"])
    refused = qc.post(_url(world, "decision"), json=body)
    assert refused.json()["error"]["code"] == "QC_TOO_SOON", refused.text
    assert refused.json()["error"]["message"].startswith(
        f"QC takes at least as long as the recording ({SECONDS} s). You can send your decision in "
    )
    _listened(world, SECONDS - 2)
    assert 0 < _min_time(qc, world)["wait_seconds"] <= 2, "opening again keeps the first time"
    assert qc.post(_url(world, "decision"), json=body).status_code == 409
    _listened(world, 2)
    assert _min_time(qc, world) == {"length_seconds": SECONDS, "wait_seconds": 0}
    decided = qc.post(_url(world, "decision"), json=body)
    assert decided.status_code == 200, decided.text
    assert _starts(world) == 1


def test_reject_waits_too(world: dict[str, Any]) -> None:
    _ask(world)
    _record(world, seconds=SECONDS)
    qc = _assign_qc(world)
    _min_time(qc, world)
    assert qc.post(_url(world, "decision"), json=REJECT).json()["error"]["code"] == "QC_TOO_SOON"
    _listened(world, SECONDS)
    assert qc.post(_url(world, "decision"), json=REJECT).status_code == 200


def test_each_person_deciding_counts_from_their_own_opening(world: dict[str, Any]) -> None:
    _ask(world)
    _record(world, seconds=SECONDS)
    qc = _assign_qc(world)
    _min_time(qc, world)
    _listened(world, SECONDS)
    # The task goes to another QC Executive, who has not heard it yet.
    db, pa = world["db"], world["pa"]
    make_user(db, "qc2@example.org", ["QC_EXECUTIVE"], projects=[world["project"]])
    qc2: Api = world["api"]("qc2@example.org")
    qc2_id = qc2.get("/api/v1/auth/me").json()["id"]
    moved = pa.post(
        f"/api/v1/tasks/{world['task']['id']}/assign-qc",
        json={"user_id": qc2_id, "reason": "qc is away"},
    )
    assert moved.status_code == 200, moved.text
    assert 0 < _min_time(qc2, world)["wait_seconds"] <= SECONDS
    body = passing(qc2, world["task"]["id"])
    assert qc2.post(_url(world, "decision"), json=body).json()["error"]["code"] == "QC_TOO_SOON"


def test_only_the_person_deciding_starts_the_time(world: dict[str, Any]) -> None:
    _ask(world)
    _record(world, seconds=SECONDS)
    _assign_qc(world)
    pa: Api = world["pa"]
    view = pa.get(_url(world, "checklist")).json()
    assert (view["can_answer"], view["min_time"]) == (False, None)
    assert _starts(world) == 0


def test_a_project_that_does_not_ask_decides_at_once(world: dict[str, Any]) -> None:
    _ask(world, on=False)
    _record(world, seconds=SECONDS)
    qc = _assign_qc(world)
    assert _min_time(qc, world) is None
    assert _starts(world) == 0, "openings while the project does not ask it do not count"
    decided = qc.post(_url(world, "decision"), json=passing(qc, world["task"]["id"]))
    assert decided.status_code == 200, decided.text


def test_openings_count_only_once_the_project_asks_it(world: dict[str, Any]) -> None:
    _ask(world, on=False)
    _record(world, seconds=SECONDS)
    qc = _assign_qc(world)
    assert _min_time(qc, world) is None
    _ask(world)
    assert 0 < _min_time(qc, world)["wait_seconds"] <= SECONDS
    body = passing(qc, world["task"]["id"])
    assert qc.post(_url(world, "decision"), json=body).json()["error"]["code"] == "QC_TOO_SOON"


def test_viewing_as_the_qc_executive_starts_nothing(world: dict[str, Any]) -> None:
    """A Super Admin viewing as the QC Executive (D-100) sees the wait but changes nothing: the
    QC Executive's own time starts at their own first opening."""
    _ask(world)
    _record(world, seconds=SECONDS)
    qc = _assign_qc(world)
    db = world["db"]
    make_user(db, "sa@example.org", ["SUPER_ADMIN"])
    sa: Api = world["api"]("sa@example.org")
    qc_id = qc.get("/api/v1/auth/me").json()["id"]
    assert sa.post("/api/v1/auth/view-as", json={"user_id": qc_id}).status_code == 200
    seen = sa.get(_url(world, "checklist")).json()
    assert seen["can_answer"] is True
    assert seen["min_time"] == {"length_seconds": SECONDS, "wait_seconds": SECONDS}
    assert _starts(world) == 0
    _listened(world, SECONDS)
    assert 0 < _min_time(qc, world)["wait_seconds"] <= SECONDS
