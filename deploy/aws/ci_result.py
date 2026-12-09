#!/usr/bin/env python3
"""Whether GitHub's CI passed on a commit, for the deploy timer (deploy.sh --if-changed, D-188).

    python3 deploy/aws/ci_result.py OWNER/REPO SHA

Prints one line: `passed`, `waiting (...)`, `failed (...)` or `unknown (...)`. Passed: the newest
run of every workflow the push of this commit started has completed as success, neutral or
skipped, and at least one succeeded (the conclusions Render's "After CI checks pass" accepts).
A failed run is looked at again on the next try, so a re-run that passes is deployed.

Reads GitHub's public API without a token (the repository is public; GitHub allows 60 requests an
hour from one address, and the timer asks at most every CI_POLL_SECONDS). GITHUB_API changes the
address (tests). Standard library only: the server's own python3 runs it.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Any

PASSING = {"success", "neutral", "skipped"}
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_SHA = re.compile(r"[0-9a-f]{40}")


def verdict(answer: dict[str, Any], sha: str) -> str:
    """The CI result for `sha` from GitHub's list of workflow runs."""
    newest: dict[object, dict[str, Any]] = {}
    for run in answer.get("workflow_runs") or []:
        if run.get("head_sha") != sha or run.get("event") != "push":
            continue
        # The same commit pushed twice starts a workflow twice: its newest run decides.
        key = run.get("workflow_id") or run.get("name")
        if key not in newest or (run.get("run_number") or 0) > (newest[key].get("run_number") or 0):
            newest[key] = run
    runs = list(newest.values())
    if not runs:
        return "waiting (no CI run yet)"
    if any(run.get("status") != "completed" for run in runs):
        return "waiting (CI running)"
    bad = sorted(
        f"{run.get('name') or 'CI'}: {run.get('conclusion')}"
        for run in runs
        if run.get("conclusion") not in PASSING
    )
    if bad:
        return f"failed ({', '.join(bad)})"
    if not any(run.get("conclusion") == "success" for run in runs):
        return "failed (no run succeeded)"
    return "passed"


def fetch(repo: str, sha: str) -> dict[str, Any]:
    base = os.environ.get("GITHUB_API", "https://api.github.com").rstrip("/")
    request = urllib.request.Request(
        f"{base}/repos/{repo}/actions/runs?head_sha={sha}&event=push&per_page=100",
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ccp-deploy",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 (https or tests)
        answer = json.load(response)
    if not isinstance(answer, dict):
        raise ValueError("not a JSON object")
    return answer


def main(argv: list[str]) -> int:
    if len(argv) != 3 or not _REPO.fullmatch(argv[1]) or not _SHA.fullmatch(argv[2]):
        print("unknown (usage: ci_result.py OWNER/REPO SHA)")
        return 2
    repo, sha = argv[1], argv[2]
    try:
        answer = fetch(repo, sha)
    except urllib.error.HTTPError as error:
        print(f"unknown (GitHub answered HTTP {error.code})")
        return 0
    except (OSError, ValueError) as error:  # not reached, timed out, or not JSON
        print(f"unknown (GitHub not read: {type(error).__name__})")
        return 0
    print(verdict(answer, sha))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
