"""The platform checks itself and tells the people who run it (D-109): what it looks for, one
email when something new is wrong, a reminder while it stays wrong, one more when all is clear.

Requirements: OPS-006, SEC-001
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text, update

from app import cli
from app.core.email import EmailSendError
from app.main import create_app
from app.modules.exports.models import ExportJob
from app.modules.operations import service as operations
from app.modules.operations.models import OperationAlert
from app.modules.recordings import worker_dispatch
from app.modules.recordings.worker_dispatch import check_operations
from app.modules.settings.models import SystemSetting
from app.modules.telephony.models import Call
from tests import test_export_jobs, test_telephony
from tests.conftest import Api, build_settings, make_project, make_user, read_outbox

pytestmark = pytest.mark.db

audio = test_telephony.audio
world = test_telephony.world
w = test_export_jobs.w


class Unreachable:
    def ping(self) -> None:
        raise ConnectionError("no answer")


def subjects(outbox: Path) -> list[str]:
    return [
        next(line[9:] for line in m.splitlines() if line.startswith("Subject: "))
        for m in read_outbox(outbox)
    ]


def an_hour_later(db: Any) -> None:
    """As if the last message had gone out just over an hour ago."""
    db.execute(
        update(OperationAlert).values(last_emailed_at=datetime.now(UTC) - timedelta(minutes=61))
    )
    db.commit()


def failed_export(db: Any, project: Any, user: Any) -> ExportJob:
    job = ExportJob(
        project_id=project.id,
        requested_by=user.id,
        content="audio",
        scope="approved",
        table_format="csv",
        state="FAILED",
        file_name="audio.zip",
        finished_at=datetime.now(UTC),
    )
    db.add(job)
    db.commit()
    return job


def test_something_new_is_emailed_once_repeated_while_wrong_and_cleared(
    migrated_db: str, outbox: Path
) -> None:
    app = create_app(
        build_settings(
            database_url=migrated_db,
            email_file_dir=str(outbox),
            alert_email="ops@example.org, lead@example.org",
        )
    )
    with app.state.session_factory() as db:
        project = make_project(db, "ALERTS")
        admin = make_user(db, "sa@example.org", ["SUPER_ADMIN"])
        # Nothing wrong: nothing kept, nobody told.
        assert check_operations(app) is None
        assert db.scalars(select(OperationAlert)).all() == []
        assert read_outbox(outbox) == []

        # An export fails: both addresses get one message that says what and where to look.
        job = failed_export(db, project, admin)
        assert check_operations(app) == "problems"
        first = read_outbox(outbox)
        assert len(first) == 2
        assert {m.split("To: ")[1].splitlines()[0] for m in first} == {
            "ops@example.org",
            "lead@example.org",
        }
        assert subjects(outbox)[0] == "[Conversation Collection] 1 thing needs attention"
        assert "- 1 export failed in the last 24 hours. (since " in first[0]
        assert "/status" in first[0]
        assert "OPERATIONS_RUNBOOK.md" in first[0]
        # More of the same thing: not at once (at most one such message an hour) ...
        failed_export(db, project, admin)
        assert check_operations(app) is None
        assert len(read_outbox(outbox)) == 2
        db.expire_all()
        row = db.scalar(select(OperationAlert).where(OperationAlert.code == "EXPORTS_FAILED"))
        assert (row.active, row.count, row.summary) == (
            True,
            2,
            "2 exports failed in the last 24 hours.",
        )
        # ... but within the hour: the new failure is not hidden behind the first (D-167).
        an_hour_later(db)
        assert check_operations(app) == "problems"
        assert len(read_outbox(outbox)) == 4
        assert "- 2 exports failed in the last 24 hours. (since " in read_outbox(outbox)[-1]
        assert check_operations(app) is None, "told: quiet again"

        # Something else goes wrong: a message at once, naming everything that is wrong.
        app.state.storage = Unreachable()
        assert check_operations(app) == "problems"
        assert subjects(outbox)[-1] == "[Conversation Collection] 2 things need attention"
        latest = read_outbox(outbox)[-1]
        assert "File storage does not answer" in latest
        assert "2 exports failed" in latest
        assert len(read_outbox(outbox)) == 6

        # Still wrong a day later: one reminder; not before.
        assert check_operations(app) is None
        db.execute(
            update(OperationAlert).values(last_emailed_at=datetime.now(UTC) - timedelta(hours=25))
        )
        db.commit()
        assert check_operations(app) == "problems"
        assert check_operations(app) is None
        assert len(read_outbox(outbox)) == 8

        # The Super Admin's status page shows the same.
        client = TestClient(app)
        api = Api(client)
        assert api.login("sa@example.org").status_code == 200
        status = api.get("/api/v1/system/status").json()
        assert status["alerts"]["email_configured"] is True
        assert status["alerts"]["recipients"] == 2
        # When it last looked (D-167).
        looked = datetime.fromisoformat(status["alerts"]["checked_at"])
        assert datetime.now(UTC) - looked < timedelta(minutes=1)
        assert [a["code"] for a in status["alerts"]["active"]] == [
            "EXPORTS_FAILED",
            "STORAGE_UNREACHABLE",
        ]
        assert status["alerts"]["active"][0]["count"] == 2

        # Everything is put right: one message says so, and then it is quiet.
        app.state.storage = None
        db.execute(update(ExportJob).values(state="EXPIRED"))
        db.commit()
        assert job.id is not None
        assert check_operations(app) == "all_clear"
        assert subjects(outbox)[-1] == "[Conversation Collection] All clear"
        assert "in order again" in read_outbox(outbox)[-1]
        assert check_operations(app) is None
        assert len(read_outbox(outbox)) == 10
        db.expire_all()
        rows = db.scalars(select(OperationAlert)).all()
        assert [r.active for r in rows] == [False, False]
        assert all(r.resolved_at is not None for r in rows)
        assert api.get("/api/v1/system/status").json()["alerts"]["active"] == []
        client.close()


def test_without_an_address_problems_are_on_the_status_page_only(
    migrated_db: str, outbox: Path
) -> None:
    app = create_app(build_settings(database_url=migrated_db, email_file_dir=str(outbox)))
    with app.state.session_factory() as db:
        failed_export(
            db, make_project(db, "QUIET"), make_user(db, "sa@example.org", ["SUPER_ADMIN"])
        )
        assert check_operations(app) is None
        assert read_outbox(outbox) == []
        client = TestClient(app)
        api = Api(client)
        api.login("sa@example.org")
        alerts = api.get("/api/v1/system/status").json()["alerts"]
        assert (alerts["email_configured"], alerts["recipients"]) == (False, 0)
        assert [a["code"] for a in alerts["active"]] == ["EXPORTS_FAILED"]
        client.close()


def test_a_message_that_cannot_be_sent_is_tried_again_and_one_process_reviews_at_a_time(
    migrated_db: str, outbox: Path
) -> None:
    app = create_app(
        build_settings(
            database_url=migrated_db, email_file_dir=str(outbox), alert_email="ops@example.org"
        )
    )
    working = app.state.email_sender

    class Broken:
        def send(self, message: Any) -> None:
            raise EmailSendError("mail server down")

    with app.state.session_factory() as db:
        failed_export(
            db, make_project(db, "RETRY"), make_user(db, "sa@example.org", ["SUPER_ADMIN"])
        )
        # Another process holds the review: this one leaves everything alone.
        with app.state.engine.connect() as other:
            other.execute(text("SELECT pg_advisory_lock(:k)"), {"k": operations.LOCK_KEY})
            assert check_operations(app) is None
            assert db.scalars(select(OperationAlert)).all() == []
            other.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": operations.LOCK_KEY})
        # The mail server is down: the problem is kept, nobody counts as told.
        app.state.email_sender = Broken()
        assert check_operations(app) is None
        db.expire_all()
        kept = db.scalar(select(OperationAlert))
        assert (kept.active, kept.last_emailed_at) == (True, None)
        # It works again: the message goes out with the next look.
        app.state.email_sender = working
        assert check_operations(app) == "problems"
        assert len(read_outbox(outbox)) == 1


def test_what_it_looks_for_in_recordings_and_calls(w: dict[str, Any]) -> None:
    db, settings = w["db"], w["app"].state.settings
    fine = {"storage": "ok", "redis": "ok"}
    assert operations.find_problems(db, settings, fine) == []
    # A recording whose processing failed, one that has waited far too long, and a phone call
    # whose recording a person must pick.
    db.execute(
        text("UPDATE recordings SET state = 'FAILED' WHERE task_id = :t"), {"t": w["ftf_task"]}
    )
    db.execute(
        text(
            "UPDATE recordings SET state = 'UPLOADED', updated_at = now() - interval '3 hours'"
            " WHERE task_id = :t"
        ),
        {"t": w["phone_task"]},
    )
    db.execute(text("UPDATE calls SET state = 'NEEDS_MATCH'"))
    db.commit()
    found = {p.code: p for p in operations.find_problems(db, settings, fine)}
    assert set(found) == {"RECORDINGS_FAILED", "RECORDINGS_STUCK", "CALLS_NEED_PERSON"}
    assert found["RECORDINGS_FAILED"].summary == (
        "1 recording could not be processed in the last 24 hours."
    )
    assert "waited for processing for over 60 minutes" in found["RECORDINGS_STUCK"].summary
    assert found["CALLS_NEED_PERSON"].count == 1
    # A recording only just uploaded is not "stuck": recovery has not had its time yet.
    db.execute(text("UPDATE recordings SET updated_at = now() WHERE state = 'UPLOADED'"))
    db.commit()
    assert "RECORDINGS_STUCK" not in {p.code for p in operations.find_problems(db, settings, fine)}
    # A failure older than a day no longer counts: the alert can clear (D-167).
    db.execute(
        text(
            "UPDATE recordings SET updated_at = now() - interval '25 hours' WHERE state = 'FAILED'"
        )
    )
    db.commit()
    assert "RECORDINGS_FAILED" not in {p.code for p in operations.find_problems(db, settings, fine)}
    # The parts the platform depends on.
    down = operations.find_problems(db, settings, {"storage": "error", "redis": "error"})
    assert {"STORAGE_UNREACHABLE", "REDIS_UNREACHABLE"} <= {p.code for p in down}


def test_keys_that_do_not_fit_the_stored_data_are_found(w: dict[str, Any]) -> None:
    """After a move to another server or a restore (D-169). A different SECRET_KEY is silent
    without this: stored phone fingerprints stop matching, so a number already registered would
    be accepted again. A different encryption key leaves stored numbers unreadable."""
    db, settings = w["db"], w["app"].state.settings
    fine = {"storage": "ok", "redis": "ok"}

    def codes(using: Any) -> set[str]:
        return {p.code for p in operations.find_problems(db, using, fine)}

    assert db.scalar(text("SELECT count(*) FROM participants WHERE phone_hash IS NOT NULL")) >= 2
    assert codes(settings) == set()

    other_secret = settings.model_copy(
        update={"secret_key": SecretStr("another-servers-generated-secret-0123456789")}
    )
    found = operations.find_problems(db, other_secret, fine)
    assert [p.code for p in found] == ["SECRET_KEY_CHANGED"]
    assert "no longer recognised as a duplicate" in found[0].summary

    old_key = settings.data_encryption_key.get_secret_value()
    new_key = Fernet.generate_key().decode()
    assert codes(settings.model_copy(update={"data_encryption_key": SecretStr(new_key)})) == {
        "ENCRYPTION_KEY_WRONG"
    }
    # A key change under way (new key first, the old one still listed) reads everything.
    rotating = settings.model_copy(
        update={"data_encryption_key": SecretStr(f"{new_key},{old_key}")}
    )
    assert codes(rotating) == set()

    # One odd row among good ones is not a changed key: nothing is reported.
    db.execute(
        text(
            "UPDATE participants SET phone_hash = 'not-a-fingerprint' WHERE id = (SELECT id "
            "FROM participants WHERE phone_hash IS NOT NULL ORDER BY created_at DESC LIMIT 1)"
        )
    )
    db.commit()
    assert codes(settings) == set()
    # With no stored number there is nothing to check, whatever the keys.
    db.execute(text("UPDATE participants SET phone_e164_enc = NULL, phone_hash = NULL"))
    db.commit()
    assert codes(other_secret) == set()


def test_more_of_a_problem_is_told_within_the_hour_but_not_more_often(
    migrated_db: str, outbox: Path
) -> None:
    """D-167: a count above the count last emailed is news, so a new failure is not hidden behind
    an older one; a count that rises every minute still makes one message an hour."""
    app = create_app(
        build_settings(
            database_url=migrated_db, email_file_dir=str(outbox), alert_email="ops@example.org"
        )
    )
    with app.state.session_factory() as db:
        project = make_project(db, "MORE")
        admin = make_user(db, "sa@example.org", ["SUPER_ADMIN"])
        first = failed_export(db, project, admin)
        failed_export(db, project, admin)
        assert check_operations(app) == "problems"
        # One leaves the day's count and a new one fails: still 2, but the new one is news.
        db.execute(
            update(ExportJob)
            .where(ExportJob.id == first.id)
            .values(finished_at=datetime.now(UTC) - timedelta(days=2))
        )
        db.commit()
        assert check_operations(app) is None
        failed_export(db, project, admin)
        assert check_operations(app) is None, "not within the hour of the last message"
        an_hour_later(db)
        assert check_operations(app) == "problems"
        assert len(read_outbox(outbox)) == 2
        # Rising at every look: nothing more until an hour after the last message.
        for _ in range(3):
            failed_export(db, project, admin)
            assert check_operations(app) is None
        assert len(read_outbox(outbox)) == 2
        an_hour_later(db)
        assert check_operations(app) == "problems"
        assert "- 5 exports failed in the last 24 hours. (since " in read_outbox(outbox)[-1]


def test_work_that_nothing_takes_up_is_found(w: dict[str, Any]) -> None:
    """D-167: calls due to be fetched and exports waiting, while no worker takes them."""
    db, settings = w["db"], w["app"].state.settings
    fine = {"storage": "ok", "redis": "ok"}

    def codes() -> dict[str, operations.Problem]:
        return {p.code: p for p in operations.find_problems(db, settings, fine)}

    assert codes() == {}
    # A closed call due for a look PROCESSING_STALE_MINUTES (15) ago: nothing is fetching.
    db.execute(
        update(Call).values(
            state="WAITING_FOR_RECORDING", next_fetch_at=datetime.now(UTC) - timedelta(minutes=10)
        )
    )
    db.commit()
    assert "CALLS_WAITING" not in codes(), "the sweep still has time to send it"
    db.execute(update(Call).values(next_fetch_at=datetime.now(UTC) - timedelta(minutes=16)))
    db.commit()
    assert codes()["CALLS_WAITING"].summary == (
        "The recordings of 1 closed phone call have been due to be fetched for over 15 minutes:"
        " nothing is fetching them."
    )
    # Exports asked for EXPORT_STALE_MINUTES (60) ago and still waiting or being made.
    db.execute(update(Call).values(next_fetch_at=datetime.now(UTC) + timedelta(minutes=30)))
    for state, minutes in (("QUEUED", 61), ("RUNNING", 90), ("QUEUED", 30)):
        db.add(
            ExportJob(
                project_id=uuid.UUID(w["project_id"]),
                requested_by=uuid.UUID(w["mod_id"]),
                content="audio",
                scope="approved",
                table_format="csv",
                state=state,
                file_name="audio.zip",
                created_at=datetime.now(UTC) - timedelta(minutes=minutes),
            )
        )
    db.commit()
    found = codes()
    assert set(found) == {"EXPORTS_WAITING"}, "a call being fetched (claimed) is fine"
    assert found["EXPORTS_WAITING"].summary == (
        "2 exports asked for over 60 minutes ago are not ready yet."
    )


def test_one_failing_step_does_not_stop_the_sweep_or_the_self_check(
    w: dict[str, Any], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """D-167: each step of the sweep is on its own; the self-check at the end always runs."""
    a, ran = w["app"], []

    def broken(app: Any) -> None:
        raise RuntimeError("this step is broken")

    monkeypatch.setattr(worker_dispatch, "check_pending_audio", broken)
    monkeypatch.setattr(worker_dispatch, "fetch_call_recordings", broken)
    monkeypatch.setattr(worker_dispatch, "sweep_exports", lambda app: ran.append("exports"))
    logging.getLogger().addHandler(caplog.handler)  # create_app resets the log set-up
    caplog.set_level(logging.ERROR)
    assert worker_dispatch.recover(a) == 0
    assert ran == ["exports"], "the steps after a broken one still run"
    failed = [
        r.__dict__["step"] for r in caplog.records if r.getMessage() == "recovery_step_failed"
    ]
    assert failed == ["pending_audio_checks", "call_recordings"]
    looked = operations.last_checked(w["db"])
    assert looked is not None
    assert datetime.now(UTC) - looked < timedelta(minutes=1)
    assert a.state.operations_checked_at >= looked


def test_readiness_says_when_the_self_check_has_stopped(w: dict[str, Any]) -> None:
    """D-167: /health/ready is not ready when the self-check has not looked for 5 minutes; never
    before this process has had its first look (CI and container checks call it at once)."""
    db, settings = w["db"], w["app"].state.settings

    def fresh() -> Any:
        app = create_app(settings)  # a process just started (its sweep thread is not running)
        app.state.storage = w["app"].state.storage
        return app

    def ready(app: Any) -> tuple[int, str]:
        answer = TestClient(app).get("/health/ready")
        return answer.status_code, answer.json()["checks"]["self_check"]

    app = fresh()
    assert ready(app) == (200, "starting")
    assert check_operations(app) is None
    assert ready(app) == (200, "ok")
    # Nobody has looked for 6 minutes: not ready, also on the status page.
    stale = (datetime.now(UTC) - timedelta(minutes=6)).isoformat()
    db.execute(
        update(SystemSetting)
        .where(SystemSetting.key == operations.CHECKED_KEY)
        .values(value_text=stale)
    )
    db.commit()
    assert ready(app) == (503, "stale")
    client = TestClient(app)
    sa = Api(client)
    assert sa.login("sa@example.org").status_code == 200
    status = sa.get("/api/v1/system/status").json()
    assert (status["status"], status["checks"]["self_check"]) == ("not_ready", "stale")
    assert datetime.fromisoformat(status["alerts"]["checked_at"]) == datetime.fromisoformat(stale)
    client.close()
    # A process just started is not judged before its own first look ...
    assert ready(fresh()) == (200, "starting")
    # ... nor one that does not sweep (RECOVERY_INTERVAL_SECONDS=0: start-up only).
    app.state.settings = settings.model_copy(update={"recovery_interval_seconds": 0})
    assert ready(app) == (200, "not_configured")
    # Looking again puts it right.
    app.state.settings = settings
    check_operations(app)
    assert ready(app) == (200, "ok")


def test_alert_test_sends_one_message_the_way_alerts_go(
    outbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`python -m app.cli alert-test` (D-167, TM-SEC-04): proof that alerts reach a person."""
    nobody = build_settings(email_file_dir=str(outbox))
    monkeypatch.setattr(cli, "load_settings", lambda: nobody)
    assert cli.main(["alert-test"]) == 1
    assert "ALERT_EMAIL is empty" in capsys.readouterr().out
    assert read_outbox(outbox) == []

    two = build_settings(email_file_dir=str(outbox), alert_email="ops@example.org, b@example.org")
    monkeypatch.setattr(cli, "load_settings", lambda: two)
    assert cli.main(["alert-test"]) == 0
    assert "sent to 2 address(es)" in capsys.readouterr().out
    assert subjects(outbox) == ["[Conversation Collection] Test alert"] * 2
    assert "/status" in read_outbox(outbox)[0]

    class Broken:
        def send(self, message: Any) -> None:
            raise EmailSendError("mail server down")

    monkeypatch.setattr("app.core.email.build_sender", lambda settings: Broken())
    assert cli.main(["alert-test"]) == 1
    assert "sent to 0 of 2 address(es)" in capsys.readouterr().out


def test_alert_send_emails_the_server_s_lines_to_alert_email(
    outbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`python -m app.cli alert-send` (D-204): how the server's own jobs (alerts.sh, the restore
    test) tell a person. Before, their FAILED lines went to a log nobody read on the live server."""
    import io

    lines = "2026-12-14T03:00:00Z backup: FAILED: ccp-x.dump\n\n2026-12-14T03:05:00Z deploy: FAILED: y\n"
    nobody = build_settings(email_file_dir=str(outbox))
    monkeypatch.setattr(cli, "load_settings", lambda: nobody)
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(lines.encode())))
    assert cli.main(["alert-send", "--subject", "x"]) == 1
    assert "ALERT_EMAIL is empty" in capsys.readouterr().out
    assert read_outbox(outbox) == []

    one = build_settings(email_file_dir=str(outbox), alert_email="ops@example.org")
    monkeypatch.setattr(cli, "load_settings", lambda: one)
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(lines.encode())))
    assert cli.main(["alert-send", "--subject", "The server reported\n2 problems"]) == 0
    assert subjects(outbox) == ["[Conversation Collection] The server reported 2 problems"]
    body = read_outbox(outbox)[0]
    assert "backup: FAILED: ccp-x.dump" in body
    assert "deploy: FAILED: y" in body
    assert "/status" in body

    # Nothing to say: no email, and the caller moves on.
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"\n \n")))
    assert cli.main(["alert-send", "--subject", "x"]) == 0
    assert len(read_outbox(outbox)) == 1

    # A long report is cut, and says so.
    many = "".join(f"line {n}\n" for n in range(80)).encode()
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(many)))
    assert cli.main(["alert-send", "--subject", "many"]) == 0
    report = next(m for m in read_outbox(outbox) if "line 0" in m)
    assert "line 49" in report
    assert "line 50" not in report
    assert "... and 30 more lines" in report

    class Broken:
        def send(self, message: Any) -> None:
            raise EmailSendError("mail server down")

    monkeypatch.setattr("app.core.email.build_sender", lambda settings: Broken())
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(lines.encode())))
    assert cli.main(["alert-send", "--subject", "x"]) == 1
    assert "sent to 0 of 1 address(es)" in capsys.readouterr().out
