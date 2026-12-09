"""The recordings bucket's own settings, read back from S3 (security audit 2026-12-08 M2, D-189).

On AWS the client made the bucket by hand (D-171), so nothing set its protections and nothing
checked them: a bucket left public would expose recordings, consent forms and address proofs.
What is read back, as docs/DEPLOYMENT_AWS.md 4.1 asks:

- Block public access: all four on; the bucket policy does not make the bucket public.
- Bucket policy: HTTPS only (a Deny of s3:* for everyone when aws:SecureTransport is false, on the
  bucket and on its objects).
- Default encryption on; Versioning enabled; ACLs off (Object Ownership: bucket owner enforced).
- Lifecycle, for the whole bucket: unfinished uploads removed; with versioning, the old versions
  of replaced and deleted files removed after some days (without it they are paid for, for ever).

Only for AWS S3 itself: Wasabi and the local stand-ins do not have these settings. The server's
role needs the read rights in READ_ACTIONS; a setting it may not read is reported as unreadable,
never taken as fine. The self-check reads them every BUCKET_CHECK_EVERY (System status, alert
email); `python -m app.cli bucket-check` reads them at once.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from botocore.exceptions import ClientError

from app.core.config import Settings

# What the server's role needs to read the settings (storage.tf `recordings_access`, 4.1).
READ_ACTIONS = (
    "s3:GetBucketPublicAccessBlock",
    "s3:GetBucketPolicyStatus",
    "s3:GetBucketPolicy",
    "s3:GetEncryptionConfiguration",
    "s3:GetBucketVersioning",
    "s3:GetBucketOwnershipControls",
    "s3:GetLifecycleConfiguration",
)
# S3's answers for a setting that was never made: the setting is off, not unreadable.
_NOT_SET = {
    "NoSuchPublicAccessBlockConfiguration",
    "NoSuchBucketPolicy",
    "ServerSideEncryptionConfigurationNotFoundError",
    "OwnershipControlsNotFoundError",
    "NoSuchLifecycleConfiguration",
}
_BLOCKS = ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")
_ENCRYPTIONS = {"AES256", "aws:kms", "aws:kms:dsse"}


@dataclass(frozen=True)
class Finding:
    setting: str
    problem: str
    unreadable: bool = False  # the server's role may not read this setting

    def __str__(self) -> str:
        return f"{self.setting}: {self.problem}"


def is_aws(settings: Settings) -> bool:
    """The bucket is on AWS S3 itself: no endpoint (boto3's own) or an https amazonaws.com one."""
    if not settings.storage_bucket:
        return False
    endpoint = settings.storage_endpoint_url
    if not endpoint:
        return True
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (
        host.endswith(".amazonaws.com") or host.endswith(".amazonaws.com.cn")
    )


def _strings(value: object) -> list[str]:
    """A policy value as lower-case strings: one value or a list of them (booleans as words)."""
    items = value if isinstance(value, list) else [value]
    return [str(item).lower() for item in items if item is not None]


def _everyone(principal: object) -> bool:
    if principal == "*":
        return True
    return isinstance(principal, dict) and "*" in _strings(principal.get("AWS"))


def _insecure_only(condition: object) -> bool:
    """The condition is exactly "aws:SecureTransport is false" (Bool or BoolIfExists)."""
    if not isinstance(condition, dict):
        return False
    pairs = [
        (operator.lower(), key.lower(), tuple(_strings(value)))
        for operator, keys in condition.items()
        if isinstance(keys, dict)
        for key, value in keys.items()
    ]
    return len(pairs) == 1 and pairs[0] in {
        ("bool", "aws:securetransport", ("false",)),
        ("boolifexists", "aws:securetransport", ("false",)),
    }


def https_only(policy: str, bucket: str) -> bool:
    """The bucket policy refuses every request over plain HTTP, to the bucket and its objects."""
    try:
        document = json.loads(policy)
    except ValueError:
        return False
    statements = document.get("Statement") if isinstance(document, dict) else None
    if isinstance(statements, dict):
        statements = [statements]
    covered: set[str] = set()
    for statement in statements if isinstance(statements, list) else []:
        if not isinstance(statement, dict) or statement.get("Effect") != "Deny":
            continue
        if not _everyone(statement.get("Principal")):
            continue
        if not {"s3:*", "*"} & set(_strings(statement.get("Action"))):
            continue
        if not _insecure_only(statement.get("Condition")):
            continue
        for resource in _strings(statement.get("Resource")):
            if resource == "*":
                covered |= {"bucket", "objects"}
            elif resource.endswith(f":::{bucket.lower()}"):
                covered.add("bucket")
            elif resource.endswith(f":::{bucket.lower()}/*"):
                covered.add("objects")
    return covered == {"bucket", "objects"}


def _whole_bucket(rule: dict[str, Any]) -> bool:
    """A lifecycle rule for every file: no prefix or tag narrows it."""
    if rule.get("Prefix"):
        return False
    narrowed = rule.get("Filter") or {}
    if narrowed.get("Prefix") or "Tag" in narrowed:
        return False
    both = narrowed.get("And") or {}
    return not both.get("Prefix") and not both.get("Tags")


def check(client: Any, bucket: str) -> list[Finding]:
    """What is not as it must be, or cannot be read; empty when every setting is right. Raises
    when S3 does not answer at all (the caller tries again later)."""
    found: list[Finding] = []

    def read(setting: str, action: str, call: Callable[[], Any]) -> dict[str, Any] | None:
        try:
            answer: dict[str, Any] = call()
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", "")) or "error"
            if code in _NOT_SET:
                return {}
            found.append(
                Finding(setting, f"cannot be read ({code}): the role needs {action}", True)
            )
            return None
        return answer

    block = read(
        "Block public access",
        "s3:GetBucketPublicAccessBlock",
        lambda: client.get_public_access_block(Bucket=bucket),
    )
    if block is not None:
        given = block.get("PublicAccessBlockConfiguration") or {}
        off = [name for name in _BLOCKS if given.get(name) is not True]
        if off:
            found.append(
                Finding("Block public access", f"all four must be on; off: {', '.join(off)}")
            )

    status = read(
        "Bucket policy",
        "s3:GetBucketPolicyStatus",
        lambda: client.get_bucket_policy_status(Bucket=bucket),
    )
    if status is not None and (status.get("PolicyStatus") or {}).get("IsPublic") is True:
        found.append(Finding("Bucket policy", "it makes the bucket public"))

    policy = read(
        "Bucket policy", "s3:GetBucketPolicy", lambda: client.get_bucket_policy(Bucket=bucket)
    )
    if policy is not None and not https_only(str(policy.get("Policy") or ""), bucket):
        found.append(
            Finding(
                "Bucket policy",
                "no HTTPS-only rule (a Deny of s3:* for everyone when aws:SecureTransport is "
                f"false, on {bucket} and {bucket}/*)",
            )
        )

    encryption = read(
        "Default encryption",
        "s3:GetEncryptionConfiguration",
        lambda: client.get_bucket_encryption(Bucket=bucket),
    )
    if encryption is not None:
        rules = (encryption.get("ServerSideEncryptionConfiguration") or {}).get("Rules") or []
        algorithms = {
            (rule.get("ApplyServerSideEncryptionByDefault") or {}).get("SSEAlgorithm")
            for rule in rules
        }
        if not algorithms & _ENCRYPTIONS:
            found.append(Finding("Default encryption", "off"))

    versioning = read(
        "Versioning", "s3:GetBucketVersioning", lambda: client.get_bucket_versioning(Bucket=bucket)
    )
    versioned = versioning is not None and versioning.get("Status") == "Enabled"
    if versioning is not None and not versioned:
        found.append(
            Finding(
                "Versioning",
                f"{(versioning.get('Status') or 'never enabled').lower()}: a file deleted or "
                "overwritten by mistake cannot be brought back",
            )
        )

    ownership = read(
        "Object Ownership",
        "s3:GetBucketOwnershipControls",
        lambda: client.get_bucket_ownership_controls(Bucket=bucket),
    )
    if ownership is not None:
        rules = (ownership.get("OwnershipControls") or {}).get("Rules") or []
        if not any(rule.get("ObjectOwnership") == "BucketOwnerEnforced" for rule in rules):
            found.append(Finding("Object Ownership", "ACLs are on (choose Bucket owner enforced)"))

    lifecycle = read(
        "Lifecycle rules",
        "s3:GetLifecycleConfiguration",
        lambda: client.get_bucket_lifecycle_configuration(Bucket=bucket),
    )
    if lifecycle is not None:
        rules = [
            rule
            for rule in lifecycle.get("Rules") or []
            if rule.get("Status") == "Enabled" and _whole_bucket(rule)
        ]
        if not any("AbortIncompleteMultipartUpload" in rule for rule in rules):
            found.append(Finding("Lifecycle rules", "none removes unfinished uploads"))
        if versioned and not any("NoncurrentVersionExpiration" in rule for rule in rules):
            found.append(
                Finding(
                    "Lifecycle rules",
                    "none removes old versions: every deleted or replaced file is kept, and "
                    "paid for, for ever",
                )
            )
    return found
