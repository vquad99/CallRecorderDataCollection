"""Moving the hosted copy to another Render account (D-169): deploy/render/copy_database.py copies
the old database into the new one and proves both sides equal. It replaces everything in its
target, so what it refuses matters as much as what it copies.

The full run needs PostgreSQL's own client tools (pg_dump, pg_restore, psql; PG_BIN names their
folder when they are not on the PATH) at the server's version or newer; without them that test is
skipped and says so.

Requirements: OPS-002, OPS-004, SEC-008
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app import cli
from tests import test_export_jobs, test_telephony
from tests.conftest import alembic_config, build_settings, reset_schema

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "copy_database", ROOT / "deploy" / "render" / "copy_database.py"
)
assert _spec is not None
assert _spec.loader is not None
copy_database: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(copy_database)

# A project with a phone call and a face-to-face recording, both finished: users, participants,
# tasks, recordings, calls and an audit trail to carry across.
audio = test_telephony.audio
world = test_telephony.world
w = test_export_jobs.w


def test_an_address_becomes_settings_the_tools_read_and_never_a_command_line() -> None:
    conn = copy_database.connection(
        "postgresql://ccp:p%40ss%2Fw%3Ard@dpg-example-a.singapore-postgres.render.com/ccp_abc"
    )
    assert conn == {
        "PGHOST": "dpg-example-a.singapore-postgres.render.com",
        "PGPORT": "5432",
        "PGUSER": "ccp",
        "PGDATABASE": "ccp_abc",
        "PGSSLMODE": "require",  # an address on the internet is never spoken to in the clear
        "PGCONNECT_TIMEOUT": "20",
        "PGPASSWORD": "p@ss/w:rd",
    }
    local = copy_database.connection("postgresql+psycopg://ccp@127.0.0.1:55432/ccp_test")
    assert (local["PGSSLMODE"], local["PGPORT"]) == ("prefer", "55432")
    assert "PGPASSWORD" not in local
    asked = copy_database.connection("postgres://u:p@db.example.org/x?sslmode=verify-full")
    assert asked["PGSSLMODE"] == "verify-full"
    for bad in ("https://example.org/x", "postgresql://example.org/x", "postgresql://u@h/"):
        with pytest.raises(copy_database.CopyError):
            copy_database.connection(bad)
    assert copy_database.where(conn) == "dpg-example-a.singapore-postgres.render.com:5432/ccp_abc"
    assert "p@ss" not in copy_database.where(conn)


def _plain(url: str) -> str:
    """The address as the tool is given it: Render's form, with the password in it."""
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def _tools_fit(url: str) -> str | None:
    """None when the client tools can copy this server, else why not."""
    folder = os.environ.get("PG_BIN") or None
    for name in copy_database.TOOLS:
        if not shutil.which(name, path=folder):
            return f"{name} is not installed"
    server = copy_database.server_major(copy_database.connection(_plain(url)))
    have = copy_database.tool_major("pg_dump")
    return None if have >= server else f"pg_dump {have} is older than the server ({server})"


@pytest.fixture
def fresh_copy(test_database_url: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """A second database as a new account starts with: migrated, the first Super Admin only."""
    name = (make_url(test_database_url).database or "") + "_copy_test"
    url = make_url(test_database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(test_database_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}):
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    reset_schema(url)
    monkeypatch.setattr(cli, "load_settings", lambda: build_settings(database_url=url))
    monkeypatch.setenv("ADMIN_EMAIL", "new-account@example.org")
    monkeypatch.setenv("ADMIN_PASSWORD", "a-strong-admin-password")
    monkeypatch.delenv("ALLOW_DEMO_SEED", raising=False)
    assert cli.main(["prepare-deploy"]) == 0
    return url


def _count(url: str, table: str) -> int:
    engine = create_engine(url)
    with engine.connect() as conn:
        found = int(conn.scalar(text(f"SELECT count(*) FROM {table}")) or 0)  # noqa: S608 - fixed text, no input
    engine.dispose()
    return found


@pytest.mark.db
def test_the_copy_replaces_the_new_database_and_proves_both_sides_equal(
    w: dict[str, Any],
    test_database_url: str,
    fresh_copy: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = _tools_fit(test_database_url)
    if missing:
        pytest.skip(f"the copy itself was NOT RUN: {missing}")
    old, new = _plain(test_database_url), _plain(fresh_copy)
    monkeypatch.setenv("SOURCE_DB_URL", old)
    monkeypatch.setenv("TARGET_DB_URL", new)
    said: list[str] = []
    typed: list[str] = []

    def run(*argv: str, answer: str = "COPY") -> int:
        said.clear()

        def ask(prompt: str) -> str:
            typed.append(prompt)
            return answer

        return int(copy_database.main(list(argv), ask=ask, say=said.append))

    def out() -> str:
        return "\n".join(said)

    assert (_count(fresh_copy, "users"), _count(fresh_copy, "projects")) == (1, 0)
    users, audit = _count(test_database_url, "users"), _count(test_database_url, "audit_logs")
    assert users > 1
    assert _count(test_database_url, "projects") >= 1

    # The site is still running on the old side (this test's own connections): refused, and the
    # new database is as it was.
    assert run() == 1
    assert "still connected to the old database" in out()
    assert typed == [], "it never got as far as asking"
    assert _count(fresh_copy, "users") == 1

    # The wrong word stops it.
    assert run("--busy-ok", answer="yes") == 1
    assert "nothing was changed" in out()
    assert _count(fresh_copy, "users") == 1

    # The copy: everything in the new database is the old database's, table by table.
    assert run("--busy-ok") == 0, out()
    assert "FROM (old)" in said[0]
    assert "TO   (new)" in said[1]
    assert "tables match (rows and checksums)" in out()
    assert "copy: done" in said[-1]
    assert _count(fresh_copy, "users") == users
    assert _count(fresh_copy, "audit_logs") == audit
    engine = create_engine(fresh_copy)
    with engine.connect() as conn:
        emails = set(conn.scalars(text("SELECT email FROM users")))
        version = conn.scalar(text("SELECT version_num FROM alembic_version"))
        # What keeps the audit log append-only came across with the table.
        triggers = conn.scalar(
            text("SELECT count(*) FROM pg_trigger WHERE tgrelid = 'audit_logs'::regclass")
        )
    engine.dispose()
    assert "new-account@example.org" not in emails, "the new account's own first admin is replaced"
    assert version == _head()
    assert triggers
    assert old.rsplit("@", 1)[0] not in out(), "no address with its password is printed"

    # A second run finds projects in the new database: the two addresses may be swapped, so it
    # refuses unless told the target holds an earlier copy (and then asks for another word).
    assert run("--busy-ok") == 1
    assert "already has projects" in out()
    assert run("--busy-ok", "--replace", answer="COPY") == 1
    assert run("--busy-ok", "--replace", answer="REPLACE") == 0, out()

    # Compare only: a single changed value on one side is found.
    assert run("compare") == 0
    engine = create_engine(fresh_copy)
    with engine.begin() as conn:
        conn.execute(text("UPDATE projects SET name = name || ' (changed)'"))
    engine.dispose()
    assert run("compare") == 1
    assert "DIFFER" in out()
    assert "projects" in out()

    # The same database twice is never copied onto itself.
    monkeypatch.setenv("TARGET_DB_URL", old)
    assert run("--busy-ok") == 1
    assert "the same database" in out()


def _head() -> str:
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(alembic_config("postgresql+psycopg://x@localhost/x"))
    return str(head.get_current_head())
