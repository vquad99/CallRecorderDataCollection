"""The AWS server checks the database's certificate, not only that the link is encrypted (D-193).

It used sslmode=require: TLS, but any certificate was taken, so anything that could stand between
the server and RDS could have read the passwords and every row (security audit 2026-12-08). Now
the API, the workers, migrations and pgtools take only a certificate from one of Amazon RDS's own
roots (deploy/aws/rds-global-bundle.pem, AWS's global bundle) that names DB_HOST. The stand-in
database container (CI, trials, LOCAL_DB=1) keeps its own settings, without TLS.

Requirements: SEC-002
"""

from __future__ import annotations

import ssl
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import create_engine, make_url

from tests.conftest import build_settings

ROOT = Path(__file__).resolve().parents[2]
AWS = ROOT / "deploy" / "aws"
BUNDLE = AWS / "rds-global-bundle.pem"
IN_CONTAINERS = "/etc/ssl/rds/global-bundle.pem"
CHECKED = f"?sslmode=verify-full&sslrootcert={IN_CONTAINERS}"


def _load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((AWS / name).read_text())
    return loaded


def test_every_rds_connection_checks_the_certificate_and_the_name() -> None:
    compose = _load("docker-compose.yml")
    services = compose["services"]
    assert compose["x-app-env"]["DATABASE_URL"].endswith(CHECKED)
    assert services["migrate"]["environment"]["MIGRATION_DATABASE_URL"].endswith(CHECKED)
    pgtools = services["pgtools"]["environment"]
    assert (pgtools["PGSSLMODE"], pgtools["PGSSLROOTCERT"]) == ("verify-full", IN_CONTAINERS)
    text = (AWS / "docker-compose.yml").read_text()
    assert "sslmode=require" not in text
    assert "PGSSLMODE: require" not in text


def test_the_bundle_reaches_every_container_that_talks_to_rds() -> None:
    compose = _load("docker-compose.yml")
    mount = f"./{BUNDLE.name}:{IN_CONTAINERS}:ro"
    assert compose["x-rds-ca"] == mount
    services = compose["services"]
    assert compose["x-app"]["volumes"] == [mount]
    # x-app's keys as merged into each service: one that set its own volumes would lose the mount.
    for name in ("api", "worker", "exports-worker", "migrate", "pgtools"):
        assert services[name]["volumes"] == [mount], name


def test_the_bundle_is_amazon_rds_s_roots_and_nothing_else() -> None:
    text = BUNDLE.read_text()
    assert "PRIVATE" not in text
    context = ssl.create_default_context(cafile=str(BUNDLE))
    roots: list[Any] = context.get_ca_certs()
    assert len(roots) == text.count("-----BEGIN CERTIFICATE-----") > 100
    names = []
    for root in roots:
        subject: dict[str, str] = dict(pair[0] for pair in root["subject"])
        assert subject["organizationalUnitName"] == "Amazon RDS"
        assert root["subject"] == root["issuer"], "roots only"
        names.append(subject["commonName"])
    # The region the set-up names by default, and the one the server is in.
    for region in ("ap-south-1", "ap-southeast-1"):
        assert f"Amazon RDS {region} Root CA RSA2048 G1" in names


def test_the_app_hands_both_settings_to_the_database_driver() -> None:
    url = "postgresql://app:pw@db.example.ap-south-1.rds.amazonaws.com:5432/ccp" + CHECKED
    settings = build_settings(database_url=url)
    parsed = make_url(settings.database_url.get_secret_value())
    _, given = create_engine(parsed).dialect.create_connect_args(parsed)
    assert given["sslmode"] == "verify-full"
    assert given["sslrootcert"] == IN_CONTAINERS


def test_the_stand_in_database_keeps_its_own_settings() -> None:
    localdb = _load("docker-compose.localdb.yml")
    assert "sslmode" not in localdb["x-app-db"]["DATABASE_URL"]
    services = localdb["services"]
    assert "sslmode" not in services["migrate"]["environment"]["MIGRATION_DATABASE_URL"]
    assert services["pgtools"]["environment"]["PGSSLMODE"] == "disable"
