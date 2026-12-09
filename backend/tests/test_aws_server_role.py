"""The AWS server's role holds only what the server uses (D-190).

infra/aws gave the role two AWS managed policies: AmazonSSMManagedInstanceCore (it can read every
Parameter Store value in the account) and CloudWatchAgentServerPolicy (it can write any metric
namespace and any log group). api and the workers reach the role too, so those rights were theirs
(security audit 2026-12-08, M3). Now: Session Manager only, figures only under the CloudWatch
agent's namespace, log lines only into the two log groups the server writes.

The Terraform is read as text: these tests check what the files say, `terraform validate` that it
is valid.

Requirements: SEC-014
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra" / "aws"
AGENT = json.loads((ROOT / "deploy" / "aws" / "cloudwatch-agent.json").read_text())


def _read(name: str) -> str:
    return (INFRA / name).read_text()


def _all_terraform() -> str:
    return "\n".join(path.read_text() for path in sorted(INFRA.glob("*.tf")))


def _block(text: str, header: str, start: int = 0) -> str:
    """The Terraform block that starts with `header` (at or after `start`), up to its closing
    brace."""
    begin = text.find(header, start)
    assert begin >= 0, f"no {header}"
    depth = 0
    for i in range(text.index("{", begin), len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[begin : i + 1]
    raise AssertionError(f"{header} is not closed")


def _document(name: str) -> str:
    return _block(_read("main.tf"), f'data "aws_iam_policy_document" "{name}"')


def _statement(document: str, sid: str) -> str:
    """The `statement { sid = "<sid>" ... }` of a policy document."""
    for found in re.finditer(r"statement \{", document):
        body = _block(document, "statement {", found.start())
        if re.search(rf'\bsid\s*=\s*"{sid}"', body):
            return body
    raise AssertionError(f"no statement {sid}")


def _actions(text: str) -> set[str]:
    """Every action named in the `actions = [...]` lists of `text`."""
    found: set[str] = set()
    for listed in re.findall(r"\bactions\s*=\s*\[(.*?)\]", text, re.S):
        found |= set(re.findall(r'"([^"]+)"', listed))
    return found


def test_the_server_role_has_no_aws_managed_policy() -> None:
    terraform = _all_terraform()
    assert "iam::aws:policy/" not in terraform
    assert "aws_iam_role_policy_attachment" not in terraform
    # Its inline policies: these two and the recordings bucket (storage.tf), nothing else.
    attached = re.findall(r'resource "aws_iam_role_policy" "(\w+)"', terraform)
    assert sorted(attached) == ["logs_and_figures", "recordings", "session_manager"]


def test_nothing_in_the_set_up_can_read_parameter_store_or_allow_a_whole_service() -> None:
    terraform = _all_terraform()
    actions = _actions(terraform)
    assert actions, "the policies name their actions"
    assert not {a for a in actions if a.startswith("ssm:GetParameter")}
    assert {a for a in actions if a == "*" or a.endswith(":*")} == {"s3:*"}
    # s3:* is in one statement only: the bucket policy's HTTPS-only Deny.
    https_only = _block(_read("storage.tf"), 'data "aws_iam_policy_document" "recordings_bucket"')
    assert re.search(r'effect\s*=\s*"Deny"', https_only)
    assert '"s3:*"' in https_only
    assert terraform.count('"s3:*"') == 1


def test_session_manager_is_all_systems_manager_gives_the_server() -> None:
    assert _actions(_document("session_manager")) == {
        "ssm:UpdateInstanceInformation",
        "ssmmessages:CreateControlChannel",
        "ssmmessages:CreateDataChannel",
        "ssmmessages:OpenControlChannel",
        "ssmmessages:OpenDataChannel",
    }


def test_figures_go_only_under_the_namespace_the_agent_writes() -> None:
    figures = _statement(_document("logs_and_figures"), "FiguresUnderCCPOnly")
    assert _actions(figures) == {"cloudwatch:PutMetricData"}
    assert re.search(r'test\s*=\s*"StringEquals"', figures)
    assert re.search(r'variable\s*=\s*"cloudwatch:namespace"', figures)
    namespace = re.search(r'values\s*=\s*\["([^"]+)"\]', figures)
    assert namespace is not None
    assert namespace.group(1) == AGENT["metrics"]["namespace"]
    # The disk and memory alarms read the agent's figures there.
    monitoring = _read("monitoring.tf")
    for alarm in ("server_disk", "server_memory"):
        body = _block(monitoring, f'resource "aws_cloudwatch_metric_alarm" "{alarm}"')
        assert re.search(rf'namespace\s*=\s*"{namespace.group(1)}"', body)


def test_log_lines_go_only_into_the_groups_the_server_writes() -> None:
    logs = _statement(_document("logs_and_figures"), "TheServersOwnLogGroups")
    assert _actions(logs) == {
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogStreams",
    }, "no CreateLogGroup: monitoring.tf makes both groups"
    groups = dict(
        re.findall(
            r'resource "aws_cloudwatch_log_group" "(\w+)" \{\s*name\s*=\s*"([^"]+)"',
            _read("monitoring.tf"),
        )
    )
    allowed = {groups[name] for name in re.findall(r"aws_cloudwatch_log_group\.(\w+)", logs)}

    agent_groups = {
        entry["log_group_name"]
        for entry in AGENT["logs"]["logs_collected"]["files"]["collect_list"]
    }
    docker = re.search(
        r"AWS_LOG_GROUP=\$\{aws_cloudwatch_log_group\.(\w+)\.name\}", _read("outputs.tf")
    )
    assert docker is not None
    assert allowed == agent_groups | {groups[docker.group(1)]}
    assert allowed == {"/ccp/app", "/ccp/operations"}
