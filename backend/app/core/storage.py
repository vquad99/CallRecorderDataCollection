"""Object storage adapter (STOR-012). One S3-compatible implementation serves Wasabi (cloud) and
SeaweedFS (local); nothing outside this module talks to the storage service.

Objects are private. Readers get short-lived signed URLs (STOR-005). Every object carries its
SHA-256 in metadata so integrity can be re-checked without downloading (STOR-006).
"""

from __future__ import annotations

import hashlib
import io
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import Request

from app.core import bucket_check
from app.core.config import Settings
from app.core.errors import AppError


@dataclass(frozen=True)
class ObjectInfo:
    size: int
    sha256: str | None
    content_type: str | None


@dataclass(frozen=True)
class ListedObject:
    key: str  # without the configured key prefix, like every other key the adapter takes
    size: int
    modified: datetime


_MB = 1024 * 1024
# Large files (a 4-hour original is about 2.7 GB) move in 16 MB parts, 4 at a time: about 170 parts,
# well inside S3's 10 000-part limit, with bounded memory (O3).
TRANSFER = TransferConfig(
    multipart_threshold=16 * _MB, multipart_chunksize=16 * _MB, max_concurrency=4
)
MAX_PARTS = 10_000  # S3 (and Wasabi) take at most this many parts for one object
# A stream (an export bundle) has no size known in advance, so its part size cannot grow with it:
# 32 MB parts allow 312.5 GiB (exports stop below that, bundle.MAX_BUNDLE_BYTES). At most 2 parts
# wait in memory (about 64 MB), which a 512 MB worker running two jobs can hold (D-163).
STREAM_TRANSFER = TransferConfig(
    multipart_threshold=32 * _MB, multipart_chunksize=32 * _MB, max_concurrency=2
)
# Not an argument of boto3's TransferConfig: set once made (the default, 10, is 320 MB here).
STREAM_TRANSFER.max_in_memory_upload_chunks = 2
STREAM_MAX_BYTES = STREAM_TRANSFER.multipart_chunksize * MAX_PARTS
# What S3 answers for an object that is not there.
MISSING_CODES = ("404", "NoSuchKey", "NotFound")


def is_missing(exc: ClientError) -> bool:
    """The storage answered that the object is not there."""
    return exc.response.get("Error", {}).get("Code") in MISSING_CODES


class ObjectStorage(Protocol):
    def put_bytes(self, key: str, data: bytes, *, content_type: str, sha256: str) -> None: ...
    def put_file(self, key: str, path: Path, *, content_type: str, sha256: str) -> None: ...
    def put_stream(
        self, key: str, parts: Iterator[bytes], *, content_type: str
    ) -> tuple[int, str]: ...
    def get_to_file(self, key: str, path: Path) -> None: ...
    def append_to(self, key: str, handle: Any) -> int: ...
    def iter_bytes(self, key: str, part_size: int = 1 << 20) -> Iterator[bytes]: ...
    def head(self, key: str) -> ObjectInfo | None: ...
    def signed_get_url(self, key: str, *, seconds: int, download_name: str | None) -> str: ...
    def delete(self, key: str) -> None: ...
    def list_objects(self, prefix: str = "") -> Iterator[ListedObject]: ...
    def ping(self) -> None: ...


class _PartsReader(io.RawIOBase):
    """An iterator of byte parts, read as a file; counts and hashes what passes through."""

    def __init__(self, parts: Iterator[bytes]) -> None:
        self._parts = parts
        self._rest = b""
        self._hash = hashlib.sha256()
        self.size = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any, /) -> int:
        while not self._rest:
            try:
                self._rest = next(self._parts)
            except StopIteration:
                return 0
        count = min(len(buffer), len(self._rest))
        piece = self._rest[:count]
        buffer[:count] = piece
        self._rest = self._rest[count:]
        self._hash.update(piece)
        self.size += count
        return count

    @property
    def sha256(self) -> str:
        return self._hash.hexdigest()


class S3Storage:
    def __init__(self, settings: Settings) -> None:
        local = (settings.storage_endpoint_url or "").startswith("http://")
        self._bucket = str(settings.storage_bucket)
        self._prefix = settings.storage_key_prefix
        # On AWS S3 itself the bucket's own settings are read back (D-189).
        self.on_aws = bucket_check.is_aws(settings)
        # Without keys boto3 uses the server's own AWS role (D-132); Wasabi and local storage
        # are given keys.
        pair = settings.storage_keys
        keys = {"aws_access_key_id": pair[0], "aws_secret_access_key": pair[1]} if pair else {}
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint_url,
            region_name=settings.storage_region,
            **keys,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path" if local else "virtual"},
                retries={"max_attempts": 5, "mode": "standard"},
                connect_timeout=10,
                read_timeout=120,
            ),
        )
        if settings.storage_create_bucket:
            self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except ClientError:
            self._client.create_bucket(Bucket=self._bucket)

    def _key(self, key: str) -> str:
        return f"{self._prefix}{key}"

    def put_bytes(self, key: str, data: bytes, *, content_type: str, sha256: str) -> None:
        self._client.put_object(
            Bucket=self._bucket,
            Key=self._key(key),
            Body=data,
            ContentType=content_type,
            Metadata={"sha256": sha256},
        )

    def put_file(self, key: str, path: Path, *, content_type: str, sha256: str) -> None:
        self._client.upload_file(
            str(path),
            self._bucket,
            self._key(key),
            ExtraArgs={"ContentType": content_type, "Metadata": {"sha256": sha256}},
            Config=TRANSFER,
        )

    def put_stream(self, key: str, parts: Iterator[bytes], *, content_type: str) -> tuple[int, str]:
        """Stores an object that is produced while it is sent (an export bundle): nothing is
        held whole in memory or on disk. Returns its size and SHA-256. A failure while the parts
        are produced ends the upload and leaves no object behind. At most STREAM_MAX_BYTES."""
        reader = _PartsReader(parts)
        # Buffered, so one read gives what was asked for: the raw reader gives one part (about
        # 1 MB) per read, which boto3 took for a small file and then read whole into memory and
        # sent in one piece (D-163). Size and hash are still taken from the raw reader.
        self._client.upload_fileobj(
            io.BufferedReader(reader, buffer_size=_MB),
            self._bucket,
            self._key(key),
            ExtraArgs={"ContentType": content_type},
            Config=STREAM_TRANSFER,
        )
        return reader.size, reader.sha256

    def get_to_file(self, key: str, path: Path) -> None:
        self._client.download_file(self._bucket, self._key(key), str(path), Config=TRANSFER)

    def append_to(self, key: str, handle: Any) -> int:
        body = self._client.get_object(Bucket=self._bucket, Key=self._key(key))["Body"]
        total = 0
        for part in iter(lambda: body.read(1 << 20), b""):
            handle.write(part)
            total += len(part)
        return total

    def iter_bytes(self, key: str, part_size: int = 1 << 20) -> Iterator[bytes]:
        """The object in parts, for streaming it on without holding it in memory (D-094)."""
        body = self._client.get_object(Bucket=self._bucket, Key=self._key(key))["Body"]
        try:
            yield from iter(lambda: body.read(part_size), b"")
        finally:
            body.close()

    def head(self, key: str) -> ObjectInfo | None:
        try:
            meta = self._client.head_object(Bucket=self._bucket, Key=self._key(key))
        except ClientError as exc:
            if is_missing(exc):
                return None
            raise
        return ObjectInfo(
            size=int(meta["ContentLength"]),
            sha256=meta.get("Metadata", {}).get("sha256"),
            content_type=meta.get("ContentType"),
        )

    def signed_get_url(self, key: str, *, seconds: int, download_name: str | None) -> str:
        params: dict[str, Any] = {"Bucket": self._bucket, "Key": self._key(key)}
        if download_name:
            params["ResponseContentDisposition"] = f'attachment; filename="{download_name}"'
        url: str = self._client.generate_presigned_url(
            "get_object", Params=params, ExpiresIn=seconds
        )
        return url

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=self._key(key))

    def ping(self) -> None:
        """Raises when the bucket cannot be reached with these credentials (readiness, O8)."""
        self._client.head_bucket(Bucket=self._bucket)

    def check_settings(self) -> list[bucket_check.Finding]:
        """The bucket's public access, HTTPS, encryption, versioning, ACL and lifecycle settings
        that are not as they must be, or cannot be read (D-189). Only meaningful on AWS S3."""
        return bucket_check.check(self._client, self._bucket)

    def list_objects(self, prefix: str = "") -> Iterator[ListedObject]:
        pages = self._client.get_paginator("list_objects_v2").paginate(
            Bucket=self._bucket, Prefix=self._key(prefix)
        )
        for page in pages:
            for obj in page.get("Contents", []):
                yield ListedObject(
                    key=str(obj["Key"])[len(self._prefix) :],
                    size=int(obj["Size"]),
                    modified=obj["LastModified"],
                )


def build_storage(settings: Settings) -> ObjectStorage | None:
    return S3Storage(settings) if settings.storage_configured else None


def configured(storage: ObjectStorage | None) -> ObjectStorage:
    """The storage, or 503 NOT_CONFIGURED when the server has none."""
    if storage is None:
        raise AppError(
            "File storage is not configured on this server",
            code="NOT_CONFIGURED",
            status_code=503,
        )
    return storage


def require_storage(request: Request) -> ObjectStorage:
    return configured(request.app.state.storage)
