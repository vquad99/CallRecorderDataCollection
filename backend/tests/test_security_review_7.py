"""The small fixes from the security audit of 2026-12-08 (D-193), one test (or a few) per item.

Requirements: SEC-004, SEC-013, SEC-014, SEC-015, OPS-006

Nobody set to receive the platform's own alert emails, the first Super Admin's password missing
from what the logs hide, the two containers that face the internet (web and Caddy) holding powers
they never use, deploy/aws/.env readable by others, and the frontend's dependency scan failing on
high-risk findings only. The audit's larger fixes are tested beside their areas:
test_aws_copy_database.py, test_aws_rds_tls.py (also D-193), test_aws_redis.py (D-192) and
test_caddy_front.py (D-191).
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.core.logging import JsonFormatter
from app.modules.operations.service import find_problems
from tests.conftest import build_settings
from tests.test_aws_deploy_waits_for_ci import BASH

ROOT = Path(__file__).resolve().parents[2]
AWS = ROOT / "deploy" / "aws"
FINE = {"storage": "ok", "redis": "ok"}


def test_production_without_anyone_to_email_says_so(db: Any) -> None:
    """ALERT_EMAIL stays optional, so the site starts without it; the self-check now reports it
    on the status page instead of finding problems nobody hears about."""

    def codes(**update: Any) -> set[str]:
        settings = build_settings().model_copy(update=update)
        return {p.code for p in find_problems(db, settings, FINE)}

    assert "ALERT_EMAIL_UNSET" in codes(app_env="production", alert_email=None)
    assert "ALERT_EMAIL_UNSET" in codes(app_env="production", alert_email="  ")
    assert "ALERT_EMAIL_UNSET" not in codes(app_env="production", alert_email="ops@example.org")
    assert "ALERT_EMAIL_UNSET" not in codes(app_env="test", alert_email=None)


def test_the_first_admin_password_is_hidden_in_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    """`app.cli create-admin` reads ADMIN_PASSWORD from the environment, not as a setting; where
    it stays set (Render), a log line holding it printed it."""
    password = "first-admin-Passw0rd-123"
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    hidden = build_settings().secret_values()
    assert password in hidden
    record = logging.LogRecord("t", logging.ERROR, __file__, 1, f"login as {password}", None, None)
    line = json.loads(JsonFormatter(secrets=hidden).format(record))
    assert password not in json.dumps(line)
    monkeypatch.delenv("ADMIN_PASSWORD")
    assert password not in build_settings().secret_values()


def test_web_and_caddy_hold_only_the_powers_they_use() -> None:
    services = yaml.safe_load((AWS / "docker-compose.yml").read_text())["services"]
    web, caddy = services["web"], services["caddy"]
    for service in (web, caddy):
        assert service["cap_drop"] == ["ALL"]
        assert service["security_opt"] == ["no-new-privileges:true"]
    # nginx runs as the nginx user from the start (D-202): no powers at all.
    assert "cap_add" not in web
    dockerfile = (AWS.parent.parent / "frontend" / "Dockerfile").read_text().splitlines()
    users = [line.split()[1] for line in dockerfile if line.startswith("USER ")]
    assert users[-1:] == ["nginx"], "the web image's last USER is nginx, not root"
    # Caddy: ports 80 and 443, and reading certs/, which the ccp user owns.
    assert set(caddy["cap_add"]) == {"NET_BIND_SERVICE", "DAC_READ_SEARCH"}
    assert caddy["read_only"] is True
    assert caddy["tmpfs"] == ["/tmp"]  # noqa: S108 (a path inside the container)
    writable = {v.split(":")[1] for v in caddy["volumes"] if not v.endswith(":ro")}
    assert writable == {"/data", "/config"}, "certificates and Caddy's own state only"


def _env_private(env: Path) -> str:
    """Runs deploy.sh's own env_private() on `env` and returns what it said."""
    assert BASH is not None
    deploy = (AWS / "deploy.sh").read_text().replace("\r\n", "\n")
    function = re.search(r"^env_private\(\) \{\n.*?^\}\n", deploy, re.S | re.M)
    assert function is not None
    script = (
        f'AWS_DIR="{env.parent.as_posix()}"\nsay() {{ echo "deploy: $*"; }}\n'
        + function.group(0)
        + "env_private\n"
    )
    done = subprocess.run(  # noqa: S603 (a function of the repository's own script, on a temp file)
        [BASH, "-c", script], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@pytest.mark.skipif(
    BASH is None or os.name == "nt", reason="file modes: Linux (CI), not Windows' file system"
)
def test_a_deploy_makes_the_settings_file_private(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("DB_HOST=db.invalid\n")
    env.chmod(0o644)
    assert "it is mode 600 now" in _env_private(env)
    assert env.stat().st_mode & 0o777 == 0o600
    assert _env_private(env) == "", "already private: nothing to say"


def test_every_deploy_checks_the_settings_file() -> None:
    deploy = (AWS / "deploy.sh").read_text()
    checks = deploy[deploy.index("checks() {") :]
    assert checks.index("env_private\n") < checks.index("\n}")


def test_the_frontend_scan_fails_on_moderate_findings_too() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "npm audit --audit-level=moderate" in ci
    assert "--audit-level=high" not in ci
