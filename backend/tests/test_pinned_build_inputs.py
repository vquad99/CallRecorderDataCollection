"""What the builds and the server set-up download is pinned to exact bytes (D-194; security audit
2026-12-08, L9).

Before: GitHub Actions by moving tags (v7), container images by tag (a tag can be pushed again),
uv installed from PyPI by version only, the CloudWatch agent as "latest" without a check, and
every CI checkout keeping GitHub's token in .git/config for later steps. Now: actions by commit,
images by digest, uv by PyPI's hashes, the agent by version, hash and AWS's signature, and no
token left behind. The commits and digests are moved by hand (D-203; Dependabot opens no pull
requests).

Requirements: SEC-004, SEC-015
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.test_aws_deploy_waits_for_ci import BASH

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / ".github" / "workflows" / "ci.yml"
# Every workflow, the weekly security scans included (D-202).
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
BOOTSTRAP = ROOT / "deploy" / "aws" / "bootstrap.sh"
# Every file that names an outside image.
IMAGE_FILES = [
    ".github/workflows/ci.yml",
    ".github/workflows/security-scan.yml",
    "backend/Dockerfile",
    "frontend/Dockerfile",
    "deploy/aws/docker-compose.yml",
    "deploy/aws/docker-compose.localdb.yml",
    "infra/docker-compose.yml",
]
# name:tag with a version-like tag, then the digest if there is one.
IMAGE = re.compile(
    r"(?<![\w/.:-])((?:[a-z0-9-]+/)?[a-z0-9-]+):(\d+(?:\.\d+)+[\w.-]*)(@sha256:[0-9a-f]{64})?"
)
# The fingerprint AWS's page prints for its CloudWatch agent key ("Verifying the signature of the
# CloudWatch agent package"), without spaces.
AWS_AGENT_SIGNER = "937616F3450B7D806CBD9725D58167303B789C72"


def _ci() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(CI.read_text())
    return loaded


def _steps() -> list[dict[str, Any]]:
    return [step for job in _ci()["jobs"].values() for step in job["steps"]]


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_commit(workflow: Path) -> None:
    text = workflow.read_text()
    used = re.findall(r"uses:\s*(\S+)(.*)", text)
    assert len(used) == text.count("uses:")  # the pattern sees every one (uptime.yml has none)
    for action, comment in used:
        if action.startswith("./.github/workflows/"):  # this repository's own, at the same commit
            continue
        # owner/repo, or owner/repo/path for an action inside a repository (upload-sarif).
        assert re.fullmatch(r"[\w.-]+/[\w.-]+(/[\w.-]+)*@[0-9a-f]{40}", action), action
        # The release it is, for people and for Dependabot.
        assert re.fullmatch(r"\s*# v\d+\.\d+\.\d+", comment), (action, comment)


def test_the_weekly_scans_never_run_on_a_push() -> None:
    """D-202: report only, and never one of the runs a deploy waits for (D-188)."""
    scans = yaml.safe_load((ROOT / ".github" / "workflows" / "security-scan.yml").read_text())
    triggers = scans[True]  # YAML reads the key `on` as True
    assert set(triggers) == {"schedule", "workflow_dispatch"}
    assert scans["permissions"] == {"contents": "read"}
    steps = scans["jobs"]["scan"]["steps"]
    assert all(step.get("with", {}).get("persist-credentials", False) is False for step in steps)
    assert len(re.findall(r"sha256sum -c|@sha256:[0-9a-f]{64}", yaml.safe_dump(steps))) >= 2


def test_the_uptime_check_asks_only_for_health_and_never_runs_on_a_push() -> None:
    """D-204: GitHub asks dubdesk.live's /health/live once an hour and emails the owner when a
    run fails. Not on a push (never one of the runs a deploy waits for, D-188), no token, and that
    one request is all it sends (CLAUDE.md rule 10: no scans of the live site)."""
    uptime = yaml.safe_load((ROOT / ".github" / "workflows" / "uptime.yml").read_text())
    assert set(uptime[True]) == {"schedule", "workflow_dispatch"}  # YAML reads `on` as True
    [cron] = [entry["cron"] for entry in uptime[True]["schedule"]]
    assert re.fullmatch(r"\d{1,2} \* \* \* \*", cron)  # once an hour, no more (D-218)
    assert uptime["permissions"] == {}
    [job] = uptime["jobs"].values()
    assert all("uses" not in step for step in job["steps"])
    script = "\n".join(step.get("run", "") for step in job["steps"])
    assert set(re.findall(r"https?://[\w./-]+", script)) == {"https://dubdesk.live/health/live"}


def test_the_weekly_updates_push_only_what_passed_every_check() -> None:
    """D-205: weekly updates on main without a branch. The deploy key that can push to main is only
    in the last job, which runs no package's code and pushes the very commit every CI job passed on;
    the job that runs npm and uv holds no secret."""
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / "updates.yml").read_text())
    assert set(flow[True]) == {"schedule", "workflow_dispatch"}  # never a push: no deploy waits
    assert flow["permissions"] == {}
    jobs = flow["jobs"]
    assert set(jobs) == {"prepare", "checks", "push"}

    prepare = yaml.safe_dump(jobs["prepare"])
    assert jobs["prepare"]["permissions"] == {"contents": "read"}
    assert "secrets." not in prepare
    assert "weekly_updates.py --days 7" in prepare
    assert "--check-sources" in prepare

    assert jobs["checks"]["uses"] == "./.github/workflows/ci.yml"
    assert jobs["checks"]["needs"] == "prepare"
    assert jobs["checks"]["with"] == {"patch": "weekly-updates"}

    push = jobs["push"]
    assert push["needs"] == ["prepare", "checks"]
    assert push["environment"] == "weekly-updates"
    assert push["permissions"] == {"contents": "read"}
    steps = yaml.safe_dump(push["steps"])
    assert push["steps"][0]["with"]["ref"] == "${{ needs.prepare.outputs.base }}"
    for tool in ("npm ", "npx ", "uv ", "pip ", "make "):
        assert tool not in steps, tool  # no package's code next to the key
    assert "--check-sources" in steps
    assert "StrictHostKeyChecking=yes" in steps
    assert "AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl" in steps
    others = yaml.safe_dump({k: v for k, v in jobs.items() if k != "push"})
    assert "WEEKLY_UPDATES_KEY" in steps
    assert "WEEKLY_UPDATES_KEY" not in others


def test_the_weekly_push_applies_only_the_patch_prepare_made() -> None:
    """D-207: package code runs in `checks` and could replace the run's artifact. The push job
    applies the patch only if its fingerprint is the one `prepare` gave as a job output (which no
    later job can change), refuses any other changed, new or ignored file, and runs Python with
    -I, so no file next to the tool can stand in for a module."""
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / "updates.yml").read_text())
    prepare, push = flow["jobs"]["prepare"], flow["jobs"]["push"]
    assert prepare["outputs"]["digest"] == "${{ steps.patch.outputs.digest }}"
    [patch] = [s for s in prepare["steps"] if s.get("id") == "patch"]
    assert "sha256sum updates.patch summary.txt" in patch["run"]
    [apply] = [s for s in push["steps"] if "git apply" in s.get("run", "")]
    assert apply["env"] == {"DIGEST": "${{ needs.prepare.outputs.digest }}"}
    script = apply["run"]
    assert script.index('[ "$got" != "$DIGEST" ]') < script.index("git apply")
    assert "git status --porcelain --untracked-files=all --ignored" in script
    runs = "\n".join(
        s.get("run", "") for job in flow["jobs"].values() for s in job.get("steps", [])
    )
    assert re.findall(r"\bpython3? (?!-I )\S+", runs) == []
    assert runs.count("python3 -I tools/weekly_updates.py") == 3


def test_ci_runs_every_job_on_the_weekly_updates_when_called() -> None:
    """D-205: ci.yml called with `patch` applies it right after each checkout, in all six jobs."""
    ci = _ci()
    on: Any = ci[True]  # type: ignore[index]  # YAML reads `on` as True
    assert on["workflow_call"]["inputs"]["patch"]["default"] == ""
    for name, job in ci["jobs"].items():
        steps = job["steps"]
        names = [step.get("name", step.get("uses", "")) for step in steps]
        assert names[1:3] == ["The weekly updates under test (D-205)", "Apply them"], name
        assert all(step["if"] == "${{ inputs.patch }}" for step in steps[1:3]), name
    scan = next(s for s in _steps() if s.get("name") == "Secret scan (TA-SEC-02)")
    assert scan["if"] == "${{ !cancelled() && !inputs.patch }}"


def test_dependabot_opens_no_pull_requests() -> None:
    """D-203: one branch, main; versions move by hand. A new ecosystem must say 0 too."""
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())
    updates = config["updates"]
    assert len(updates) >= 6
    for update in updates:
        assert update.get("open-pull-requests-limit") == 0, update["package-ecosystem"]
        assert update["cooldown"] == {"default-days": 7}, update["package-ecosystem"]


def test_no_checkout_leaves_github_s_token_behind() -> None:
    checkouts = [s for s in _steps() if s.get("uses", "").startswith("actions/checkout@")]
    assert len(checkouts) == 6
    for step in checkouts:
        assert step["with"]["persist-credentials"] is False


@pytest.mark.parametrize("name", IMAGE_FILES)
def test_every_outside_image_is_pinned_to_a_digest(name: str) -> None:
    found = IMAGE.findall((ROOT / name).read_text())
    assert found, f"no image found in {name}: the pattern is out of date"
    unpinned = [f"{image}:{tag}" for image, tag, digest in found if not digest]
    assert unpinned == []


def test_the_pattern_sees_every_image_the_compose_files_name() -> None:
    """The pattern above must not miss an image (the app's own two are built here)."""
    for name in IMAGE_FILES:
        if not name.endswith(".yml") or name.startswith(".github"):
            continue
        services = yaml.safe_load((ROOT / name).read_text()).get("services", {})
        named = {s["image"] for s in services.values() if "image" in s}
        outside = {i for i in named if not i.startswith(("ccp-backend:", "ccp-web:"))}
        seen = {f"{i}:{t}{d}" for i, t, d in IMAGE.findall((ROOT / name).read_text())}
        assert outside <= seen, name


def test_uv_is_installed_only_as_the_files_pypi_lists() -> None:
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text()
    assert "--require-hashes" in dockerfile
    assert "--only-binary=:all:" in dockerfile
    assert "-r /tmp/uv-requirements.txt" in dockerfile
    pins = (ROOT / "backend" / "uv-requirements.txt").read_text()
    version = re.search(r"^uv==(\S+) \\$", pins, re.M)
    assert version is not None
    assert len(re.findall(r"--hash=sha256:[0-9a-f]{64}", pins)) == 3, "x86-64, two ARM wheels"
    # The same uv everywhere: the image, CI and the tech stack.
    assert f'version: "{version.group(1)}"' in CI.read_text()
    assert f"uv {version.group(1)}" in (ROOT / "docs" / "TECH_STACK.md").read_text()


def test_the_cloudwatch_agent_is_one_version_checked_three_ways() -> None:
    script = BOOTSTRAP.read_text()
    assert "/latest/" not in script
    assert re.search(r"^CWAGENT_VERSION=\d+\.\d+\.\w+$", script, re.M)
    assert re.search(r"^CWAGENT_SHA256=[0-9a-f]{64}$", script, re.M)
    assert re.search(rf"^CWAGENT_SIGNER={AWS_AGENT_SIGNER}$", script, re.M)
    function = _install_function()
    # The file's hash, then the key's fingerprint, then the signature, and only then dpkg.
    order = ["sha256sum -c", "--fingerprint", "--verify", "dpkg -i"]
    assert [function.index(step) for step in order] == sorted(function.index(s) for s in order)


def _install_function() -> str:
    script = BOOTSTRAP.read_text().replace("\r\n", "\n")
    found = re.search(r"^install_cloudwatch_agent\(\) \{\n.*?^\}\n", script, re.S | re.M)
    assert found is not None
    return found.group(0)


@pytest.mark.skipif(BASH is None, reason="needs bash (Git for Windows' bash on Windows)")
def test_a_file_that_is_not_the_one_checked_is_never_installed(tmp_path: Path) -> None:
    assert BASH is not None
    log, downloads = tmp_path / "seen.log", tmp_path / "curl.log"
    # Stand-ins, as shell functions (they come before any program on PATH, Git for Windows'
    # own curl and gpg included): curl writes a file that is not AWS's; gpg and dpkg only note
    # that they ran.
    stand_ins = (
        'curl() { echo curl >> "$CURL_LOG"\n'
        '  while [ $# -gt 0 ]; do [ "$1" = -o ] && { echo tampered > "$2"; shift; }; shift; done; }\n'
        'gpg() { echo gpg >> "$LOG"; }\ndpkg() { echo dpkg >> "$LOG"; }\n'
    )
    script = BOOTSTRAP.read_text().replace("\r\n", "\n")
    settings = "\n".join(re.findall(r"^CWAGENT_\w+=.*$", script, re.M))
    program = (
        'say() { echo "bootstrap: $*"; }\nfail() { say "FAILED: $*"; exit 1; }\n'
        f"{stand_ins}{settings}\n{_install_function()}install_cloudwatch_agent\n"
    )
    environ = {**os.environ, "LOG": log.as_posix(), "CURL_LOG": downloads.as_posix()}
    done = subprocess.run(  # noqa: S603 (a function of the repository's own script, stand-ins)
        [BASH, "-c", program], env=environ, capture_output=True, text=True, check=False
    )
    assert done.returncode == 1, done.stdout + done.stderr
    assert "is not the one expected" in done.stdout
    assert downloads.read_text().count("curl") == 3, "the stand-in downloaded"
    assert not log.exists(), "neither gpg nor dpkg ran"
