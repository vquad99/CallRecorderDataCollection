#!/usr/bin/env python3
"""Moving the hosted copy to another Render account (D-169): copy one PostgreSQL database into
another, then compare every table on both sides: its row count and a checksum of all its rows.

Run it on a computer that has PostgreSQL 16's client tools (pg_dump, pg_restore, psql) and whose
address is on both databases' allow lists, while the site is stopped on both sides
(docs/DEPLOYMENT.md, "Moving the hosted copy to another Render account"):

    python deploy/render/copy_database.py              copy, then compare
    python deploy/render/copy_database.py compare      compare only
    python deploy/render/copy_database.py --replace    copy again over an earlier copy

It asks for the two External Database URLs without showing them (or reads SOURCE_DB_URL and
TARGET_DB_URL). PG_BIN names the folder of the client tools when they are not on the PATH.

What keeps it safe:
- nothing is written to disk: pg_dump's output goes straight into pg_restore (TLS on both sides);
- the target must be a fresh copy (no project in it) unless --replace is given, so the two
  addresses cannot be swapped by mistake;
- it refuses while the app is still connected to either database (--busy-ok to go on anyway);
- the restore is one transaction: it replaces everything or changes nothing;
- it ends by comparing both sides and says plainly when they differ (exit code 1).

Only the standard library is used.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from urllib.parse import parse_qs, unquote, urlsplit

TOOLS = ("pg_dump", "pg_restore", "psql")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# The same output settings on both sides, so equal rows print the same text.
SAME_TEXT = (
    "-c TimeZone=UTC -c DateStyle=ISO,MDY -c IntervalStyle=postgres "
    "-c extra_float_digits=1 -c bytea_output=hex"
)
# Every table: name, rows, and an md5 over the md5 of each row, in a fixed order.
COMPARE_SQL = r"""
SELECT format(
  'SELECT %L, count(*), coalesce(md5(string_agg(md5(t::text), %L ORDER BY md5(t::text))), %L) FROM public.%I t',
  tablename, '', 'empty', tablename)
FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename
\gexec
"""
# Other sessions of the app's own database user: the site is still running on that side.
BUSY_SQL = (
    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
    "AND usename = current_user AND pid <> pg_backend_pid()"
)

Conn = dict[str, str]


class CopyError(Exception):
    """Something a person must put right; the message says what."""


def connection(url: str) -> Conn:
    """A database URL as the settings PostgreSQL's own tools read from the environment, so the
    password is never on a command line. TLS is required unless the database is on this
    computer or the URL says otherwise."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.split("+")[0]
    if scheme not in ("postgres", "postgresql") or not parts.hostname:
        raise CopyError("not a PostgreSQL address (it starts with postgresql://)")
    name = unquote(parts.path.lstrip("/"))
    if not name or not parts.username:
        raise CopyError("the address needs a user and a database name")
    asked = parse_qs(parts.query).get("sslmode", [""])[0]
    conn = {
        "PGHOST": parts.hostname,
        "PGPORT": str(parts.port or 5432),
        "PGUSER": unquote(parts.username),
        "PGDATABASE": name,
        "PGSSLMODE": asked or ("prefer" if parts.hostname in LOCAL_HOSTS else "require"),
        "PGCONNECT_TIMEOUT": "20",
    }
    if parts.password is not None:
        conn["PGPASSWORD"] = unquote(parts.password)
    return conn


def where(conn: Conn) -> str:
    return f"{conn['PGHOST']}:{conn['PGPORT']}/{conn['PGDATABASE']}"


def tool(name: str) -> str:
    folder = os.environ.get("PG_BIN", "")
    found = shutil.which(name, path=folder) if folder else shutil.which(name)
    if not found:
        raise CopyError(
            f"{name} was not found: put PostgreSQL 16's client tools on the PATH, or set PG_BIN "
            "to their folder"
        )
    return found


def _env(conn: Conn, options: str = "") -> dict[str, str]:
    # Nothing of another PostgreSQL set-up on this computer may leak into the connection.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PG")}
    env.update(conn)
    env["PGOPTIONS"] = f"{SAME_TEXT} {options}".strip()
    return env


def psql(conn: Conn, sql: str) -> str:
    done = subprocess.run(
        [tool("psql"), "-X", "-At", "-F", " ", "-v", "ON_ERROR_STOP=1"],
        input=sql,
        env=_env(conn),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if done.returncode != 0:
        raise CopyError(f"{where(conn)}: {done.stderr.strip() or 'psql failed'}")
    return done.stdout.strip()


def rows(conn: Conn, table: str) -> int | None:
    """How many rows the table has, or None when the database has no such table."""
    if psql(conn, f"SELECT to_regclass('public.{table}') IS NOT NULL") != "t":
        return None
    return int(psql(conn, f"SELECT count(*) FROM public.{table}"))


def major(version_num: int) -> int:
    return version_num // 10000


def server_major(conn: Conn) -> int:
    return major(int(psql(conn, "SHOW server_version_num")))


def tool_major(name: str) -> int:
    out = subprocess.run([tool(name), "--version"], capture_output=True, text=True, check=True)
    found = re.search(r"\(PostgreSQL\) (\d+)", out.stdout)  # "pg_dump (PostgreSQL) 16.10"
    if found is None:
        raise CopyError(f"{name} did not say its version: {out.stdout.strip()}")
    return int(found.group(1))


def migration(conn: Conn) -> str | None:
    if rows(conn, "alembic_version") is None:
        return None
    return psql(conn, "SELECT version_num FROM public.alembic_version") or None


def describe(conn: Conn) -> str:
    tables = psql(conn, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
    return (
        f"{where(conn)}: {tables} tables, {rows(conn, 'users') or 0} users, "
        f"{rows(conn, 'projects') or 0} projects, migration {migration(conn) or 'none'}"
    )


def snapshot(conn: Conn) -> list[str]:
    return [line for line in psql(conn, COMPARE_SQL).splitlines() if line]


def compare(source: Conn, target: Conn, say: Callable[[str], None]) -> bool:
    old, new = snapshot(source), snapshot(target)
    if old and old == new:
        say(f"copy: all {len(new)} tables match (rows and checksums):")
        for line in new:
            say(f"  {line}")
        return True
    say("copy: the databases DIFFER (- the old one, + the new one):")
    for line in sorted(set(old) - set(new)):
        say(f"  - {line}")
    for line in sorted(set(new) - set(old)):
        say(f"  + {line}")
    return False


def check(source: Conn, target: Conn, *, replace: bool, busy_ok: bool) -> None:
    """Everything that must hold before the target is replaced."""
    same = ("PGHOST", "PGPORT", "PGDATABASE")
    if [source[k].lower() for k in same] == [target[k].lower() for k in same]:
        raise CopyError("the old and the new address are the same database")
    old, new, dump = server_major(source), server_major(target), tool_major("pg_dump")
    if dump < old or tool_major("pg_restore") < old:
        raise CopyError(f"the client tools are version {dump}; the old database is {old}")
    if new < old:
        raise CopyError(f"the new database (version {new}) is older than the old one ({old})")
    if not rows(source, "users"):
        raise CopyError("the old database has no users: are the two addresses swapped?")
    if rows(target, "projects") and not replace:
        raise CopyError(
            "the new database already has projects in it. If it holds an earlier copy that may "
            "be replaced, run again with --replace; check first that the addresses are not swapped"
        )
    was, now = migration(source), migration(target)
    if now is not None and was != now:
        raise CopyError(
            f"the two copies run different versions (migration {was} and {now}): deploy the "
            "same commit on both first"
        )
    if not busy_ok:
        for conn, side in ((source, "old"), (target, "new")):
            busy = int(psql(conn, BUSY_SQL))
            if busy:
                raise CopyError(
                    f"the app is still connected to the {side} database ({busy} connections): "
                    "suspend its web, API and worker services first (--busy-ok to go on anyway)"
                )


def copy(source: Conn, target: Conn) -> None:
    """pg_dump | pg_restore. The restore drops what is there and puts the copy in its place, in
    one transaction; lock_timeout makes it stop, not wait for ever, if something still holds a
    table."""
    dump = subprocess.Popen(
        [
            tool("pg_dump"),
            "--format=custom",
            "--schema=public",
            "--no-owner",
            "--no-privileges",
        ],
        env=_env(source),
        stdout=subprocess.PIPE,
    )
    if dump.stdout is None:  # cannot happen with stdout=PIPE; said for the type checker
        raise CopyError("pg_dump could not be started")
    restore = subprocess.Popen(
        [
            tool("pg_restore"),
            f"--dbname={target['PGDATABASE']}",
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--single-transaction",
        ],
        env=_env(target, "-c lock_timeout=30s"),
        stdin=dump.stdout,
    )
    dump.stdout.close()  # pg_dump stops if pg_restore does
    restored, dumped = restore.wait(), dump.wait()
    if restored != 0:
        raise CopyError(
            "the copy failed (see the message above); nothing was changed in the new database"
        )
    if dumped != 0:
        raise CopyError(
            "pg_dump reported an error although the restore went through: the new database may "
            "hold an incomplete copy. Copy again with --replace"
        )


def main(
    argv: list[str] | None = None,
    *,
    ask: Callable[[str], str] = input,
    secret: Callable[[str], str] = getpass.getpass,
    say: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(description="Copy one PostgreSQL database into another.")
    parser.add_argument("action", nargs="?", choices=("copy", "compare"), default="copy")
    parser.add_argument("--replace", action="store_true", help="the target holds an earlier copy")
    parser.add_argument("--busy-ok", action="store_true", help="copy although the app is connected")
    args = parser.parse_args(argv)
    try:
        source = connection(
            os.environ.get("SOURCE_DB_URL") or secret("OLD database, External Database URL: ")
        )
        target = connection(
            os.environ.get("TARGET_DB_URL") or secret("NEW database, External Database URL: ")
        )
        say(f"copy: FROM (old) {describe(source)}")
        say(f"copy: TO   (new) {describe(target)}")
        if args.action == "compare":
            return 0 if compare(source, target, say) else 1
        check(source, target, replace=args.replace, busy_ok=args.busy_ok)
        word = "REPLACE" if args.replace else "COPY"
        say("This replaces everything in the NEW database with the OLD database's data.")
        if ask(f"Type {word} to go on: ").strip() != word:
            say("copy: stopped, nothing was changed")
            return 1
        say("copy: old -> new (pg_dump | pg_restore)")
        copy(source, target)
        if not compare(source, target, say):
            return 1
        say(
            "copy: done. Next: take this computer's address off both databases' allow lists, "
            "then deploy the latest commit on the new ccp-api (its migrate step runs)."
        )
        return 0
    except CopyError as error:
        say(f"copy: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
