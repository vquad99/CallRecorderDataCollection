"""The recordings bucket's own settings are read back and reported (D-189, audit 2026-12-08 M2).

On AWS the client made the bucket by hand (D-171): nothing set its protections and nothing
checked them. app/core/bucket_check.py reads them from S3 and names each one that is not as
docs/DEPLOYMENT_AWS.md 4.1 asks, or that the server's role may not read. S3 is stood in for by
botocore's Stubber, which checks every request and answer against S3's own API description.

Requirements: STOR-001, STOR-013, SEC-002, SEC-014, OPS-006
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from botocore.stub import Stubber
from moto import mock_aws
from sqlalchemy import select

from app import cli
from app.core import bucket_check
from app.core.bucket_check import Finding
from app.core.storage import S3Storage
from app.main import create_app
from app.modules.operations import service as operations
from app.modules.operations.models import OperationAlert
from app.modules.recordings import worker_dispatch
from tests.conftest import build_settings

ROOT = Path(__file__).resolve().parents[2]
BUCKET = "data-collection-example"
AWS_ENDPOINT = "https://s3.ap-south-1.amazonaws.com"
HTTPS_ONLY = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "HttpsOnly",
            "Effect": "Deny",
            "Principal": "*",
            "Action": "s3:*",
            "Resource": [f"arn:aws:s3:::{BUCKET}", f"arn:aws:s3:::{BUCKET}/*"],
            "Condition": {"Bool": {"aws:SecureTransport": "false"}},
        }
    ],
}
# A bucket set as docs/DEPLOYMENT_AWS.md 4.1 asks, in the order check() reads it.
GOOD: dict[str, dict[str, Any]] = {
    "get_public_access_block": {
        "PublicAccessBlockConfiguration": {
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        }
    },
    "get_bucket_policy_status": {"PolicyStatus": {"IsPublic": False}},
    "get_bucket_policy": {"Policy": json.dumps(HTTPS_ONLY)},
    "get_bucket_encryption": {
        "ServerSideEncryptionConfiguration": {
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]
        }
    },
    "get_bucket_versioning": {"Status": "Enabled"},
    "get_bucket_ownership_controls": {
        "OwnershipControls": {"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]}
    },
    "get_bucket_lifecycle_configuration": {
        "Rules": [
            {
                "ID": "abort-unfinished-uploads",
                "Status": "Enabled",
                "Filter": {},
                "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7},
            },
            {
                "ID": "deleted-files-gone-after-n-days",
                "Status": "Enabled",
                "Filter": {"Prefix": ""},
                "NoncurrentVersionExpiration": {"NoncurrentDays": 30},
                "Expiration": {"ExpiredObjectDeleteMarker": True},
            },
        ]
    },
}


def set_as_documented(client: Any, bucket: str, *, https_rule: bool = True) -> None:
    """Sets a bucket up as docs/DEPLOYMENT_AWS.md 4.1 asks (also used for moto's stand-in S3).
    `https_rule=False` leaves the HTTPS-only policy out: moto refuses every request under it, as
    it takes none of them for HTTPS (S3 itself serves them)."""
    four = GOOD["get_public_access_block"]["PublicAccessBlockConfiguration"]
    client.put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration=four)
    if https_rule:
        policy = json.dumps(HTTPS_ONLY).replace(BUCKET, bucket)
        client.put_bucket_policy(Bucket=bucket, Policy=policy)
    client.put_bucket_encryption(
        Bucket=bucket,
        ServerSideEncryptionConfiguration=GOOD["get_bucket_encryption"][
            "ServerSideEncryptionConfiguration"
        ],
    )
    client.put_bucket_versioning(Bucket=bucket, VersioningConfiguration={"Status": "Enabled"})
    client.put_bucket_ownership_controls(
        Bucket=bucket,
        OwnershipControls=GOOD["get_bucket_ownership_controls"]["OwnershipControls"],
    )
    client.put_bucket_lifecycle_configuration(
        Bucket=bucket, LifecycleConfiguration=GOOD["get_bucket_lifecycle_configuration"]
    )


def test_a_bucket_made_the_documented_way_passes_and_a_bare_one_does_not() -> None:
    """The same check against moto's stand-in S3, end to end through S3Storage."""
    with mock_aws():
        raw = boto3.client("s3", region_name="ap-south-1")
        raw.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"}
        )
        storage = S3Storage(
            build_settings(
                storage_region="ap-south-1",
                storage_bucket=BUCKET,
                storage_access_key_id="stand-in",
                storage_secret_access_key="stand-in",
            )
        )
        assert storage.on_aws
        assert {f.setting for f in storage.check_settings()} == {
            "Block public access",
            "Bucket policy",
            "Default encryption",
            "Versioning",
            "Object Ownership",
            "Lifecycle rules",
        }
        set_as_documented(raw, BUCKET)
        assert storage.check_settings() == []


def _client() -> Any:
    return boto3.client(
        "s3",
        region_name="ap-south-1",
        endpoint_url=AWS_ENDPOINT,
        aws_access_key_id="stand-in",
        aws_secret_access_key="stand-in",
    )


def _stub(client: Any, changes: dict[str, Any]) -> Stubber:
    """S3 answering GOOD, but for `changes`: an answer, or an error code (str)."""
    stub = Stubber(client)
    for method, good in GOOD.items():
        answer = changes.get(method, good)
        if isinstance(answer, str):
            status = 403 if answer == "AccessDenied" else 404
            stub.add_client_error(
                method,
                service_error_code=answer,
                http_status_code=status,
                expected_params={"Bucket": BUCKET},
            )
        else:
            stub.add_response(method, answer, {"Bucket": BUCKET})
    return stub


def findings(**changes: Any) -> list[str]:
    client = _client()
    with _stub(client, changes) as stub:
        found = bucket_check.check(client, BUCKET)
        stub.assert_no_pending_responses()
    return [str(f) for f in found]


def test_a_bucket_set_as_the_deployment_guide_asks_has_nothing_to_fix() -> None:
    assert findings() == []


def test_each_setting_that_is_not_as_it_must_be_is_named() -> None:
    four = GOOD["get_public_access_block"]["PublicAccessBlockConfiguration"]
    block = {"PublicAccessBlockConfiguration": {**four, "RestrictPublicBuckets": False}}
    assert findings(get_public_access_block=block) == [
        "Block public access: all four must be on; off: RestrictPublicBuckets"
    ]
    assert findings(get_public_access_block="NoSuchPublicAccessBlockConfiguration") == [
        "Block public access: all four must be on; off: BlockPublicAcls, IgnorePublicAcls, "
        "BlockPublicPolicy, RestrictPublicBuckets"
    ]
    assert findings(get_bucket_policy_status={"PolicyStatus": {"IsPublic": True}}) == [
        "Bucket policy: it makes the bucket public"
    ]
    no_rule = (
        "Bucket policy: no HTTPS-only rule (a Deny of s3:* for everyone when aws:SecureTransport "
        f"is false, on {BUCKET} and {BUCKET}/*)"
    )
    assert findings(
        get_bucket_policy_status="NoSuchBucketPolicy", get_bucket_policy="NoSuchBucketPolicy"
    ) == [no_rule]
    assert findings(get_bucket_encryption="ServerSideEncryptionConfigurationNotFoundError") == [
        "Default encryption: off"
    ]
    # Versioning off: no rule for old versions is needed then.
    never = (
        "Versioning: never enabled: a file deleted or overwritten by mistake cannot be brought back"
    )
    assert findings(get_bucket_versioning={}) == [never]
    assert findings(get_bucket_versioning={"Status": "Suspended"}) == [
        never.replace("never enabled", "suspended")
    ]
    writer = {"OwnershipControls": {"Rules": [{"ObjectOwnership": "ObjectWriter"}]}}
    acls = "Object Ownership: ACLs are on (choose Bucket owner enforced)"
    assert findings(get_bucket_ownership_controls=writer) == [acls]
    assert findings(get_bucket_ownership_controls="OwnershipControlsNotFoundError") == [acls]


def test_lifecycle_rules_count_only_when_on_and_for_the_whole_bucket() -> None:
    both = [
        "Lifecycle rules: none removes unfinished uploads",
        "Lifecycle rules: none removes old versions: every deleted or replaced file is kept, and "
        "paid for, for ever",
    ]
    assert findings(get_bucket_lifecycle_configuration="NoSuchLifecycleConfiguration") == both
    rules = GOOD["get_bucket_lifecycle_configuration"]["Rules"]
    off = [{**rule, "Status": "Disabled"} for rule in rules]
    assert findings(get_bucket_lifecycle_configuration={"Rules": off}) == both
    narrowed = [{**rule, "Filter": {"Prefix": "staging/"}} for rule in rules]
    assert findings(get_bucket_lifecycle_configuration={"Rules": narrowed}) == both
    tagged = [{**rule, "Filter": {"Tag": {"Key": "k", "Value": "v"}}} for rule in rules]
    assert findings(get_bucket_lifecycle_configuration={"Rules": tagged}) == both
    # One rule doing both, for the whole bucket, is as good as two.
    merged = {**rules[0], **{k: v for k, v in rules[1].items() if k not in {"ID", "Filter"}}}
    assert findings(get_bucket_lifecycle_configuration={"Rules": [merged]}) == []


def test_a_setting_the_role_may_not_read_is_reported_never_taken_as_fine() -> None:
    client = _client()
    with _stub(client, dict.fromkeys(GOOD, "AccessDenied")):
        found = bucket_check.check(client, BUCKET)
    assert all(f.unreadable for f in found)
    assert [f.problem for f in found] == [
        f"cannot be read (AccessDenied): the role needs {action}"
        for action in bucket_check.READ_ACTIONS
    ]


def test_the_https_only_rule_is_recognised_however_it_is_written() -> None:
    def policy(*statements: dict[str, Any]) -> str:
        return json.dumps({"Version": "2012-10-17", "Statement": list(statements)})

    rule = HTTPS_ONLY["Statement"][0]
    assert isinstance(rule, dict)
    assert bucket_check.https_only(json.dumps(HTTPS_ONLY), BUCKET)
    # One statement per resource, the principal as {"AWS": "*"}, a list of actions, a boolean.
    split = {
        **rule,
        "Principal": {"AWS": "*"},
        "Action": ["s3:*"],
        "Condition": {"Bool": {"aws:SecureTransport": False}},
    }
    assert bucket_check.https_only(
        policy(
            {**split, "Resource": f"arn:aws:s3:::{BUCKET}"},
            {**split, "Resource": f"arn:aws:s3:::{BUCKET}/*"},
        ),
        BUCKET,
    )
    assert bucket_check.https_only(policy({**rule, "Resource": "*"}), BUCKET)
    if_exists = {"BoolIfExists": {"aws:SecureTransport": ["false"]}}
    assert bucket_check.https_only(policy({**rule, "Condition": if_exists}), BUCKET)
    # Not a refusal of all plain HTTP:
    narrower = [
        {**rule, "Resource": f"arn:aws:s3:::{BUCKET}/*"},  # the bucket itself left out
        {**rule, "Effect": "Allow"},
        {**rule, "Principal": {"AWS": "arn:aws:iam::111122223333:root"}},
        {**rule, "Action": "s3:GetObject"},
        {**rule, "Condition": {"Bool": {"aws:SecureTransport": "true"}}},
        {  # only from one network
            **rule,
            "Condition": {
                "Bool": {"aws:SecureTransport": "false"},
                "StringEquals": {"aws:SourceVpc": "vpc-1"},
            },
        },
        {**rule, "Resource": ["arn:aws:s3:::other-bucket", "arn:aws:s3:::other-bucket/*"]},
    ]
    for statement in narrower:
        assert not bucket_check.https_only(policy(statement), BUCKET), statement
    assert not bucket_check.https_only("not json", BUCKET)
    assert not bucket_check.https_only("[]", BUCKET)


def test_only_a_bucket_on_aws_s3_itself_is_checked() -> None:
    def on_aws(endpoint: str | None, bucket: str | None = BUCKET) -> bool:
        settings = build_settings(storage_endpoint_url=endpoint, storage_bucket=bucket)
        return bucket_check.is_aws(settings)

    assert on_aws(AWS_ENDPOINT)
    assert on_aws(None)  # boto3's own address is AWS
    assert not on_aws("https://s3.ap-southeast-1.wasabisys.com")  # Wasabi (Render)
    assert not on_aws("http://127.0.0.1:8333")  # SeaweedFS (local, CI)
    assert not on_aws("http://s3.ap-south-1.amazonaws.com")
    assert not on_aws("https://s3.amazonaws.com.example.org")
    assert not on_aws(AWS_ENDPOINT, bucket=None)


def test_the_role_is_given_exactly_the_rights_the_check_uses() -> None:
    terraform = (ROOT / "infra" / "aws" / "storage.tf").read_text()
    block = re.search(r'sid = "BucketSettings"\s+actions = \[(.*?)\]', terraform, re.DOTALL)
    assert block is not None, "storage.tf recordings_access has a BucketSettings statement"
    assert tuple(re.findall(r'"([^"]+)"', block.group(1))) == bucket_check.READ_ACTIONS
    guide = (ROOT / "docs" / "DEPLOYMENT_AWS.md").read_text(encoding="utf-8")
    for action in bucket_check.READ_ACTIONS:
        assert action in guide, action


def _aws_storage(monkeypatch: pytest.MonkeyPatch, answers: list[Any]) -> S3Storage:
    """An S3Storage for an AWS bucket whose settings read gives `answers` in turn (a list of
    findings, or an exception to raise)."""
    storage = S3Storage(build_settings(storage_endpoint_url=AWS_ENDPOINT, storage_bucket=BUCKET))
    assert storage.on_aws

    def check_settings() -> list[Finding]:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        assert isinstance(answer, list)
        return answer

    monkeypatch.setattr(storage, "check_settings", check_settings)
    monkeypatch.setattr(storage, "ping", lambda: None)
    return storage


def test_the_self_check_reads_the_settings_again_every_quarter_hour(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wrong = [Finding("Versioning", "suspended")]
    storage = _aws_storage(monkeypatch, [wrong, ConnectionError("no answer"), []])
    live = SimpleNamespace(app_env="production")
    app: Any = SimpleNamespace(state=SimpleNamespace(storage=storage, settings=live))
    assert worker_dispatch.bucket_findings(app) == wrong
    assert worker_dispatch.bucket_findings(app) == wrong, "kept, not read again at once"
    later = datetime.now(UTC) - worker_dispatch.BUCKET_CHECK_EVERY - timedelta(seconds=1)
    app.state.bucket_checked_at = later
    assert worker_dispatch.bucket_findings(app) == wrong, "no answer: the last reading stands"
    assert worker_dispatch.bucket_findings(app) == [], "the next sweep reads them again"
    # No storage, or not on AWS (Wasabi, SeaweedFS): nothing is read.
    nothing: Any = SimpleNamespace(state=SimpleNamespace(storage=None, settings=live))
    assert worker_dispatch.bucket_findings(nothing) is None
    seaweed = build_settings(storage_endpoint_url="http://127.0.0.1:8333", storage_bucket=BUCKET)
    local: Any = SimpleNamespace(state=SimpleNamespace(storage=S3Storage(seaweed), settings=live))
    assert worker_dispatch.bucket_findings(local) is None
    # Tests and local copies never read a bucket in the background.
    untouched = _aws_storage(monkeypatch, [])  # reading would fail: nothing to answer
    test_copy: Any = SimpleNamespace(
        state=SimpleNamespace(storage=untouched, settings=SimpleNamespace(app_env="test"))
    )
    assert worker_dispatch.bucket_findings(test_copy) is None


def test_what_the_self_check_tells_the_people_who_run_the_platform() -> None:
    assert operations._bucket_problems(None) == []
    assert operations._bucket_problems([]) == []
    problems = operations._bucket_problems(
        [
            Finding("Versioning", "suspended: a file deleted ... cannot be brought back"),
            Finding("Default encryption", "off"),
            Finding("Bucket policy", "cannot be read (AccessDenied): ...", True),
            Finding("Lifecycle rules", "cannot be read (AccessDenied): ...", True),
        ]
    )
    assert [(p.code, p.count) for p in problems] == [
        ("BUCKET_SETTINGS_WRONG", 2),
        ("BUCKET_SETTINGS_UNREADABLE", 2),
    ]
    assert problems[0].summary.startswith(
        "The recordings bucket is not set as it must be: Versioning: suspended"
    )
    assert "Default encryption: off" in problems[0].summary
    assert "Bucket policy, Lifecycle rules, so nothing checks them" in problems[1].summary
    assert all(action in problems[1].summary for action in bucket_check.READ_ACTIONS)


@pytest.mark.db
def test_a_wrong_bucket_is_on_the_status_page_and_emailed(
    migrated_db: str, outbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(
        build_settings(
            database_url=migrated_db,
            email_file_dir=str(outbox),
            alert_email="ops@example.org",
            storage_endpoint_url=AWS_ENDPOINT,
            storage_bucket=BUCKET,
        )
    )
    app.state.storage = _aws_storage(
        monkeypatch, [[Finding("Block public access", "all four must be on; off: BlockPublicAcls")]]
    )
    # As on the live server (APP_ENV=production), without its start-up rules.
    app.state.settings = app.state.settings.model_copy(update={"app_env": "production"})
    assert worker_dispatch.check_operations(app) == "problems"
    with app.state.session_factory() as db:
        alert = db.scalars(
            select(OperationAlert).where(OperationAlert.code == "BUCKET_SETTINGS_WRONG")
        ).one()
    assert alert.active
    assert "Block public access: all four must be on; off: BlockPublicAcls" in alert.summary


def test_bucket_check_prints_what_to_fix(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = build_settings(storage_endpoint_url=AWS_ENDPOINT, storage_bucket=BUCKET)
    answers: list[Any] = [[Finding("Default encryption", "off")], []]
    monkeypatch.setattr(cli, "_storage", lambda _: _aws_storage(monkeypatch, answers))
    assert cli.run_bucket_check(settings) == 1
    out = capsys.readouterr().out
    assert "FAILED bucket settings: 1 to fix" in out
    assert "Default encryption: off" in out
    assert cli.run_bucket_check(settings) == 0
    assert "ok     bucket settings" in capsys.readouterr().out
    # Wasabi or the local stand-in: said, not passed.
    local = build_settings(storage_endpoint_url="http://127.0.0.1:8333", storage_bucket=BUCKET)
    monkeypatch.setattr(cli, "_storage", lambda _: S3Storage(local))
    assert cli.run_bucket_check(local) == 1
    assert "not checked (not AWS S3)" in capsys.readouterr().out
