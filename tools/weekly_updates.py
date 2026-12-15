#!/usr/bin/env python3
"""The weekly package updates on main (D-205), run by .github/workflows/updates.yml.

    python3 tools/weekly_updates.py [--days 7] [--summary FILE]

Moves each npm package named in frontend/package.json, and each Python package in
backend/uv.lock, to the newest release of the same major version (for 0.x, the same minor) that
was published at least DAYS days ago: a hijacked release is usually found and pulled within days
(Trivy, March 2026). A newer major version is only listed; it needs a person. npm rewrites its
lock file without running any package's code (--package-lock-only --ignore-scripts), and from
releases published by the same day only (--before), so a package that a moved one newly needs
waits its 7 days too (D-207); uv moves
exactly the chosen versions (uv lock -P name==version), after `exclude-newer` in
backend/pyproject.toml moves to the same day (D-023's date, moved by hand before; an override in
`exclude-newer-package` that this date has passed is dropped). docs/TECH_STACK.md's table
follows the lock files (TA-ARCH-01). Prints `changed=true` or `changed=false` for
$GITHUB_OUTPUT; the summary is Markdown for the run's page and the commit message.

    python3 tools/weekly_updates.py --check-sources

The push job's check before it commits: every package in the two lock files comes from the
public registries with a checksum, so an update cannot point at a file anywhere else.

Standard library only: it runs before anything is installed.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
BACKEND = ROOT / "backend"
STACK = ROOT / "docs" / "TECH_STACK.md"
NPM_REGISTRY = "https://registry.npmjs.org/"
PYPI_INDEX = "https://pypi.org/simple"
PYPI_FILES = "https://files.pythonhosted.org/"
# A final release: numbers only (no rc, beta, dev or post).
FINAL = re.compile(r"\d+(?:\.\d+)*")

Releases = dict[str, datetime]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write(path: Path, text: str) -> None:
    """Keeps the file's own line endings (a Windows checkout has CRLF)."""
    crlf = b"\r\n" in path.read_bytes() if path.exists() else False
    path.write_text(text, encoding="utf-8", newline="\r\n" if crlf else "\n")


def version_key(version: str) -> tuple[int, ...] | None:
    return (
        tuple(int(part) for part in version.split("."))
        if FINAL.fullmatch(version)
        else None
    )


def line_of(key: tuple[int, ...]) -> tuple[int, ...]:
    """The release line updates stay on: the major version, or 0.minor before 1.0."""
    return key[:2] if key[0] == 0 else key[:1]


def choose(
    current: str, released: Releases, cutoff: datetime
) -> tuple[str | None, str | None]:
    """(the newest release on current's line published by cutoff and newer than current,
    the newest release on a later line published by cutoff)."""
    now = version_key(current)
    if now is None:
        return None, None
    best: tuple[tuple[int, ...], str] | None = None
    later: tuple[tuple[int, ...], str] | None = None
    for version, when in released.items():
        key = version_key(version)
        if key is None or when > cutoff or key <= now:
            continue
        if line_of(key) == line_of(now):
            if best is None or key > best[0]:
                best = (key, version)
        elif line_of(key) > line_of(now) and (later is None or key > later[0]):
            later = (key, version)
    return (best[1] if best else None), (later[1] if later else None)


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def npm_releases(name: str) -> Releases:
    npm = shutil.which("npm") or "npm"
    done = subprocess.run(  # noqa: S603 (npm, a package name from package.json)
        [npm, "view", name, "time", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    times = json.loads(done.stdout)
    return {v: _when(t) for v, t in times.items() if v not in ("created", "modified")}


def pypi_releases(name: str) -> Releases:
    url = f"https://pypi.org/pypi/{name}/json"
    with urllib.request.urlopen(url, timeout=30) as answer:
        data = json.load(answer)
    out: Releases = {}
    for version, files in data.get("releases", {}).items():
        kept = [f["upload_time_iso_8601"] for f in files if not f.get("yanked")]
        if kept:
            out[version] = min(_when(t) for t in kept)
    return out


def npm_locked() -> dict[str, str]:
    data = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))
    return {
        key.removeprefix("node_modules/"): meta["version"]
        for key, meta in data.get("packages", {}).items()
        if key.startswith("node_modules/")
        and key.count("node_modules/") == 1
        and "version" in meta
    }


def uv_locked() -> dict[str, str]:
    data = tomllib.loads((BACKEND / "uv.lock").read_text(encoding="utf-8"))
    return {
        p["name"]: p["version"]
        for p in data.get("package", [])
        if "version" in p and "registry" in p.get("source", {})
    }


def uv_direct() -> set[str]:
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))
    specs = list(project.get("project", {}).get("dependencies", []))
    for group in project.get("dependency-groups", {}).values():
        specs.extend(s for s in group if isinstance(s, str))
    return {
        re.split(r"[<>=!~\[; ]", s, maxsplit=1)[0].lower().replace("_", "-")
        for s in specs
    }


def set_exclude_newer(text: str, day: datetime) -> str:
    """backend/pyproject.toml with uv's `exclude-newer` at `day`, and the overrides in
    `exclude-newer-package` that `day` has passed dropped (with their comment, if none is left)."""
    stamp = f"{day:%Y-%m-%dT%H:%M:%SZ}"
    lines = text.split("\n")
    at = [i for i, line in enumerate(lines) if line.startswith("exclude-newer = ")]
    if len(at) != 1:
        raise ValueError("backend/pyproject.toml needs one `exclude-newer = ` line")
    lines[at[0]] = f'exclude-newer = "{stamp}"'
    found = [
        i
        for i, line in enumerate(lines)
        if line.startswith("exclude-newer-package = {")
    ]
    if found:
        i = found[0]
        kept = [
            (name, when)
            for name, when in re.findall(r'([\w.-]+) = "([^"]+)"', lines[i])
            if _when(when) > day
        ]
        if kept:
            lines[i] = (
                "exclude-newer-package = { "
                + ", ".join(f'{n} = "{w}"' for n, w in kept)
                + " }"
            )
        else:  # the line and the comment above it, back to the exclude-newer line
            start = i
            while start - 1 > at[0] and lines[start - 1].startswith("#"):
                start -= 1
            del lines[start : i + 1]
    return "\n".join(lines)


def set_spec(text: str, name: str, old: str, new: str) -> str:
    """package.json with one package's version changed, the rest of the file untouched."""
    pattern = re.compile(rf'("{re.escape(name)}":\s*"){re.escape(old)}(")')
    changed, count = pattern.subn(rf"\g<1>{new}\g<2>", text)
    if count != 1:
        raise ValueError(f"{name} {old} appears {count} times in package.json")
    return changed


def sync_stack(text: str, versions: dict[str, dict[str, str]]) -> str:
    """docs/TECH_STACK.md with the lock files' versions in its table (TA-ARCH-01)."""
    out = []
    for row in text.split("\n"):
        cells = row.split("|")
        if len(cells) >= 6 and cells[4].strip() in versions:
            package, version = cells[2].strip(), cells[3].strip()
            actual = versions[cells[4].strip()].get(package)
            if actual and actual != version:
                cells[3] = cells[3].replace(version, actual)
                row = "|".join(cells)
        out.append(row)
    return "\n".join(out)


def check_sources() -> list[str]:
    """Every locked package comes from the public registry, with its checksum."""
    problems = []
    lock = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))
    for key, meta in lock.get("packages", {}).items():
        if not key or meta.get("link"):
            continue
        resolved = meta.get("resolved", "")
        if not resolved.startswith(NPM_REGISTRY) or not meta.get("integrity"):
            problems.append(f"package-lock.json: {key} from {resolved or 'nowhere'}")
    data = tomllib.loads((BACKEND / "uv.lock").read_text(encoding="utf-8"))
    for p in data.get("package", []):
        source = p.get("source", {})
        if source.get("virtual") == "." or source.get("editable") == ".":
            continue
        if source.get("registry") != PYPI_INDEX:
            problems.append(f"uv.lock: {p['name']} from {source}")
            continue
        files = ([p["sdist"]] if "sdist" in p else []) + p.get("wheels", [])
        for f in files:
            if not f.get("url", "").startswith(PYPI_FILES) or not f.get("hash"):
                problems.append(f"uv.lock: {p['name']} file {f.get('url', '?')}")
    return problems


def _run(cmd: list[str], cwd: Path) -> bool:
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)  # noqa: S603 (npm/uv)
    if done.returncode != 0:
        print(done.stdout[-2000:] + done.stderr[-2000:], file=sys.stderr)
    return done.returncode == 0


def update_npm(
    cutoff: datetime, releases: Callable[[str], Releases], summary: Summary
) -> None:
    path = FRONTEND / "package.json"
    lock_path = FRONTEND / "package-lock.json"
    saved = {path: path.read_bytes(), lock_path: lock_path.read_bytes()}
    text = read(path)
    manifest = json.loads(text)
    locked = npm_locked()
    moves = []
    for section in ("dependencies", "devDependencies"):
        for name, spec in manifest.get(section, {}).items():
            found = re.fullmatch(r"([\^~]?)(\d+(?:\.\d+)*)", spec)
            if not found:
                continue
            prefix = found.group(1)
            current = locked.get(name, found.group(2))
            released = releases(name)
            best, later = choose(current, released, cutoff)
            if later:
                summary.majors.append(("npm", name, current, later))
            if best:
                text = set_spec(text, name, spec, prefix + best)
                moves.append(("npm", name, current, best, released[best]))
    if not moves:
        return
    write(path, text)
    npm = shutil.which("npm") or "npm"
    if _run(
        [
            npm,
            "install",
            "--package-lock-only",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            # Indirect packages too: without it npm takes their newest release, of any age.
            f"--before={cutoff:%Y-%m-%dT%H:%M:%SZ}",
        ],
        FRONTEND,
    ):
        summary.moved.extend(moves)
    else:
        for saved_path, data in saved.items():
            saved_path.write_bytes(data)
        summary.notes.append(
            "npm could not write its lock file with the new versions: none moved"
        )


def update_uv(
    cutoff: datetime, releases: Callable[[str], Releases], summary: Summary
) -> None:
    locked = uv_locked()
    direct = uv_direct()
    picks = []
    for name, current in sorted(locked.items()):
        released = releases(name)
        best, later = choose(current, released, cutoff)
        if later and name in direct:
            summary.majors.append(("Python", name, current, later))
        if best:
            picks.append((name, best))
    if not picks:
        return
    project = BACKEND / "pyproject.toml"
    lock = BACKEND / "uv.lock"
    saved = {project: project.read_bytes(), lock: lock.read_bytes()}
    write(project, set_exclude_newer(read(project), cutoff))
    uv = shutil.which("uv") or "uv"
    if not _run(
        [
            uv,
            "lock",
            *[a for n, v in picks for a in ("--upgrade-package", f"{n}=={v}")],
        ],
        BACKEND,
    ):
        # One that cannot move (another package caps it) must not hold back the rest.
        for name, version in picks:
            if not _run(
                [uv, "lock", "--upgrade-package", f"{name}=={version}"], BACKEND
            ):
                summary.notes.append(
                    f"{name} {version}: uv could not lock it with the rest"
                )
    after = uv_locked()
    if after == locked:
        for saved_path, data in saved.items():
            saved_path.write_bytes(data)
        return
    for name, version in sorted(after.items()):
        if locked.get(name) != version:
            when = releases(name).get(version)
            summary.moved.append(
                ("Python", name, locked.get(name, "(new)"), version, when)
            )


class Summary:
    def __init__(self, cutoff: datetime) -> None:
        self.cutoff = cutoff
        self.moved: list[tuple[str, str, str, str, datetime | None]] = []
        self.majors: list[tuple[str, str, str, str]] = []
        self.notes: list[str] = []

    def markdown(self) -> str:
        lines = [
            "Weekly package updates (D-205): releases published by "
            f"{self.cutoff:%Y-%m-%d} (a week ago), within each package's major version.",
            "",
        ]
        if self.moved:
            lines += ["| | Package | From | To | Released |", "|---|---|---|---|---|"]
            for kind, name, old, new, when in self.moved:
                day = f"{when:%Y-%m-%d}" if when else "?"
                lines.append(f"| {kind} | {name} | {old} | {new} | {day} |")
        else:
            lines.append("Nothing to move this week.")
        if self.majors:
            lines += ["", "Newer major versions, to move by hand:", ""]
            lines += [
                f"- {kind} {name} {old} -> {new}"
                for kind, name, old, new in self.majors
            ]
        if self.notes:
            lines += ["", *[f"- {note}" for note in self.notes]]
        return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--check-sources", action="store_true")
    args = parser.parse_args(argv)
    if args.check_sources:
        problems = check_sources()
        for problem in problems:
            print(f"not from the public registry: {problem}")
        print(f"check-sources: {len(problems)} problem(s)")
        return 1 if problems else 0

    cutoff = (datetime.now(UTC) - timedelta(days=args.days)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    summary = Summary(cutoff)
    update_npm(cutoff, functools.cache(npm_releases), summary)
    update_uv(cutoff, functools.cache(pypi_releases), summary)
    stack = STACK.read_text(encoding="utf-8")
    synced = sync_stack(
        stack, {"uv.lock": uv_locked(), "package-lock.json": npm_locked()}
    )
    if synced != stack:
        write(STACK, synced)
    text = summary.markdown()
    if args.summary:
        write(args.summary, text)
    print(text, file=sys.stderr)
    print(f"changed={'true' if summary.moved else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
