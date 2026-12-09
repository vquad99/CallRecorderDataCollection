"""Who may reach the AWS server, and whose address a visitor is counted under (D-191).

Caddyfile serves visitors who reach the server straight (dubdesk.live today: no Cloudflare). It
trusted CF-Connecting-IP from Cloudflare's addresses, and a Cloudflare Worker may set that header
to anything on a site not behind Cloudflare: anyone could choose the address their sign-ins were
counted and logged under. Now it trusts no proxy. Caddyfile.cloudflare, for Cloudflare in front,
lets in only Cloudflare sending the zone's own client certificate (security audit 2026-12-08, L6).
compose.sh starts Caddy again when its file or certificates change; deploy.sh first checks that
Caddy can load them.

Caddy itself runs both files in CI's aws-stack job (with and without the client certificate).

Requirements: SEC-002, SEC-005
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
AWS = ROOT / "deploy" / "aws"
CA = "/certs/origin-pull-ca.pem"


def _text(name: str) -> str:
    return (AWS / name).read_text()


def _site_blocks(caddyfile: str) -> dict[str, str]:
    """Each top-level block's body, by its first line (site address or snippet name)."""
    blocks: dict[str, str] = {}
    lines = [line for line in caddyfile.splitlines() if not line.lstrip().startswith("#")]
    depth, head = 0, ""
    body: list[str] = []
    for line in lines:
        if depth == 0 and line.rstrip().endswith("{"):
            head, body = line.rstrip()[:-1].strip(), []
        elif depth > 0:
            body.append(line)
        depth += line.count("{") - line.count("}")
        if depth == 0 and head:
            blocks[head] = "\n".join(body[:-1])
            head = ""
    return blocks


def test_the_live_caddyfile_trusts_no_proxy_and_no_header() -> None:
    caddyfile = _text("Caddyfile")
    code = "\n".join(line for line in caddyfile.splitlines() if not line.lstrip().startswith("#"))
    assert "trusted_proxies" not in code
    assert "client_ip_headers" not in code
    assert "{client_ip}" not in code
    site = _site_blocks(caddyfile)["{$SITE_ADDRESS}"]
    assert "header_up X-Real-IP {remote_host}" in site, "the connection's own address"


def test_with_cloudflare_only_the_zones_own_certificate_gets_in() -> None:
    blocks = _site_blocks(_text("Caddyfile.cloudflare"))
    snippets = {name[1:-1]: body for name, body in blocks.items() if name.startswith("(")}
    assert len(snippets) == 1
    ((snippet, rules),) = snippets.items()
    assert re.search(r"tls \{\$TLS\} \{\s*client_auth \{", rules)
    assert re.search(r"^\s*mode require_and_verify$", rules, re.M)
    assert re.search(rf"^\s*trust_pool file {re.escape(CA)}$", rules, re.M)
    # Every site imports it, and none has a tls line of its own.
    sites = {name: body for name, body in blocks.items() if "{$SITE_ADDRESS}" in name}
    assert set(sites) == {"{$SITE_ADDRESS}", "www.{$SITE_ADDRESS}"}
    for body in sites.values():
        assert f"import {snippet}" in body
        assert not re.search(r"^\s*tls ", body, re.M)
    assert "header_up X-Real-IP {client_ip}" in sites["{$SITE_ADDRESS}"]


def test_with_cloudflare_the_visitors_address_comes_only_from_cloudflares_ranges() -> None:
    caddyfile = _text("Caddyfile.cloudflare")
    trusted = re.search(r"trusted_proxies static ([^\n]+)", caddyfile)
    assert trusted is not None
    assert re.search(r"^\s*client_ip_headers CF-Connecting-IP$", caddyfile, re.M)
    variables = (ROOT / "infra" / "aws" / "variables.tf").read_text()
    ingress = re.search(r'variable "web_ingress_cidrs" \{.*?default = \[(.*?)\]', variables, re.S)
    assert ingress is not None
    # The security group's rules are IPv4 only; Caddy also lists Cloudflare's IPv6 ranges.
    ipv4 = [cidr for cidr in trusted.group(1).split() if ":" not in cidr]
    assert ipv4 == re.findall(r'"([^"]+)"', ingress.group(1))
    assert all("/" in cidr for cidr in trusted.group(1).split())


def test_both_files_serve_the_same_site() -> None:
    def served(name: str) -> tuple[str, str]:
        blocks = _site_blocks(_text(name))
        site = blocks["{$SITE_ADDRESS}"]
        proxy = re.search(r"reverse_proxy web:8080 \{(.*?)\n\t\}", site, re.S)
        assert proxy is not None
        rules = "\n".join(
            line.strip()
            for line in proxy.group(1).splitlines()
            if line.strip() and not line.strip().startswith(("#", "header_up X-Real-IP"))
        )
        return rules, blocks["www.{$SITE_ADDRESS}"].strip().splitlines()[-1].strip()

    assert served("Caddyfile") == served("Caddyfile.cloudflare")
    assert served("Caddyfile")[0] == "flush_interval -1"


def _compose() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(_text("docker-compose.yml"))
    services: dict[str, Any] = loaded["services"]
    return services


def test_caddy_check_loads_exactly_what_caddy_will_load_and_reaches_nothing() -> None:
    services = _compose()
    caddy, check = services["caddy"], services["caddy-check"]
    caddyfile = "./${CADDYFILE:-Caddyfile}:/etc/caddy/Caddyfile:ro"
    assert caddyfile in caddy["volumes"]
    assert check["volumes"] == [caddyfile, "./certs:/certs:ro"]
    assert "./certs:/certs:ro" in caddy["volumes"]
    assert check["image"] == caddy["image"]
    assert check["environment"] == caddy["environment"]
    assert check["network_mode"] == "none"
    assert check["profiles"] == ["tools"]
    assert check["command"] == "caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile"
    assert caddy["labels"] == {"ccp.caddy-files": "${CADDY_FILES_SHA:-}"}


def test_a_deploy_checks_caddy_before_it_swaps_anything() -> None:
    deploy = _text("deploy.sh")
    body = deploy[deploy.index("deploy_here() {") :]
    check = body.index("compose run --rm -T caddy-check")
    assert body.index("compose build api web") < check
    assert check < body.index("compose run --rm -T migrate")
    assert check < body.index("compose up -d")
    assert 'fail "Caddy cannot load' in body[check : check + 300]


needs_bash = pytest.mark.skipif(
    BASH is None, reason="needs bash (Git for Windows' bash on Windows)"
)


class Wrapper:
    """deploy/aws/compose.sh in a throwaway folder, with a stand-in docker that prints what Compose
    would be given."""

    def __init__(self, tmp: Path) -> None:
        self.dir, self.bin = tmp / "aws", tmp / "bin"
        self.dir.mkdir()
        self.bin.mkdir()
        for name in ("compose.sh", "Caddyfile", "Caddyfile.cloudflare"):
            data = (AWS / name).read_bytes().replace(b"\r\n", b"\n")
            (self.dir / name).write_bytes(data)
        self.env("DB_HOST=db.invalid")
        docker = self.bin / "docker"
        docker.write_text(
            '#!/bin/sh\necho "CADDYFILE=$CADDYFILE CADDY_FILES_SHA=$CADDY_FILES_SHA"\n',
            newline="\n",
        )
        docker.chmod(0o755)

    def env(self, *lines: str) -> None:
        (self.dir / ".env").write_text("".join(line + "\n" for line in lines), newline="\n")

    def run(self) -> subprocess.CompletedProcess[str]:
        assert BASH is not None
        environ = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"}
        return subprocess.run(  # noqa: S603 (the repository's own script on a throwaway copy)
            [BASH, (self.dir / "compose.sh").as_posix(), "ps"],
            env=environ,
            capture_output=True,
            text=True,
            check=False,
        )

    def seen(self) -> tuple[str, str]:
        done = self.run()
        assert done.returncode == 0, done.stderr
        found = re.search(r"CADDYFILE=(\S+) CADDY_FILES_SHA=([0-9a-f]{16})", done.stdout)
        assert found is not None, done.stdout
        return found.group(1), found.group(2)


@needs_bash
def test_caddy_is_started_again_exactly_when_its_file_or_certificates_change(
    tmp_path: Path,
) -> None:
    wrapper = Wrapper(tmp_path)
    name, first = wrapper.seen()
    assert name == "Caddyfile"
    assert wrapper.seen() == (name, first), "nothing changed: Caddy keeps running"

    (wrapper.dir / "Caddyfile").write_text(_text("Caddyfile") + "# changed\n", newline="\n")
    _, edited = wrapper.seen()
    assert edited != first

    (wrapper.dir / "certs").mkdir()
    (wrapper.dir / "certs" / "origin-pull-ca.pem").write_text("a CA\n", newline="\n")
    _, with_ca = wrapper.seen()
    assert with_ca != edited

    wrapper.env("DB_HOST=db.invalid", "CADDYFILE=Caddyfile.cloudflare")
    name, cloudflare = wrapper.seen()
    assert name == "Caddyfile.cloudflare"
    assert cloudflare not in {first, edited, with_ca}


@needs_bash
def test_a_caddyfile_setting_that_names_no_file_stops_every_compose_command(tmp_path: Path) -> None:
    wrapper = Wrapper(tmp_path)
    wrapper.env("DB_HOST=db.invalid", "CADDYFILE=Caddyfile.cloudfare")
    done = wrapper.run()
    assert done.returncode == 1
    assert "CADDYFILE=Caddyfile.cloudfare in .env is not a file in deploy/aws" in done.stderr
    assert "CADDY_FILES_SHA" not in done.stdout, "docker was not called"
