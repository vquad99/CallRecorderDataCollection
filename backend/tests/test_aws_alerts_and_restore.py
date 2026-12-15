"""The server emails its own failures, and tests a restore of its backup every month (D-204).

deploy/aws/alerts.sh (ccp-alerts.timer, every 5 minutes) sends each new FAILED line of the
operations log, and each push CI stopped, to ALERT_EMAIL once. Before, those lines went to a log
that nothing read: the live server has no CloudWatch agent. deploy/aws/restore_check.sh
(ccp-restore-check.timer, monthly) restores the newest dump into a throwaway database with no
network, checks it and deletes it; the restore had never been tried (security audit 2026-12-08).

These run the real scripts in bash with stand-ins for compose.sh (the app's commands) and docker;
CI's aws-stack job runs restore_check.sh against a real database. Skipped without bash and git.

Requirements: OPS-002, OPS-007
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.test_aws_deploy_waits_for_ci import BASH

ROOT = Path(__file__).resolve().parents[2]
AWS = ROOT / "deploy" / "aws"
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash and git")

COMPOSE = r"""#!/bin/sh
echo "compose $*" >> "$CALLS"
case "$*" in
  *alert-send*)
    n=$(ls "$SENT" | wc -l | tr -d ' ')
    cat > "$SENT/$n.txt"
    echo "$*" > "$SENT/$n.args"
    exit "${SEND_EXIT:-0}" ;;
  *backup-list*)
    printf 'backups/db/ccp-1.dump 10 2026-12-01T20:30:00Z\nbackups/db/ccp-2.dump 14 2026-12-02T20:30:00Z\n' ;;
  *backup-download*)
    [ "${DOWNLOAD_EXIT:-0}" = 0 ] || exit 1
    printf 'PGDMP-stand-in' ;;
  *"config --images"*)
    printf 'ccp-api:abc\npostgres:16.15-alpine@sha256:aa\nredis:7.4\n' ;;
esac
"""

DOCKER = r"""#!/bin/sh
echo "docker $*" >> "$CALLS"
case "$1" in
  ps) [ -z "${LEFTOVER:-}" ] || echo "$LEFTOVER" ;;
  run) echo container-id ;;
  exec)
    case "$*" in
      *pg_isready*) exit 0 ;;
      *pg_restore*)
        cat > /dev/null
        [ "${RESTORE_EXIT:-0}" = 0 ] || { echo "ERROR: COPY users, line 1: a person's row" >&2; exit 1; } ;;
      *alembic_version*) echo "${VERSION:-0051}" ;;
      *information_schema*) echo 38 ;;
      *"FROM users"*) echo "${USERS:-3}" ;;
      *) echo 2 ;;
    esac ;;
esac
"""


def _write(path: Path, text: str, mode: int = 0o644) -> None:
    path.write_text(text, newline="\n")
    path.chmod(mode)


class Box:
    """/opt/ccp on the server, cut down: the two scripts, one migration, stand-ins."""

    def __init__(self, tmp: Path) -> None:
        self.aws = tmp / "opt" / "deploy" / "aws"
        self.aws.mkdir(parents=True)
        for name in ("alerts.sh", "restore_check.sh"):
            (self.aws / name).write_bytes((AWS / name).read_bytes().replace(b"\r\n", b"\n"))
        (self.aws / ".state").mkdir()
        _write(self.aws / ".state" / "live", "abc123\n")
        _write(self.aws / "compose.sh", COMPOSE, 0o755)
        versions = tmp / "opt" / "backend" / "app" / "db" / "migrations" / "versions"
        versions.mkdir(parents=True)
        _write(versions / "0051_address_proof_pages.py", 'revision: str = "0051"\n')
        self.bin = tmp / "bin"
        self.bin.mkdir()
        _write(self.bin / "docker", DOCKER, 0o755)
        self.calls = tmp / "calls.log"
        self.sent = tmp / "sent"
        self.sent.mkdir()
        self.ops_log = tmp / "operations.log"

    def run(self, script: str, **env: str) -> subprocess.CompletedProcess[str]:
        assert BASH is not None
        environ = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            "OPS_LOG": self.ops_log.as_posix(),
            "CALLS": self.calls.as_posix(),
            "SENT": self.sent.as_posix(),
            **env,
        }
        return subprocess.run(  # noqa: S603 (the repository's own script on a throwaway copy)
            [BASH, (self.aws / script).as_posix()],
            env=environ,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def log(self, *lines: str) -> None:
        with self.ops_log.open("a", newline="\n") as handle:
            for line in lines:
                handle.write(f"2026-12-14T03:00:00Z {line}\n")

    def emails(self) -> list[tuple[str, str]]:
        """(arguments, body) of each alert-send, in order."""
        found = sorted(self.sent.glob("*.txt"), key=lambda p: int(p.stem))
        return [(p.with_suffix(".args").read_text(), p.read_text()) for p in found]

    @property
    def offset(self) -> int:
        return int((self.aws / ".state" / "alerts-offset").read_text())

    def calls_text(self) -> str:
        return self.calls.read_text() if self.calls.exists() else ""


@needs_bash
def test_alerts_start_at_the_end_then_email_each_failure_once(tmp_path: Path) -> None:
    box = Box(tmp_path)
    box.log("backup: FAILED: an old one, from before the watch")
    assert box.run("alerts.sh").returncode == 0
    assert box.emails() == []
    assert box.offset == box.ops_log.stat().st_size

    box.log(
        "deploy: abc is live (feat: something)",
        "backup: FAILED: ccp-20261214T203000Z.dump",
        "deploy: def not deployed: CI failed (CI: failure)",
        "deploy: 123 not deployed: CI waiting (CI: in_progress)",
        "verify-assets: ok",
    )
    done = box.run("alerts.sh")
    assert done.returncode == 0, done.stderr
    [(args, body)] = box.emails()
    assert "exec -T api python -m app.cli alert-send --subject The server reported 2 problems" in (
        args
    )
    assert "backup: FAILED: ccp-20261214T203000Z.dump" in body
    assert "not deployed: CI failed" in body
    assert "is live" not in body
    assert "CI waiting" not in body
    assert "verify-assets: ok" not in body
    assert "an old one" not in body
    assert box.offset == box.ops_log.stat().st_size

    # Nothing new: nothing sent.
    assert box.run("alerts.sh").returncode == 0
    assert len(box.emails()) == 1


@needs_bash
def test_a_send_that_failed_is_tried_again(tmp_path: Path) -> None:
    box = Box(tmp_path)
    box.log("deploy: started")
    box.run("alerts.sh")
    start = box.offset
    box.log("restore-check: FAILED: backups/db/ccp-2.dump did not restore")

    failed = box.run("alerts.sh", SEND_EXIT="1")
    assert failed.returncode == 1
    assert "trying again" in failed.stderr
    # Tried in the api container, then in one of its own; the position stays.
    assert "compose run --rm --no-deps -T api python -m app.cli alert-send" in box.calls_text()
    assert box.offset == start

    assert box.run("alerts.sh").returncode == 0
    args, body = box.emails()[-1]
    assert "The server reported a problem" in args
    assert "restore-check: FAILED" in body
    assert box.offset == box.ops_log.stat().st_size


@needs_bash
def test_a_rotated_log_is_read_from_the_top(tmp_path: Path) -> None:
    box = Box(tmp_path)
    box.log("deploy: FAILED: settings change on abc")
    _write(box.aws / ".state" / "alerts-offset", "999999\n")  # logrotate's copytruncate
    assert box.run("alerts.sh").returncode == 0
    [(_, body)] = box.emails()
    assert "deploy: FAILED: settings change on abc" in body


@needs_bash
def test_the_restore_test_restores_the_newest_dump_apart_and_reports(tmp_path: Path) -> None:
    box = Box(tmp_path)
    done = box.run("restore_check.sh")
    assert done.returncode == 0, done.stdout + done.stderr
    log = box.ops_log.read_text()
    assert (
        "restore-check: ok: backups/db/ccp-2.dump (14 bytes) restored into a throwaway database: "
        "38 tables, 3 users, 2 projects, 2 participants, 2 tasks; migration 0051"
    ) in log
    calls = box.calls_text()
    assert "backup-download backups/db/ccp-2.dump" in calls  # the newest one
    started = re.search(r"docker run -d --name (ccp-restore-check-\d+) --network none ", calls)
    assert started, calls
    assert "postgres:16.15-alpine@sha256:aa" in calls  # the image the dumps are made with
    # As the image's postgres user, without Linux powers (rule 9, D-207).
    assert "--user postgres --cap-drop ALL --security-opt no-new-privileges" in calls
    # The container goes with its volume, which holds the restored copy of the data (D-207).
    assert f"docker rm -fv {started.group(1)}" in calls
    # The live database is never asked: no command goes to the db service.
    assert " db " not in calls
    [(args, body)] = box.emails()
    assert "Monthly backup restore test passed" in args
    assert "38 tables, 3 users" in body


@needs_bash
@pytest.mark.parametrize(
    ("env", "said"),
    [
        (
            {"DOWNLOAD_EXIT": "1"},
            "ccp-2.dump could not be downloaded, or does not match its SHA-256",
        ),
        ({"RESTORE_EXIT": "1"}, "ccp-2.dump did not restore"),
        ({"VERSION": "9999"}, "is at migration '9999', which this code does not have"),
        ({"VERSION": "0051' OR 1=1"}, "has no usable migration number"),
        ({"USERS": "0"}, "restored with no users"),
    ],
)
def test_a_restore_that_fails_is_logged_for_the_email_and_cleaned_up(
    tmp_path: Path, env: dict[str, str], said: str
) -> None:
    box = Box(tmp_path)
    done = box.run("restore_check.sh", **env)
    assert done.returncode == 1
    log = box.ops_log.read_text()
    assert "restore-check: FAILED: " in log
    assert said in log
    # pg_restore's words can quote rows: the journal gets them, the log and the email do not.
    assert "a person's row" not in log
    assert box.emails() == []  # ccp-alerts emails the FAILED line
    if "docker run" in box.calls_text():
        assert "docker rm -fv ccp-restore-check-" in box.calls_text()


@needs_bash
def test_a_throwaway_database_left_by_a_killed_run_goes_first(tmp_path: Path) -> None:
    """D-207: a run killed outright (no EXIT trap) leaves its container and the copy of the data
    in it; the next run removes both before it starts its own."""
    box = Box(tmp_path)
    done = box.run("restore_check.sh", LEFTOVER="0a1b2c3d4e5f")
    assert done.returncode == 0, done.stdout + done.stderr
    calls = box.calls_text()
    assert "docker rm -fv 0a1b2c3d4e5f" in calls
    assert calls.index("docker rm -fv 0a1b2c3d4e5f") < calls.index("docker run")


def test_every_timer_is_installed_and_switched_on() -> None:
    """A new job must also start on a new server (bootstrap.sh) - and on the live one by hand."""
    units = AWS / "systemd"
    timers = sorted(p.stem for p in units.glob("*.timer"))
    assert {"ccp-alerts", "ccp-restore-check"} <= set(timers)
    for name in timers:
        assert (units / f"{name}.service").exists(), name
    bootstrap = (AWS / "bootstrap.sh").read_text()
    enabled = re.findall(r"systemctl enable --now ((?:\\\n|[^\n])+)", bootstrap)
    switched = {t for line in enabled for t in re.findall(r"(ccp-[\w-]+)\.timer", line)}
    assert switched == set(timers)
