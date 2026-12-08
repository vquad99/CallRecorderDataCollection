"""The Render Blueprint (render.yaml, D-077 / D-081) keeps the safety properties of the local stack.

One hosted copy, used for testing and for real work, runs with APP_ENV=production (D-081).

It was validated once against Render's published schema (render.com/schema/render.yaml.json,
2026-11-11, 0 errors); these tests pin what matters to this app so a later edit cannot quietly
make the API public, put a secret in the repository, or change the region.

Requirements: OPS-002, OPS-003, SEC-004, ARCH-004
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app import cli
from tests.conftest import TEST_FERNET_KEY, build_settings

ROOT = Path(__file__).resolve().parents[2]
BLUEPRINT = yaml.safe_load((ROOT / "render.yaml").read_text())
SECRETS = {
    # Entered, never generated: a copy that takes over existing data needs the same value, or
    # phone numbers already registered stop being recognised (D-169).
    "SECRET_KEY",
    "DATA_ENCRYPTION_KEY",
    "STORAGE_ACCESS_KEY_ID",
    "STORAGE_SECRET_ACCESS_KEY",
    "ADMIN_PASSWORD",
    "SMTP_HOST",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
}


def _service(name: str) -> dict[str, Any]:
    return next(s for s in BLUEPRINT["services"] if s["name"] == name)


def _env(service: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {e["key"]: e for e in service["envVars"]}


def test_only_the_web_server_is_public_and_the_database_is_private() -> None:
    assert _service("ccp-web")["type"] == "web"
    assert _service("ccp-api")["type"] == "pserv", "the API is reachable only privately"
    assert BLUEPRINT["databases"][0]["ipAllowList"] == [], "database: private network only"
    regions = {s["region"] for s in BLUEPRINT["services"]} | {
        d["region"] for d in BLUEPRINT["databases"]
    }
    assert regions == {"singapore"}, "same region as the Wasabi bucket"


def test_no_secret_is_written_in_the_repository() -> None:
    env = _env(_service("ccp-api"))
    for key in SECRETS:
        assert env[key] == {"key": key, "sync": False}, f"{key} must be entered in Render"
    assert not any(e.get("generateValue") for e in env.values()), "nothing is made by Render"
    assert env["DATABASE_URL"]["fromDatabase"]["property"] == "connectionString"
    assert env["APP_ENV"]["value"] == "production"
    assert env["ALLOW_DEMO_SEED"]["value"] == "false", "no demo accounts"
    assert "DEMO_PASSWORD" not in env


def test_the_web_server_reaches_the_api_on_the_port_it_listens_on() -> None:
    web, api = _env(_service("ccp-web")), _env(_service("ccp-api"))
    listen = re.search(r"listen (\d+);", (ROOT / "frontend" / "nginx.conf").read_text())
    assert listen is not None
    assert web["PORT"]["value"] == listen.group(1)
    assert web["BACKEND_HOSTPORT"]["fromService"] == {
        "type": "pserv",
        "name": "ccp-api",
        "property": "hostport",
    }
    assert "${PORT:-8000}" in (ROOT / "backend" / "Dockerfile").read_text()
    assert web["REAL_IP_HEADER"]["value"] == "CF-Connecting-IP"
    assert web["REAL_IP_FROM"]["value"] == "0.0.0.0/0"
    assert api["PORT"]["value"] == "10000"


def test_each_deploy_migrates_and_bootstraps_before_going_live() -> None:
    # A single command with no quotes or shell operators: Render ran a quoted sh -c as one word.
    assert _service("ccp-api")["preDeployCommand"] == "python -m app.cli prepare-deploy"


def test_a_push_goes_live_only_after_every_ci_check_passes() -> None:
    # D-187: a commit whose CI failed had still deployed (trigger "commit").
    for service in BLUEPRINT["services"]:
        if "autoDeployTrigger" in service or service["type"] in {"web", "pserv", "worker"}:
            assert service["autoDeployTrigger"] == "checksPass", service["name"]


def test_a_database_password_with_encoded_characters_still_migrates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Found while rehearsing the move to another account (D-169): "%40" in the address stopped
    the migrate step with "invalid interpolation syntax" before it reached the database."""
    from alembic import command

    seen: list[str | None] = []
    monkeypatch.setattr(
        command, "upgrade", lambda config, _: seen.append(config.get_main_option("sqlalchemy.url"))
    )
    url = "postgresql+psycopg://ccp:p%40ss%2Fw%3Ard%251@db.example.org:5432/ccp"
    cli.migrate(build_settings(database_url=url))
    assert seen == [url], "the address reaches the migrations as it was entered"


@pytest.mark.db
def test_the_deploy_step_skips_demo_accounts_unless_switched_on(
    migrated_db: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = build_settings(app_env="staging", database_url=migrated_db)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.delenv("ALLOW_DEMO_SEED", raising=False)
    assert cli.main(["seed-dev", "--if-allowed"]) == 0
    assert "skipped" in capsys.readouterr().out
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    assert cli.main(["create-admin"]) == 0
    assert "nothing to do" in capsys.readouterr().out


@pytest.mark.db
def test_the_deploy_step_migrates_creates_the_admin_once_and_skips_demo_data(
    migrated_db: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = build_settings(app_env="staging", database_url=migrated_db)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setenv("ADMIN_EMAIL", "owner@example.org")
    monkeypatch.setenv("ADMIN_PASSWORD", "a-strong-admin-password")
    monkeypatch.delenv("ALLOW_DEMO_SEED", raising=False)
    assert cli.main(["prepare-deploy"]) == 0
    out = capsys.readouterr().out
    assert "database migrated" in out
    assert "owner@example.org created" in out
    assert "demo account" not in out
    assert cli.main(["prepare-deploy"]) == 0, "a second deploy changes nothing"
    assert "owner@example.org exists" in capsys.readouterr().out
    # D-088: once the owner renames that account, a deploy must not bring the old address back
    # as a second Super Admin with the stored password.
    from sqlalchemy import create_engine, text

    engine = create_engine(migrated_db)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET email = 'renamed@example.org' WHERE email = :e"),
            {"e": "owner@example.org"},
        )
    assert cli.main(["prepare-deploy"]) == 0
    assert "skipped (a Super Admin already exists)" in capsys.readouterr().out
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM users")).scalar() == 1
    engine.dispose()


# ---------------------------------------------------- production rules (the one hosted copy, D-081)


def _filled(service: dict[str, Any], entered: dict[str, str]) -> dict[str, str]:
    """The environment Render would give the service: values, generated values, references to the
    database / Redis / another service, and what the owner enters once."""
    env: dict[str, str] = {}
    api = _env(_service("ccp-api"))
    for key, spec in _env(service).items():
        if "value" in spec:
            env[key] = str(spec["value"])
        elif spec.get("generateValue"):
            env[key] = "generated-" + "x" * 40
        elif "fromDatabase" in spec:
            env[key] = "postgresql://ccp:pw@ccp-db:5432/ccp"
        elif spec.get("fromService", {}).get("type") == "keyvalue":
            env[key] = "redis://ccp-redis:6379"
        elif "envVarKey" in spec.get("fromService", {}):
            source = spec["fromService"]["envVarKey"]
            assert source in api, f"{key} copies {source}, which the API does not have"
            env[key] = entered.get(source) or env.get(source) or "generated-" + "x" * 40
        elif spec.get("sync") is False:
            env[key] = entered[key]
    return env


ENTERED = {
    "SECRET_KEY": "entered-once-and-kept-0123456789-abcdefghij",
    "DATA_ENCRYPTION_KEY": TEST_FERNET_KEY,
    "PUBLIC_APP_URL": "https://collect.example.org",
    "STORAGE_ACCESS_KEY_ID": "AKIAEXAMPLE",
    "STORAGE_SECRET_ACCESS_KEY": "example-secret",
    "SMTP_HOST": "smtp.example.org",
    "SMTP_USERNAME": "mailer",
    "SMTP_PASSWORD": "mail-secret",
    "EMAIL_FROM": "Conversation Collection <no-reply@example.org>",
    "ADMIN_EMAIL": "owner@example.org",
    "ADMIN_PASSWORD": "a-strong-admin-password",
    "TXCONTACT_DIALER_USERNAME": "dialer-user",
    "TXCONTACT_DIALER_PASSWORD": "dialer-secret",
    "TXCONTACT_RECORD_USER": "record-user",
    "TXCONTACT_RECORD_PASSWORD": "record-secret",
}


def test_only_the_web_server_is_public_redis_is_private_and_never_evicts() -> None:
    assert _service("ccp-worker")["type"] == "worker"
    redis = _service("ccp-redis")
    assert redis["ipAllowList"] == [], "Redis: private network only"
    assert redis["maxmemoryPolicy"] == "noeviction", "a queued job is never evicted"
    public = {s["name"] for s in BLUEPRINT["services"] if s["type"] == "web"}
    assert public == {"ccp-web"}


def test_there_is_one_hosted_copy() -> None:
    assert not (ROOT / "render.production.yaml").exists(), "one copy for testing and real work"


@pytest.mark.parametrize("name", ["ccp-api", "ccp-worker"])
def test_the_hosted_settings_pass_the_production_rules(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import Settings

    env = _filled(_service(name), ENTERED)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    settings = Settings()  # values come from the environment
    assert settings.app_env == "production"
    assert settings.email_backend == "smtp"
    assert settings.redis_url is not None
    assert settings.storage_key_prefix == "staging/", "where every stored file already lives"
    # The API and the worker both read TxContact's times corrected (D-131).
    assert settings.txcontact_clock_ahead_minutes == 330


# The Celery queues the app sends work to: the default one, and export bundles alone (CALL-04), so
# a long export never holds up recordings, phone-call fetches or emails.
QUEUES = {"celery", "exports"}


def _consumed(command: str | list[str]) -> set[str]:
    """The queues a `celery ... worker` command takes work from (none for any other command)."""
    words = " ".join([command] if isinstance(command, str) else command).split()
    if "celery" not in words or "worker" not in words:
        return set()
    if "-Q" not in words:
        return {"celery"}
    return set(words[words.index("-Q") + 1].split(","))


def test_every_queue_has_a_worker_and_exports_run_one_at_a_time_on_their_own() -> None:
    assert _consumed(_service("ccp-worker")["dockerCommand"]) == QUEUES, "Render: one worker"
    for compose in ("deploy/aws/docker-compose.yml", "infra/docker-compose.yml"):
        services = yaml.safe_load((ROOT / compose).read_text())["services"]
        consumers = {name: _consumed(s.get("command", "")) for name, s in services.items()}
        assert set().union(*consumers.values()) == QUEUES, compose
        [exports] = [name for name, queues in consumers.items() if "exports" in queues]
        assert consumers[exports] == {"exports"}, f"{compose}: exports have their own worker"
        assert "--concurrency=1" in " ".join(services[exports]["command"]), compose
        assert services[exports]["stop_grace_period"] == "2m", compose


def test_the_worker_runs_the_same_code_with_the_api_settings() -> None:
    api, worker = _service("ccp-api"), _service("ccp-worker")
    assert worker["dockerfilePath"] == api["dockerfilePath"]
    assert worker["dockerCommand"].startswith("celery -A app.worker worker")
    api_keys = set(_env(api)) - {
        "PORT",
        "FORWARDED_ALLOW_IPS",
        "ADMIN_EMAIL",
        "ADMIN_PASSWORD",
        "ALLOW_DEMO_SEED",
    }
    assert api_keys <= set(_env(worker)), "every setting the API has, the worker has too"
