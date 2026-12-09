"""infra/aws records who did what, admins need MFA for a shell, and the server reaches out only on
the ports it uses (D-194; security audit 2026-12-08, L8 and the egress rule).

Before: a shell on the server left no record of what was typed, nothing recorded the account's
AWS API calls, an IAM user without MFA could open a shell, and the server could reach any port
anywhere. The Terraform is read as text, as in test_aws_server_role.py; `terraform validate`
checks that it is valid.

Requirements: SEC-001, SEC-014
"""

from __future__ import annotations

import re

from tests.test_aws_server_role import (
    _actions,
    _all_terraform,
    _block,
    _document,
    _read,
    _statement,
)


def _variable_default(name: str) -> str:
    body = _block(_read("variables.tf"), f'variable "{name}"')
    found = re.search(r"default\s*=\s*(.+)", body)
    assert found is not None, name
    return found.group(1).strip()


def test_an_iam_user_opens_a_shell_only_after_signing_in_with_mfa() -> None:
    mfa = _statement(_document("admin_mfa"), "NoShellWithoutMFA")
    assert re.search(r'effect\s*=\s*"Deny"', mfa)
    assert _actions(mfa) == {"ssm:StartSession", "ssm:ResumeSession"}
    # AWS: BoolIfExists, so a call made with a long-term access key (no MFA flag) is refused too.
    assert re.search(r'test\s*=\s*"BoolIfExists"', mfa)
    assert re.search(r'variable\s*=\s*"aws:MultiFactorAuthPresent"', mfa)
    assert re.search(r'values\s*=\s*\["false"\]', mfa)
    main = _read("main.tf")
    attached = _block(main, 'resource "aws_iam_group_policy_attachment" "admins_mfa"')
    assert "aws_iam_group.admins.name" in attached
    assert "aws_iam_policy.admin_mfa.arn" in attached
    # Only on the IAM users' group: the policy given to roles and IAM Identity Center has no MFA
    # condition (their sessions carry no MFA flag and would be shut out).
    assert "MultiFactorAuthPresent" not in _document("admin_session")
    assert main.count("aws_iam_policy.admin_mfa.arn") == 1


def test_every_shell_is_recorded_in_its_own_log_group() -> None:
    audit = _read("audit.tf")
    document = _block(audit, 'resource "aws_ssm_document" "session_preferences"')
    assert re.search(r'name\s*=\s*"SSM-SessionManagerRunShell"', document)
    assert re.search(r'document_type\s*=\s*"Session"', document)
    assert "cloudWatchLogGroupName      = aws_cloudwatch_log_group.sessions.name" in document
    # The document admins may start a shell with is this one.
    assert "document/SSM-SessionManagerRunShell" in _document("admin_session")
    group = _block(audit, 'resource "aws_cloudwatch_log_group" "sessions"')
    assert re.search(r'name\s*=\s*"/ccp/sessions"', group)
    assert _variable_default("session_log_retention_days") == "365"
    # The server adds to that group only; it may look the group up, never read what is in it.
    records = _statement(_document("logs_and_figures"), "SessionRecords")
    assert _actions(records) == {
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogStreams",
    }
    assert set(re.findall(r"aws_cloudwatch_log_group\.(\w+)", records)) == {"sessions"}
    finds = _statement(_document("logs_and_figures"), "SessionManagerFindsItsLogGroup")
    assert _actions(finds) == {"logs:DescribeLogGroups"}
    assert "logs:GetLogEvents" not in _all_terraform()


def test_the_account_s_api_calls_are_kept_with_their_file_checks() -> None:
    audit = _read("audit.tf")
    trail = _block(audit, 'resource "aws_cloudtrail" "account"')
    assert re.search(r"is_multi_region_trail\s*=\s*true", trail)
    assert re.search(r"include_global_service_events\s*=\s*true", trail)
    assert re.search(r"enable_log_file_validation\s*=\s*true", trail)
    assert _variable_default("cloudtrail") == "true"
    assert _variable_default("trail_retention_days") == "365"
    private = _block(audit, 'resource "aws_s3_bucket_public_access_block" "trail"')
    assert len(re.findall(r"=\s*true", private)) == 4
    policy = _block(audit, 'data "aws_iam_policy_document" "trail_bucket"')
    acl = _statement(policy, "AWSCloudTrailAclCheck20150319")
    write = _statement(policy, "AWSCloudTrailWrite20150319")
    assert _actions(acl) == {"s3:GetBucketAcl"}
    assert _actions(write) == {"s3:PutObject"}
    for statement in (acl, write):
        assert '"cloudtrail.amazonaws.com"' in statement
        assert "values   = [local.trail_arn]" in statement, "this trail only"
    assert '"bucket-owner-full-control"' in write
    assert "local.trail_name" in trail
    assert re.search(r"trail_arn\s*=.*:trail/\$\{local\.trail_name\}", audit)


def test_the_server_reaches_out_only_on_the_ports_it_uses() -> None:
    main = _read("main.tf")
    egress = re.findall(r'resource "aws_vpc_security_group_egress_rule" "(\w+)"', main)
    assert sorted(egress) == ["server", "server_ntp", "server_to_db"]
    assert '"-1"' not in main, "no rule for every protocol"
    assert _variable_default("egress_tcp_ports") == "[22, 80, 443, 587]"
    ntp = _block(main, 'resource "aws_vpc_security_group_egress_rule" "server_ntp"')
    assert re.search(r'ip_protocol\s*=\s*"udp"', ntp)
    assert re.search(r"from_port\s*=\s*123", ntp)
    db = _block(main, 'resource "aws_vpc_security_group_egress_rule" "server_to_db"')
    assert "referenced_security_group_id = aws_security_group.db.id" in db
    assert "cidr_ipv4" not in db
    assert re.search(r"from_port\s*=\s*5432", db)
