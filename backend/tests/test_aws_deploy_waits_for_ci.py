"""The AWS server deploys a push only after GitHub's CI passed on it (D-188).

deploy/aws/ci_result.py reads the commit's workflow runs from GitHub; deploy/aws/deploy.sh
--if-changed (the timer, every minute) deploys only when that says `passed`, and then exactly
that commit. Before, a push was live within a minute whatever CI said (security audit
2026-12-08, M1).

The timer tests run the real deploy.sh in bash against a throwaway git origin and a stand-in
GitHub; `docker` is a stand-in that fails, so a deploy stops at its first build and nothing runs.
They need bash and git (Git for Windows' bash on Windows) and are skipped without them.

Requirements: OPS-002, OPS-007
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
AWS = ROOT / "deploy" / "aws"
_spec = importlib.util.spec_from_file_location("ci_result", AWS / "ci_result.py")
assert _spec is not None
assert _spec.loader is not None
ci_result: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_result)

SHA = "a" * 40


def _run(
    sha: str = SHA,
    *,
    status: str = "completed",
    conclusion: str | None = "success",
    name: str = "CI",
    workflow_id: int = 1,
    run_number: int = 1,
    event: str = "push",
) -> dict[str, Any]:
    return {
        "head_sha": sha,
        "status": status,
        "conclusion": conclusion,
        "name": name,
        "workflow_id": workflow_id,
        "run_number": run_number,
        "event": event,
    }


def _verdict(*runs: dict[str, Any]) -> str:
    return str(ci_result.verdict({"total_count": len(runs), "workflow_runs": list(runs)}, SHA))


def test_a_commit_passes_only_when_every_workflow_run_of_its_push_passed() -> None:
    assert _verdict() == "waiting (no CI run yet)"
    assert _verdict(_run(status="in_progress", conclusion=None)) == "waiting (CI running)"
    assert _verdict(_run()) == "passed"
    # One workflow done, another still queued: not yet.
    queued = _run(workflow_id=2, name="Scan", status="queued", conclusion=None)
    assert _verdict(_run(), queued) == "waiting (CI running)"
    assert _verdict(_run(conclusion="failure")) == "failed (CI: failure)"
    assert _verdict(_run(conclusion="cancelled")) == "failed (CI: cancelled)"
    assert _verdict(_run(conclusion="timed_out")) == "failed (CI: timed_out)"
    # The conclusions Render's "After CI checks pass" accepts, with at least one success.
    assert _verdict(_run(), _run(workflow_id=2, name="Scan", conclusion="neutral")) == "passed"
    assert _verdict(_run(conclusion="skipped")) == "failed (no run succeeded)"


def test_other_commits_pull_requests_and_older_runs_do_not_decide() -> None:
    assert _verdict(_run(sha="b" * 40)) == "waiting (no CI run yet)"
    assert _verdict(_run(event="pull_request")) == "waiting (no CI run yet)"
    # The same commit pushed twice: the newest run of the workflow decides.
    assert _verdict(_run(run_number=7, conclusion="failure"), _run(run_number=8)) == "passed"
    assert _verdict(_run(run_number=8, conclusion="failure"), _run(run_number=7)) == (
        "failed (CI: failure)"
    )


class FakeGitHub:
    """GitHub's `GET /repos/{repo}/actions/runs`, answering per commit."""

    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, object]] = {}
        self.asked: list[tuple[str, dict[str, list[str]], str]] = []
        self.before_answer: Callable[[str], None] | None = None
        self.authorization: list[str | None] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                parts = urlsplit(self.path)
                query = parse_qs(parts.query)
                sha = query.get("head_sha", [""])[0]
                fake.authorization.append(self.headers.get("Authorization"))
                fake.asked.append((parts.path, query, self.headers.get("User-Agent", "")))
                if fake.before_answer is not None:
                    fake.before_answer(sha)
                status, body = fake.answers.get(sha, (200, {"total_count": 0, "workflow_runs": []}))
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: Any) -> None:
                return None

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def runs(self, sha: str, *runs: dict[str, Any]) -> None:
        self.answers[sha] = (200, {"total_count": len(runs), "workflow_runs": list(runs)})

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    monkeypatch.setenv("GITHUB_API", fake.url)
    yield fake
    fake.close()


def test_the_script_asks_github_for_the_push_and_says_why_when_it_cannot_tell(
    github: FakeGitHub, capsys: pytest.CaptureFixture[str]
) -> None:
    github.runs(SHA, _run())
    assert ci_result.main(["ci_result.py", "owner/repo", SHA]) == 0
    assert capsys.readouterr().out == "passed\n"
    path, query, agent = github.asked[-1]
    assert path == "/repos/owner/repo/actions/runs"
    assert (query["head_sha"], query["event"]) == ([SHA], ["push"])
    assert agent == "ccp-deploy"

    github.answers[SHA] = (403, {"message": "API rate limit exceeded"})
    ci_result.main(["ci_result.py", "owner/repo", SHA])
    assert capsys.readouterr().out == "unknown (GitHub answered HTTP 403)\n"
    github.answers[SHA] = (200, b"<html>not json</html>")
    ci_result.main(["ci_result.py", "owner/repo", SHA])
    assert capsys.readouterr().out == "unknown (GitHub not read: JSONDecodeError)\n"
    # Only an owner/name and a full commit id reach the address.
    for args in (["owner/repo/../x", SHA], ["owner/repo", "HEAD"], ["owner/repo"]):
        assert ci_result.main(["ci_result.py", *args]) == 2
        assert capsys.readouterr().out.startswith("unknown (usage")
    assert len(github.asked) == 3


def test_a_private_repository_is_read_with_the_servers_token_which_is_never_printed(
    github: FakeGitHub,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """D-218: the token comes from a file on the server; a refusal says which file to check."""
    file = tmp_path / "github-token"
    monkeypatch.setenv("GITHUB_TOKEN_FILE", str(file))
    github.answers[SHA] = (404, {"message": "Not Found"})
    ci_result.main(["ci_result.py", "owner/repo", SHA])
    said = capsys.readouterr().out
    assert said == ("unknown (GitHub answered HTTP 404; check deploy/aws/.state/github-token)\n")
    secret = os.urandom(12).hex()
    file.write_text(secret + "\n", encoding="ascii")
    ci_result.main(["ci_result.py", "owner/repo", SHA])
    assert secret not in capsys.readouterr().out
    github.runs(SHA, _run())
    ci_result.main(["ci_result.py", "owner/repo", SHA])
    assert capsys.readouterr().out == "passed\n"
    assert github.authorization == [None, f"Bearer {secret}", f"Bearer {secret}"]


# --- The timer, in bash ---------------------------------------------------------------------


def _bash() -> str | None:
    if sys.platform == "win32":  # `bash` on the PATH may be WSL's; Git for Windows' bash is used
        found = (
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
        )
        return str(found) if found.exists() else None
    return shutil.which("bash")


GIT = shutil.which("git")
BASH = _bash() if GIT else None
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash and git")


def _git(cwd: Path, *args: str) -> str:
    assert GIT is not None
    done = subprocess.run(  # noqa: S603 (fixed git commands on a throwaway repository)
        [
            GIT,
            "-c",
            "core.autocrlf=false",
            "-c",
            "user.name=ci",
            "-c",
            "user.email=ci@example.org",
            *args,
        ],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _script(path: Path, body: str) -> None:
    path.write_text("#!/bin/sh\n" + body + "\n", newline="\n")
    path.chmod(0o755)


class Server:
    """A checkout like /opt/ccp on the server, its origin, and the timer's state."""

    def __init__(self, tmp: Path, github: FakeGitHub) -> None:
        self.tmp, self.github = tmp, github
        self.origin, self.seed, self.repo = tmp / "origin.git", tmp / "seed", tmp / "server"
        _git(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        _git(tmp, "init", "-q", "-b", "main", str(self.seed))
        (self.seed / "deploy" / "aws").mkdir(parents=True)
        for name in ("deploy.sh", "ci_result.py", ".gitignore"):
            data = (AWS / name).read_bytes().replace(b"\r\n", b"\n")
            (self.seed / "deploy" / "aws" / name).write_bytes(data)
        self.first = self.push("first")
        _git(tmp, "clone", "-q", str(self.origin), str(self.repo))
        _git(self.repo, "config", "core.autocrlf", "false")  # the script's own merges, as on Linux
        aws = self.repo / "deploy" / "aws"
        (aws / ".env").write_text("DB_HOST=db.invalid\n", newline="\n")
        (aws / ".state").mkdir()
        (aws / ".state" / "live").write_text(self.first[:12] + "\n", newline="\n")
        (aws / ".state" / "attempted").write_text(self.first + "\n", newline="\n")
        self.ops_log = tmp / "operations.log"
        self.bin = tmp / "bin"
        self.bin.mkdir()
        _script(self.bin / "docker", "exit 1")  # nothing is built or started
        _script(self.bin / "python3", f'exec "{Path(sys.executable).as_posix()}" "$@"')
        if shutil.which("flock") is None:  # Git for Windows has none; locking is not tested here
            _script(self.bin / "flock", "exit 0")

    def push(self, message: str) -> str:
        (self.seed / "change.txt").write_text(message + "\n", newline="\n")
        _git(self.seed, "add", "-A")
        _git(self.seed, "commit", "-q", "-m", message)
        _git(self.seed, "push", "-q", str(self.origin), "main")
        return _git(self.seed, "rev-parse", "HEAD")

    def timer(self, poll_seconds: int = 0, **env: str) -> int:
        """One run of `deploy.sh --if-changed`, as ccp-deploy.timer starts it."""
        assert BASH is not None
        environ = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            "CI_REPO": "owner/repo",
            "GITHUB_API": self.github.url,
            "CI_POLL_SECONDS": str(poll_seconds),
            "OPS_LOG": self.ops_log.as_posix(),
            **env,
        }
        environ.pop("CCP_DEPLOY_LOCKED", None)
        script = (self.repo / "deploy" / "aws" / "deploy.sh").as_posix()
        done = subprocess.run(  # noqa: S603 (the repository's own script on a throwaway copy)
            [BASH, script, "--if-changed"],
            cwd=self.repo,
            env=environ,
            capture_output=True,
            text=True,
            timeout=120,
        )
        return done.returncode

    @property
    def head(self) -> str:
        return _git(self.repo, "rev-parse", "HEAD")

    @property
    def attempted(self) -> str:
        return (self.repo / "deploy" / "aws" / ".state" / "attempted").read_text().strip()

    def said(self, text: str) -> int:
        """How many log lines contain `text`."""
        lines = self.ops_log.read_text().splitlines() if self.ops_log.exists() else []
        return sum(text in line for line in lines)


@pytest.fixture
def server(tmp_path: Path, github: FakeGitHub) -> Server:
    return Server(tmp_path, github)


@needs_bash
def test_the_timer_deploys_a_push_only_once_ci_passed_on_it(server: Server) -> None:
    pushed = server.push("a change")
    short = pushed[:12]

    server.github.runs(pushed, _run(pushed, status="in_progress", conclusion=None))
    for _ in range(2):
        assert server.timer() == 0
    assert (server.head, server.attempted) == (server.first, server.first), "nothing deployed"
    assert server.said(f"{short} not deployed: CI waiting (CI running)") == 1, "said once"

    server.github.runs(pushed, _run(pushed, conclusion="failure"))
    assert server.timer() == 0
    assert server.head == server.first
    assert server.said(f"{short} not deployed: CI failed (CI: failure)") == 1

    # CI re-run and passed: deployed, and only now. The stand-in docker stops it at the build.
    server.github.runs(pushed, _run(pushed))
    assert server.timer() == 1
    assert (server.head, server.attempted) == (pushed, pushed)
    assert server.said(f"origin/main is now {short}; CI passed on it") == 1
    assert server.said(f"FAILED: build of {short}") == 1
    # Tried once per push: the next minute does not ask GitHub or build again.
    asked = len(server.github.asked)
    assert server.timer() == 0
    assert len(server.github.asked) == asked


@needs_bash
def test_the_timer_deploys_the_commit_ci_passed_on_not_a_newer_one(server: Server) -> None:
    passed = server.push("checked")
    newer: list[str] = []

    def push_meanwhile(sha: str) -> None:
        if sha == passed and not newer:
            newer.append(server.push("pushed while the timer was asking"))

    server.github.before_answer = push_meanwhile
    server.github.runs(passed, _run(passed))
    assert server.timer() == 1  # the stand-in docker stops the build
    assert newer, "a newer commit reached origin before the fetch"
    assert (server.head, server.attempted) == (passed, passed)

    # The newer one waits for its own CI.
    server.github.before_answer = None
    server.github.runs(newer[0], _run(newer[0], status="queued", conclusion=None))
    assert server.timer() == 0
    assert server.head == passed
    assert server.said(f"{newer[0][:12]} not deployed: CI waiting (CI running)") == 1


@needs_bash
def test_the_timer_asks_github_at_most_every_poll_interval_and_waits_when_unsure(
    server: Server,
) -> None:
    pushed = server.push("a change")
    server.github.answers[pushed] = (403, {"message": "API rate limit exceeded"})
    assert server.timer(poll_seconds=3600) == 0
    assert server.timer(poll_seconds=3600) == 0
    assert len(server.github.asked) == 1, "the second minute does not ask again"
    assert server.said(f"{pushed[:12]} not deployed: CI unknown (GitHub answered HTTP 403)") == 1
    assert server.head == server.first

    # An origin that is not on GitHub, and no CI_REPO: never deployed blind.
    assert server.timer(CI_REPO="") == 0
    assert server.said("not deployed: CI unknown (origin is not a GitHub address") == 1
    assert server.head == server.first
