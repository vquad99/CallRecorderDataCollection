"""Speaker 1 has the lower speaker ID (D-206): where the project asks it, a new task's participant A
(Speaker 1) has the lower speaker ID, on the New task form and in a file of tasks; the person is
told to swap them. A project made through the API asks it; its admins may untick it.

Requirements: TASK-001, PROJ-001
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import func, select

from app.modules.projects.models import Project
from app.modules.tasks.models import Task
from tests.conftest import Api, make_participant, make_project, make_user
from tests.test_project_rules import saved

pytestmark = pytest.mark.db


@pytest.fixture
def world(db: Any, new_api: Any) -> dict[str, Any]:
    project = make_project(db, "ORDER", speakers_in_id_order=True)
    make_user(db, "pa@example.org", ["PROJECT_ADMIN"], projects=[project])
    pa: Api = new_api()
    assert pa.login("pa@example.org").status_code == 200
    # Added in turn, so each has a higher participant code than the one before.
    people = {name: make_participant(pa, project.id, name) for name in "ABC"}
    return {"db": db, "pa": pa, "project": project, **people}


def _task(world: dict[str, Any], a: str, b: str) -> Any:
    return world["pa"].post(
        "/api/v1/tasks",
        json={
            "project_id": str(world["project"].id),
            "recording_mode": "FACE_TO_FACE",
            "participant_a_id": world[a]["id"],
            "participant_b_id": world[b]["id"],
        },
    )


def _code(world: dict[str, Any], name: str) -> str:
    code: str = world[name]["participant_code"]
    return code


def _number(world: dict[str, Any], name: str) -> str:
    """The speaker ID in the project's style, Number: P000102 is 102."""
    return f"{int(_code(world, name)[1:]):03d}"


def test_speaker_1_must_have_the_lower_speaker_id(world: dict[str, Any], db: Any) -> None:
    assert _code(world, "A") < _code(world, "B")
    wrong = _task(world, "B", "A")
    assert wrong.status_code == 422, wrong.text
    error = wrong.json()["error"]
    assert error["code"] == "SPEAKER_ORDER"
    a, b = _code(world, "A"), _code(world, "B")
    assert error["message"] == (
        "Speaker 1 must have the lower speaker ID. Swap them: "
        f"{a} (speaker ID {_number(world, 'A')}) as participant A (Speaker 1), "
        f"{b} (speaker ID {_number(world, 'B')}) as participant B (Speaker 2)."
    )
    assert db.scalar(select(func.count()).select_from(Task)) == 0
    right = _task(world, "A", "B")
    assert right.status_code == 201, right.text
    assert right.json()["participant_a"]["participant_code"] == a


def test_with_participant_codes_as_speaker_ids_the_message_names_the_codes_once(
    world: dict[str, Any], db: Any
) -> None:
    db.get(Project, world["project"].id).speaker_id_style = "CODE"
    db.commit()
    error = _task(world, "C", "A").json()["error"]
    a, c = _code(world, "A"), _code(world, "C")
    assert error["message"] == (
        f"Speaker 1 must have the lower speaker ID. Swap them: {a} as participant A (Speaker 1), "
        f"{c} as participant B (Speaker 2)."
    )


def test_a_project_that_does_not_ask_takes_either_order(world: dict[str, Any], db: Any) -> None:
    db.get(Project, world["project"].id).speakers_in_id_order = False
    db.commit()
    assert _task(world, "B", "A").status_code == 201


def test_a_file_of_tasks_follows_the_same_rule(world: dict[str, Any], db: Any) -> None:
    a, b, c = (_code(world, n) for n in "ABC")
    csv = f"participant_a,participant_b\n{c},{a}\n{a},{b}\n"
    body = {"project_id": str(world["project"].id), "csv": csv}
    check = world["pa"].post("/api/v1/tasks/import", json=body)
    assert check.status_code == 200, check.text
    rows = [(r["ok"], r["message"]) for r in check.json()["rows"]]
    assert rows[0][0] is False
    assert rows[0][1].startswith("Speaker 1 must have the lower speaker ID. Swap them: ")
    assert rows[1] == (True, "Ready to add")
    added = world["pa"].post("/api/v1/tasks/import", json={**body, "confirm": True}).json()
    assert [r["ok"] for r in added["rows"]] == [False, True]
    assert db.scalar(select(func.count()).select_from(Task)) == 1


def test_a_project_made_through_the_api_asks_it_and_its_admins_may_untick_it(
    db: Any, new_api: Any
) -> None:
    make_user(db, "root@example.org", ["SUPER_ADMIN"])
    root: Api = new_api()
    assert root.login("root@example.org").status_code == 200
    made = root.post(
        "/api/v1/projects",
        json={
            "name": "Client rules",
            "allows_telephony": False,
            "allows_face_to_face": True,
            "consent_mode": "UPLOAD",
        },
    )
    assert made.status_code == 201, made.text
    project = made.json()
    assert project["speakers_in_id_order"] is True
    assert project["qc_takes_recording_length"] is True
    pid = project["id"]
    off = saved(root, pid, speakers_in_id_order=False)
    assert (off["speakers_in_id_order"], off["qc_takes_recording_length"]) == (False, True)
    # Left out (as BODY_KEYS leaves them), each keeps the project's own.
    kept = saved(root, pid, sqc_percent=5)
    assert (kept["speakers_in_id_order"], kept["qc_takes_recording_length"]) == (False, True)
    assert saved(root, pid, qc_takes_recording_length=False)["qc_takes_recording_length"] is False
