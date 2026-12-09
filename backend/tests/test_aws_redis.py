"""Redis on the AWS server: a password, and only the three services that use it can reach it (D-192).

It had no password and sat on the one network shared with web (nginx) and Caddy, the two that face
the internet (security audit 2026-12-08, L7): a flaw in either could have queued jobs for the
workers or read the sign-in counters. CI's aws-stack job checks the running stack the same way.

Requirements: SEC-007, SEC-014
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.test_aws_deploy_waits_for_ci import BASH

ROOT = Path(__file__).resolve().parents[2]
AWS = ROOT / "deploy" / "aws"


def _compose() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((AWS / "docker-compose.yml").read_text())
    return loaded


def _networks(service: dict[str, Any]) -> set[str]:
    listed = service.get("networks", ["default"])
    return set(listed if isinstance(listed, list) else listed.keys())


def test_redis_is_reached_only_by_the_api_and_the_workers() -> None:
    compose = _compose()
    services = compose["services"]
    assert compose["networks"]["queue"]["internal"] is True, "no way out from Redis's network"
    assert _networks(services["redis"]) == {"queue"}
    on_queue = {name for name, service in services.items() if "queue" in _networks(service)}
    assert on_queue == {"redis", "api", "worker", "exports-worker"}
    for facing_the_internet in ("web", "caddy"):
        assert "queue" not in _networks(services[facing_the_internet])
    # api keeps its fixed address (nginx and the metadata guard name it).
    assert services["api"]["networks"]["default"] == {"ipv4_address": "172.30.58.30"}


def test_redis_takes_only_its_password() -> None:
    compose = _compose()
    redis = compose["services"]["redis"]
    command = redis["command"]
    assert command[0] == "redis-server", "the image's entrypoint then runs it as the redis user"
    assert command[command.index("--requirepass") + 1] == "${REDIS_PASSWORD}"
    assert redis["environment"]["REDIS_PASSWORD"].startswith("${REDIS_PASSWORD:?")
    assert "REDISCLI_AUTH" in redis["healthcheck"]["test"][1]
    assert "grep -qx PONG" in redis["healthcheck"]["test"][1]
    url = compose["x-app-env"]["REDIS_URL"]
    assert url.startswith("redis://:${REDIS_PASSWORD:?")
    assert url.endswith("@redis:6379/0")
    assert re.search(r"^REDIS_PASSWORD=$", (AWS / "env.example").read_text(), re.M)


def test_a_deploy_makes_the_password_before_compose_runs() -> None:
    deploy = (AWS / "deploy.sh").read_text()
    body = deploy[deploy.index("deploy_here() {") :]
    assert body.index("redis_password\n") < body.index("compose ")


needs_bash = pytest.mark.skipif(
    BASH is None, reason="needs bash (Git for Windows' bash on Windows)"
)


def _redis_password(env: Path) -> str:
    """Runs deploy.sh's own redis_password() against `env` and returns what it said."""
    assert BASH is not None
    deploy = (AWS / "deploy.sh").read_text().replace("\r\n", "\n")
    function = re.search(r"^redis_password\(\) \{\n.*?^\}\n", deploy, re.S | re.M)
    assert function is not None
    script = (
        f'AWS_DIR="{env.parent.as_posix()}"\n'
        'say() { echo "deploy: $*"; }\n'
        'fail() { say "FAILED: $*"; exit 1; }\n'
        'setting() { sed -n "s/^$1=//p" "$AWS_DIR/.env" 2>/dev/null | tail -n 1; }\n'
        + function.group(0)
        + "redis_password\n"
    )
    done = subprocess.run(  # noqa: S603 (a function of the repository's own script, on a temp file)
        [BASH, "-c", script], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@needs_bash
def test_the_password_is_made_once_and_kept(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("DB_HOST=db.invalid\nREDIS_PASSWORD=\nTLS=internal\n", newline="\n")
    assert "made a password for Redis" in _redis_password(env)
    made = re.findall(r"^REDIS_PASSWORD=(.*)$", env.read_text(), re.M)
    assert len(made) == 1
    assert re.fullmatch(r"[0-9a-f]{64}", made[0])
    assert "TLS=internal" in env.read_text()

    assert _redis_password(env) == "", "an existing password is kept"
    assert re.findall(r"^REDIS_PASSWORD=(.*)$", env.read_text(), re.M) == made


@needs_bash
def test_a_server_set_up_before_the_password_gets_one(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("DB_HOST=db.invalid\n", newline="\n")
    _redis_password(env)
    assert re.fullmatch(r"DB_HOST=db.invalid\nREDIS_PASSWORD=[0-9a-f]{64}\n", env.read_text())
