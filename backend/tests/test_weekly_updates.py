"""The weekly package updates choose safely (D-205): tools/weekly_updates.py.

A release moves in only once it is at least 7 days old and only within its major version (for
0.x, its minor); a newer major is listed for a person. package.json keeps its layout; uv's
`exclude-newer` date moves and the overrides it has passed go; TECH_STACK.md follows the locks
(TA-ARCH-01); and before the push, every locked package must come from the public registries
with a checksum. The npm and uv calls themselves run in .github/workflows/updates.yml.

Requirements: SEC-004, SEC-015
"""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "weekly_updates", ROOT / "tools" / "weekly_updates.py"
)
assert _spec is not None
assert _spec.loader is not None
wu: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wu)

CUTOFF = datetime(2026, 12, 7, tzinfo=UTC)
OLD = CUTOFF - timedelta(days=3)
NEW = CUTOFF + timedelta(days=3)


def test_a_release_moves_in_only_once_it_is_a_week_old_and_on_the_same_major() -> None:
    released = {
        "9.39.5": OLD - timedelta(days=90),
        "9.39.9": OLD,
        "9.40.1": OLD,
        "9.41.0": NEW,  # too fresh
        "9.42.0-beta.1": OLD,  # not a final release
        "10.0.1": OLD,  # a new major: listed, not moved
        "10.2.0": NEW,
    }
    assert wu.choose("9.39.5", released, CUTOFF) == ("9.40.1", "10.0.1")
    assert wu.choose("9.40.1", released, CUTOFF) == (None, "10.0.1")
    # Nothing newer than what is there, and never backwards.
    assert wu.choose("9.41.0", released, CUTOFF) == (None, "10.0.1")


def test_before_1_0_the_minor_version_is_the_line() -> None:
    released = {"0.162.0": OLD, "0.162.7": OLD, "0.165.2": OLD, "1.0.0": NEW}
    assert wu.choose("0.162.0", released, CUTOFF) == ("0.162.7", "0.165.2")


def test_python_release_numbers_of_any_length_compare_as_numbers() -> None:
    released = {"6.0.12.20260906": OLD, "6.0.12.20261206": OLD, "6.0.12.20261209": NEW}
    assert wu.choose("6.0.12.20260906", released, CUTOFF) == ("6.0.12.20261206", None)
    assert wu.choose("1.0rc1", released, CUTOFF) == (None, None)


def test_package_json_changes_only_the_version_it_moves() -> None:
    text = '{\n  "dependencies": {\n    "vite": "8.3.5",\n    "vitest": "^5.0.5"\n  }\n}\n'
    moved = wu.set_spec(text, "vitest", "^5.0.5", "^5.1.2")
    assert moved == text.replace('"^5.0.5"', '"^5.1.2"')
    assert json.loads(moved)["dependencies"]["vite"] == "8.3.5"
    with pytest.raises(ValueError, match="appears 0 times"):
        wu.set_spec(text, "react", "19.3.1", "19.3.2")


PYPROJECT = """[tool.uv]
package = false
# Only releases at least 7 days old.
exclude-newer = "2026-10-26T00:00:00Z"
# Security fixes are not held back: these two take the fixed release at once.
# filelock (2026-12-06): only the audit tool pulls it in.
exclude-newer-package = { dnspython = "2026-11-15T00:00:00Z", filelock = "2026-12-09T00:00:00Z" }

[tool.ruff]
line-length = 100"""


def test_uv_s_date_moves_and_the_overrides_it_has_passed_go() -> None:
    moved = wu.set_exclude_newer(PYPROJECT, CUTOFF)
    assert 'exclude-newer = "2026-12-07T00:00:00Z"' in moved
    # dnspython's date is passed; filelock's is still ahead and stays.
    assert 'exclude-newer-package = { filelock = "2026-12-09T00:00:00Z" }' in moved
    assert "dnspython" not in moved

    later = wu.set_exclude_newer(PYPROJECT, CUTOFF + timedelta(days=7))
    # None left: the line goes, with its comment; everything else stays.
    assert "exclude-newer-package" not in later
    assert "Security fixes" not in later
    assert "# Only releases at least 7 days old." in later
    assert later.endswith("[tool.ruff]\nline-length = 100")
    # The next week, with no override left, only the date moves.
    assert wu.set_exclude_newer(later, CUTOFF + timedelta(days=14)) == later.replace(
        "2026-12-14", "2026-12-21"
    )


def test_tech_stack_follows_the_lock_files() -> None:
    table = (
        "| Component | Package | Version | Source |\n|---|---|---|---|\n"
        "| ORM | sqlalchemy | 2.1.6 | uv.lock |\n"
        "| Build tool | vite | 8.3.5 | package-lock.json |\n"
        "| Database image | postgres | 16.15-alpine | infra/docker-compose.yml |\n"
    )
    synced = wu.sync_stack(
        table, {"uv.lock": {"sqlalchemy": "2.1.10"}, "package-lock.json": {"vite": "8.3.5"}}
    )
    assert "| ORM | sqlalchemy | 2.1.10 | uv.lock |" in synced
    assert "| Build tool | vite | 8.3.5 | package-lock.json |" in synced
    assert "| Database image | postgres | 16.15-alpine |" in synced


def test_the_repository_s_lock_files_come_only_from_the_public_registries() -> None:
    assert wu.check_sources() == []


def test_a_package_from_anywhere_else_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend").mkdir()
    lock = {
        "packages": {
            "": {"name": "x"},
            "node_modules/vite": {
                "version": "8.3.5",
                "resolved": "https://registry.npmjs.org/vite/-/vite-8.3.5.tgz",
                "integrity": "sha512-x",
            },
            "node_modules/evil": {
                "version": "1.0.0",
                "resolved": "https://example.org/evil-1.0.0.tgz",
                "integrity": "sha512-y",
            },
            "node_modules/nohash": {
                "version": "1.0.0",
                "resolved": "https://registry.npmjs.org/nohash/-/nohash-1.0.0.tgz",
            },
        }
    }
    (tmp_path / "frontend" / "package-lock.json").write_text(json.dumps(lock))
    (tmp_path / "backend" / "uv.lock").write_text(
        "version = 1\n\n"
        '[[package]]\nname = "app"\nversion = "0.1.0"\nsource = { virtual = "." }\n\n'
        '[[package]]\nname = "ruff"\nversion = "0.17.2"\nsource = { registry = "https://pypi.org/simple" }\n'
        'wheels = [{ url = "https://files.pythonhosted.org/r.whl", hash = "sha256:aa" }]\n\n'
        '[[package]]\nname = "bad"\nversion = "1.0"\nsource = { registry = "https://pypi.org/simple" }\n'
        'sdist = { url = "https://example.org/bad-1.0.tar.gz", hash = "sha256:bb" }\n\n'
        '[[package]]\nname = "git"\nversion = "1.0"\nsource = { git = "https://example.org/x" }\n'
    )
    monkeypatch.setattr(wu, "FRONTEND", tmp_path / "frontend")
    monkeypatch.setattr(wu, "BACKEND", tmp_path / "backend")
    problems = wu.check_sources()
    assert len(problems) == 4, problems
    assert any("node_modules/evil" in p for p in problems)
    assert any("node_modules/nohash" in p for p in problems)
    assert any("bad file https://example.org/bad-1.0.tar.gz" in p for p in problems)
    assert any(p.startswith("uv.lock: git from") for p in problems)


def test_npm_takes_the_packages_a_move_newly_needs_by_the_same_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-207: npm writes the lock file from releases published by the cutoff only (--before):
    otherwise a package that a moved one newly needs comes in at its newest release, of any age."""
    front = tmp_path / "frontend"
    front.mkdir()
    (front / "package.json").write_text('{\n  "dependencies": {\n    "vite": "8.3.5"\n  }\n}\n')
    lock = {"packages": {"": {}, "node_modules/vite": {"version": "8.3.5"}}}
    (front / "package-lock.json").write_text(json.dumps(lock))
    monkeypatch.setattr(wu, "FRONTEND", front)
    ran: list[list[str]] = []

    def run(cmd: list[str], cwd: Path) -> bool:
        ran.append(cmd)
        return True

    monkeypatch.setattr(wu, "_run", run)
    summary = wu.Summary(CUTOFF)
    wu.update_npm(CUTOFF, lambda name: {"8.3.5": OLD - timedelta(days=30), "8.4.1": OLD}, summary)
    [cmd] = ran
    assert "--before=2026-12-07T00:00:00Z" in cmd
    assert {"--package-lock-only", "--ignore-scripts"} <= set(cmd)
    assert summary.moved == [("npm", "vite", "8.3.5", "8.4.1", OLD)]


def test_the_summary_lists_what_moved_and_what_needs_a_person() -> None:
    summary = wu.Summary(CUTOFF)
    summary.moved.append(("npm", "vite", "8.3.5", "8.4.1", OLD))
    summary.majors.append(("Python", "cryptography", "50.0.2", "51.0.1"))
    text = summary.markdown()
    assert "| npm | vite | 8.3.5 | 8.4.1 | 2026-12-04 |" in text
    assert "- Python cryptography 50.0.2 -> 51.0.1" in text
    assert "2026-12-07" in text
    assert "Nothing to move" in wu.Summary(CUTOFF).markdown()


def test_the_real_pyproject_takes_the_new_date_and_stays_valid() -> None:
    import tomllib

    text = (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    moved = wu.set_exclude_newer(text, CUTOFF + timedelta(days=60))
    uv = tomllib.loads(moved)["tool"]["uv"]
    assert uv["exclude-newer"] == f"{CUTOFF + timedelta(days=60):%Y-%m-%dT%H:%M:%SZ}"
    assert "exclude-newer-package" not in uv
    assert tomllib.loads(moved)["project"] == tomllib.loads(text)["project"]
