"""deploy/aws/copy_database.sh keeps Render's database password off command lines.

It used to pass Render's whole URL, password included, as `--dbname=` to psql and pg_dump: anyone
on the server sees command lines in `ps` (security audit 2026-12-08). Now the URL is split inside
the container and the password reaches only the command that talks to Render, in PGPASSWORD. The
pgtools service checks RDS's certificate against Amazon RDS's roots (D-193); the commands that talk
to Render drop that file and require TLS, and RDS keeps the check. The script's own snippet runs
here in bash, with stand-ins for psql, pg_dump and pg_restore.

Requirements: SEC-004
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.test_aws_deploy_waits_for_ci import BASH

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "aws" / "copy_database.sh"
URL = "postgresql://ccp_user:s3cretPassw0rd@dpg-abc.singapore-postgres.render.com/ccp_db"
OPENING = 'sh -c "$SPLIT_URL"\''

needs_bash = pytest.mark.skipif(
    BASH is None, reason="needs bash (Git for Windows' bash on Windows)"
)


def _script() -> str:
    return SCRIPT.read_text().replace("\r\n", "\n")


def _split_url() -> str:
    found = re.search(r"^SPLIT_URL='(.*?)^'$", _script(), re.S | re.M)
    assert found is not None
    return found.group(1)


def _container_command(marker: str) -> str:
    """The shell text the script hands to `sh -c` in the pgtools container, after SPLIT_URL."""
    script = _script()
    start = script.index(OPENING, script.index(marker)) + len(OPENING)
    return script[start : script.index("'", start)]


def _run(tmp: Path, command: str, url: str = URL) -> tuple[subprocess.CompletedProcess[str], str]:
    """Runs `command` after SPLIT_URL; returns the run and what each stand-in was given."""
    assert BASH is not None
    bin_dir, log = tmp / "bin", tmp / "seen.log"
    bin_dir.mkdir(exist_ok=True)
    log.write_text("")
    for name in ("psql", "pg_dump", "pg_restore"):
        lines = (
            f'echo "{name} args: $*"; echo "{name} PGPASSWORD=$PGPASSWORD"; '
            f'echo "{name} TLS=$PGSSLMODE root=${{PGSSLROOTCERT-none}}"'
        )
        stand_in = bin_dir / name
        stand_in.write_text(f'#!/bin/sh\n{{ {lines}; }} >> "{log.as_posix()}"\n', newline="\n")
        stand_in.chmod(0o755)
    environ = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "RENDER_DB_URL": url,
        "PGPASSWORD": "the-rds-password",  # the pgtools service's own (RDS)
        "PGDATABASE": "ccp",
        "PGSSLMODE": "verify-full",  # the pgtools service's own (RDS, D-193)
        "PGSSLROOTCERT": "/etc/ssl/rds/global-bundle.pem",
    }
    done = subprocess.run(  # noqa: S603 (the repository's own snippet, stand-in tools)
        [BASH, "-c", _split_url() + command],
        env=environ,
        capture_output=True,
        text=True,
        check=False,
    )
    return done, log.read_text()


def _args(seen: str) -> list[str]:
    return [line for line in seen.splitlines() if " args: " in line]


@needs_bash
def test_the_comparison_reads_render_with_the_password_off_the_command_line(tmp_path: Path) -> None:
    done, seen = _run(tmp_path, _container_command("compare() {"))
    assert done.returncode == 0, done.stderr
    assert "--dbname=postgresql://ccp_user@dpg-abc.singapore-postgres.render.com/ccp_db" in seen
    assert "psql PGPASSWORD=s3cretPassw0rd" in seen
    assert "psql TLS=require root=none" in seen, "Render's certificate is not an RDS one"
    assert _args(seen)
    assert all("s3cretPassw0rd" not in line for line in _args(seen))


@needs_bash
def test_the_copy_gives_render_s_password_to_pg_dump_only(tmp_path: Path) -> None:
    command = _container_command("Render -> RDS").replace("set -eo pipefail", "set -e")
    done, seen = _run(tmp_path, command)
    assert done.returncode == 0, done.stderr
    assert len(_args(seen)) == 2
    assert all("s3cretPassw0rd" not in line for line in _args(seen))
    assert "pg_dump PGPASSWORD=s3cretPassw0rd" in seen
    assert "pg_restore PGPASSWORD=the-rds-password" in seen, "RDS keeps its own password"
    assert "pg_dump TLS=require root=none" in seen, "Render's certificate is not an RDS one"
    assert "pg_restore TLS=verify-full root=/etc/ssl/rds/global-bundle.pem" in seen


@needs_bash
def test_a_url_without_a_password_is_refused(tmp_path: Path) -> None:
    done, _ = _run(tmp_path, "echo reached", url="postgresql://ccp_user@host/db")
    assert done.returncode == 1
    assert "RENDER_DB_URL holds no password" in done.stderr
    assert "reached" not in done.stdout
