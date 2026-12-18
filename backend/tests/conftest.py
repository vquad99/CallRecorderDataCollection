"""Shared fixtures.

Unit tests build Settings directly and point DATABASE_URL at a closed port, so they never touch a
database. Tests marked ``db`` need TEST_DATABASE_URL (a database whose name ends in ``_test``,
FND-010). With REQUIRE_DB_TESTS=1 (CI) a missing test database is an error, never a silent skip.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent
UNREACHABLE_DB = "postgresql+psycopg://ccp:unit-test-db-password@127.0.0.1:1/unreachable"
TEST_SECRET = "unit-test-secret-key-0123456789-abcdefghij"
# Encryption key for this test run only: generated fresh, never stored anywhere.
TEST_FERNET_KEY = Fernet.generate_key().decode()

MakeClient = Callable[..., TestClient]

SETTINGS_ENV = [
    "APP_ENV",
    "DATABASE_URL",
    "SECRET_KEY",
    "CORS_ALLOWED_ORIGINS",
    "LOG_LEVEL",
    "ENABLE_API_DOCS",
    "DB_POOL_SIZE",
    "DB_MAX_OVERFLOW",
    "DB_POOL_TIMEOUT_SECONDS",
    "DB_POOL_RECYCLE_SECONDS",
    "DB_CONNECT_TIMEOUT_SECONDS",
    "REDIS_URL",
    "DATA_ENCRYPTION_KEY",
    "PUBLIC_APP_URL",
    "EMAIL_BACKEND",
    "SMTP_HOST",
    "COOKIE_SECURE",
    "EMAIL_FILE_DIR",
    "STORAGE_ENDPOINT_URL",
    "STORAGE_BUCKET",
    "STORAGE_ACCESS_KEY_ID",
    "STORAGE_SECRET_ACCESS_KEY",
    "STORAGE_KEY_PREFIX",
    "TXCONTACT_BASE_URL",
    "TXCONTACT_AGENT_URL",
    "TXCONTACT_TENANT_ID",
    "TXCONTACT_EXTENSION",
    "TXCONTACT_SEAT_LOGIN",
]


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SETTINGS_ENV:
        monkeypatch.delenv(name, raising=False)


def build_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "app_env": "test",
        "database_url": UNREACHABLE_DB,
        "secret_key": TEST_SECRET,
        "cors_allowed_origins": ["http://localhost:5173"],
        "db_connect_timeout_seconds": 2,
        "data_encryption_key": TEST_FERNET_KEY,
        # Tests are not throttled unless a test sets its own limit.
        "rate_limit_reads_per_minute": 100_000,
        "rate_limit_writes_per_minute": 100_000,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def make_client() -> Iterator[MakeClient]:
    clients: list[TestClient] = []

    def _make(app: FastAPI | None = None, **overrides: Any) -> TestClient:
        client = TestClient(app or create_app(build_settings(**overrides)))
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.close()


def assert_test_database_name(url: str) -> None:
    """Refuse any database whose name does not end in _test (FND-010)."""
    name = make_url(url).database or ""
    if not name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run tests against database '{name}': name must end in _test"
        )


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        if os.environ.get("REQUIRE_DB_TESTS") == "1":
            pytest.fail("REQUIRE_DB_TESTS=1 but TEST_DATABASE_URL is not set")
        pytest.skip("TEST_DATABASE_URL not set (database tests NOT RUN)")
    assert_test_database_name(url)
    return url


def reset_schema(url: str) -> None:
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "app/db/migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture
def migrated_db(test_database_url: str) -> str:
    """An empty test database upgraded to the latest migration."""
    reset_schema(test_database_url)
    command.upgrade(alembic_config(test_database_url), "head")
    return test_database_url


# ---------------------------------------------------------------- Phase 2: accounts on a real database

TEST_PASSWORD = "correct-horse-battery-staple"


class Api:
    """TestClient wrapper that sends the CSRF header from its own cookie, like the browser does."""

    def __init__(self, client: TestClient) -> None:
        self.client = client

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = dict(extra or {})
        token = self.client.cookies.get("csrf_token")
        if token:
            headers["X-CSRF-Token"] = token
        return headers

    def get(self, url: str, **kw: Any) -> Any:
        return self.client.get(url, **kw)

    def post(self, url: str, json: Any = None, **kw: Any) -> Any:
        return self.client.post(
            url, json=json, headers=self._headers(kw.pop("headers", None)), **kw
        )

    def put(self, url: str, json: Any = None, **kw: Any) -> Any:
        return self.client.put(url, json=json, headers=self._headers(kw.pop("headers", None)), **kw)

    def patch(self, url: str, json: Any = None, **kw: Any) -> Any:
        return self.client.patch(
            url, json=json, headers=self._headers(kw.pop("headers", None)), **kw
        )

    def delete(self, url: str, **kw: Any) -> Any:
        return self.client.delete(url, headers=self._headers(kw.pop("headers", None)), **kw)

    def login(self, email: str, password: str = TEST_PASSWORD, totp_code: str | None = None) -> Any:
        self.client.get("/api/v1/auth/csrf")
        body: dict[str, Any] = {"email": email, "password": password}
        if totp_code:
            body["totp_code"] = totp_code
        return self.post("/api/v1/auth/login", json=body)


@pytest.fixture
def outbox(tmp_path: Path) -> Path:
    return tmp_path / "outbox"


@pytest.fixture
def db_app(migrated_db: str, outbox: Path) -> FastAPI:
    return create_app(build_settings(database_url=migrated_db, email_file_dir=str(outbox)))


@pytest.fixture
def db(db_app: FastAPI) -> Iterator[Any]:
    with db_app.state.session_factory() as session:
        yield session


@pytest.fixture
def new_api(db_app: FastAPI) -> Iterator[Callable[[], Api]]:
    clients: list[TestClient] = []

    def _make() -> Api:
        client = TestClient(db_app)
        clients.append(client)
        return Api(client)

    yield _make
    for client in clients:
        client.close()


def make_user(
    db: Any,
    email: str,
    roles: list[str],
    *,
    password: str | None = TEST_PASSWORD,
    status: str = "ACTIVE",
    projects: list[Any] | None = None,
    adds_participants: bool = False,
    creates_tasks: bool = False,
) -> Any:
    """`adds_participants` / `creates_tasks`: an admin of each project let this moderator add
    people (D-183) / make tasks from their own people (D-184)."""
    from sqlalchemy import select as _select

    from app.modules.auth.models import RoleRecord, User
    from app.modules.auth.security import hash_password
    from app.modules.projects.models import ProjectMembership

    user = User(
        email=email,
        display_name=email.split("@")[0],
        password_hash=hash_password(password) if password else None,
        status=status,
    )
    user.roles = list(db.scalars(_select(RoleRecord).where(RoleRecord.code.in_(roles))).all())
    db.add(user)
    db.flush()
    for project in projects or []:
        db.add(
            ProjectMembership(
                user_id=user.id,
                project_id=project.id,
                may_add_participants=adds_participants,
                may_create_tasks=creates_tasks,
            )
        )
    db.commit()
    return user


def make_project(
    db: Any,
    code: str,
    status: str = "ACTIVE",
    *,
    max_conversations_per_speaker: int | None = None,
    max_speaking_minutes_per_speaker: int | None = None,
    unique_pairs: bool = False,
    device_fields: tuple[str, ...] = (),
    payment_details_required: bool = False,
    sqc_percent: int = 0,
    consent_form_pages: int = 1,
    speakers_in_id_order: bool = False,
    qc_takes_recording_length: bool = False,
) -> Any:
    """A project. Its pairing rules (D-143) are off unless asked for: many tests make several
    tasks with the same two people; tests/test_pairing_rules.py turns them on. It asks no device
    details (D-147) unless given, so a recording goes to QC without them; tests/test_devices.py
    asks them (a project made through the API asks all five, as a real one does). It needs no
    bank details or UPI ID (D-176) unless asked for; tests/test_participant_payment.py asks (a
    project made through the API needs them, as a real one does). A QC pass approves the task
    (sqc_percent 0) unless a share for the SQC check is given (D-178), so no test depends on
    the random pick. Its signed consent form has one page, so a single photo is the whole form,
    unless more are given (D-196; a project made through the API has two, the client's). Its tasks
    may put the speakers either way round, and QC decides at once, unless asked (D-206:
    tests/test_speaker_order.py and tests/test_qc_min_time.py ask; a project made through the API
    has both, the client's)."""
    from app.modules.projects.models import Project

    project = Project(
        code=code,
        name=f"Project {code}",
        status=status,
        allows_telephony=True,
        allows_face_to_face=True,
        max_conversations_per_speaker=max_conversations_per_speaker,
        max_speaking_minutes_per_speaker=max_speaking_minutes_per_speaker,
        unique_pairs=unique_pairs,
        device_fields=list(device_fields),
        payment_details_required=payment_details_required,
        sqc_percent=sqc_percent,
        consent_form_pages=consent_form_pages,
        speakers_in_id_order=speakers_in_id_order,
        qc_takes_recording_length=qc_takes_recording_length,
    )
    db.add(project)
    db.commit()
    return project


def read_outbox(outbox: Path) -> list[str]:
    """Decoded messages as a mail client would show them: headers plus plain-text body."""
    from email import message_from_bytes, policy

    if not outbox.exists():
        return []
    messages = []
    for path in sorted(outbox.glob("*.eml"), key=lambda p: p.stat().st_mtime):
        msg = message_from_bytes(path.read_bytes(), policy=policy.default)
        headers = "".join(f"{k}: {v}\n" for k, v in msg.items())
        messages.append(headers + "\n" + msg.get_content())
    return messages


def link_token(email_text: str) -> str:
    import re as _re

    match = _re.search(r"reset-password\?token=([A-Za-z0-9_-]+)", email_text)
    assert match, "no password link in email"
    return match.group(1)


# ---------------------------------------------------------------- Phase 3: participants and tasks


def email_for(label: str) -> str:
    """A participant's email for tests (D-128: every participant has one)."""
    name = "".join(c for c in label.lower() if c.isalnum()) or "p"
    return f"{name}.{uuid.uuid4().hex[:8]}@example.org"


def agree(api: Api, project_id: Any, participant_id: Any) -> None:
    """The participant agrees to the project's consent form, as their personal page records it
    (D-129: tasks are made only for people who agreed), written straight into the database."""
    from app.modules.participants.models import ConsentRecord
    from app.modules.projects.models import Project

    with api.client.app.state.session_factory() as db:  # type: ignore[attr-defined]
        project = db.get(Project, uuid.UUID(str(project_id)))
        db.add(
            ConsentRecord(
                participant_id=uuid.UUID(str(participant_id)),
                project_id=project.id,
                task_id=None,
                status="GIVEN",
                method="DIGITAL",
                policy_version=project.consent_policy_version,
                captured_by=None,
                note="Agreed in a test",
                form_text=project.consent_text,
            )
        )
        db.commit()


# Complete speaker details (D-143): a task is made only for people who have them all.
SPEAKER_DETAILS: dict[str, Any] = {
    "age": 34,
    "gender": "FEMALE",
    "current_state": "Goa",
    "current_district": "North Goa",
    "current_pincode": "403001",
    "native_state": "Goa",
    "district": "North Goa",
    "native_pincode": "403601",
    "native_language": "Konkani",
    "education": "BACHELORS",
    "education_medium": "ENGLISH",
    "recording_state": "Goa",
    "recording_district": "North Goa",
    "recording_pincode": "403001",
}


def make_participant(
    api: Api,
    project_id: Any,
    label: str,
    phone: str | None = None,
    lang: str = "hi",
    *,
    agreed: bool = True,
    speaker: dict[str, Any] | None = None,
    payment: dict[str, Any] | None = None,
) -> Any:
    """A new participant of the project who, unless `agreed` is False, agreed to its consent
    form, with complete speaker details unless `speaker` gives others (D-143), and the bank
    details or UPI ID in `payment` (D-176)."""
    body: dict[str, Any] = {
        "display_label": label,
        "language_code": lang,
        "email": email_for(label),
        **(SPEAKER_DETAILS if speaker is None else speaker),
        **(payment or {}),
    }
    if phone:
        body["phone"] = phone
    response = api.post(f"/api/v1/projects/{project_id}/participants", json=body)
    assert response.status_code == 201, response.text
    if agreed:
        agree(api, project_id, response.json()["id"])
    return response.json()


def set_status(db: Any, task_id: Any, status: str, held_from: str | None = None) -> None:
    """Test-only shortcut to put a task in a given state."""
    from sqlalchemy import update as _update

    from app.modules.tasks.models import Task

    db.execute(_update(Task).where(Task.id == task_id).values(status=status, held_from=held_from))
    db.commit()


def recorded_task(
    db: Any,
    project_id: Any,
    a_id: Any,
    b_id: Any,
    minutes: float,
    status: str = "APPROVED",
    mode: str = "FACE_TO_FACE",
) -> Any:
    """Test-only: a task of A and B in `status` with one finished recording `minutes` long (its
    delivery file), as speaking time counts it (D-213). Returns the task's id."""
    from datetime import UTC, datetime

    from sqlalchemy import select as _select

    from app.modules.auth.models import User
    from app.modules.recordings.models import AudioAsset, Recording
    from app.modules.tasks.models import Task

    by = db.scalars(_select(User.id).limit(1)).one()
    task = Task(
        task_code=f"T{9_000_000 + uuid.uuid4().int % 1_000_000}",
        project_id=project_id,
        recording_mode=mode,
        status=status,
        participant_a_id=a_id,
        participant_b_id=b_id,
    )
    db.add(task)
    db.flush()
    rec = Recording(
        task_id=task.id,
        mode=mode,
        state="READY",
        created_by=by,
        native_sample_rate=16000,
        channel_count=1,
        channel_handling="mono",
        started_at=datetime.now(UTC),
    )
    db.add(rec)
    db.flush()
    ms = round(minutes * 60_000)
    db.add(
        AudioAsset(
            recording_id=rec.id,
            project_id=project_id,
            kind="FTF_DERIVED_PCM" if mode == "FACE_TO_FACE" else "TELEPHONY_DERIVED_PCM",
            version=1,
            storage_key=f"test/{task.id}.wav",
            file_extension="wav",
            container="wav",
            codec="pcm_s16le",
            sample_format="int",
            sample_rate=16000,
            bit_depth=16,
            channels=1,
            duration_ms=ms,
            size_bytes=ms * 32,
            sha256=uuid.uuid4().hex * 2,
            clip_count=0,
            clip_pct=0.0,
            silence_pct=0.0,
        )
    )
    db.commit()
    return task.id


def drop_email(db: Any, participant_id: Any) -> None:
    """A participant saved before every participant needed an email (D-128)."""
    from sqlalchemy import update as _update

    from app.modules.participants.models import Participant

    db.execute(_update(Participant).where(Participant.id == participant_id).values(email_enc=None))
    db.commit()
