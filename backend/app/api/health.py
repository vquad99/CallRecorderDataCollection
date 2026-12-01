"""Liveness and readiness checks (FND-007). Not under /api/v1: load balancers call them."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import redis
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.modules.operations import service as operations

logger = logging.getLogger("app.health")

router = APIRouter(prefix="/health", tags=["health"])

# The self-check runs with every sweep (each web process, every RECOVERY_INTERVAL_SECONDS). No look
# for this long, and nothing watches the platform: not ready (D-167).
SELF_CHECK_STALE = timedelta(minutes=5)
# Answers that keep the service ready.
READY_STATES = ("ok", "not_configured", "starting")


@router.get("/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


def _check_database(engine: Engine) -> str:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("readiness_database_failed", extra={"error_type": type(exc).__name__})
        return "error"
    return "ok"


def _check_redis(settings: Settings) -> str:
    if settings.redis_url is None:
        return "not_configured"
    client = redis.Redis.from_url(
        settings.redis_url.get_secret_value(), socket_connect_timeout=2, socket_timeout=2
    )
    try:
        client.ping()
    except redis.RedisError as exc:
        logger.warning("readiness_redis_failed", extra={"error_type": type(exc).__name__})
        return "error"
    finally:
        client.close()
    return "ok"


def _check_storage(storage: Any) -> str:
    if storage is None:
        return "not_configured"
    try:
        storage.ping()
    except Exception as exc:  # noqa: BLE001 - any failure means "not reachable"
        logger.warning("readiness_storage_failed", extra={"error_type": type(exc).__name__})
        return "error"
    return "ok"


def _check_self_check(app: Any, database: str) -> str:
    """Whether the self-check still looks. "starting" until this process has had its first look:
    a process just started has not run one yet (CI and container checks call this at once).
    After that the last look of any process counts (a database row), or this process's own when
    the database does not answer. "not_configured": this process does not sweep (no storage, or
    RECOVERY_INTERVAL_SECONDS=0, start-up only)."""
    settings: Settings = app.state.settings
    if app.state.storage is None or settings.recovery_interval_seconds == 0:
        return "not_configured"
    mine: datetime | None = getattr(app.state, "operations_checked_at", None)
    if mine is None:
        return "starting"
    last = mine
    if database == "ok":
        try:
            with app.state.session_factory() as db:
                last = operations.last_checked(db) or mine
        except SQLAlchemyError as exc:
            logger.warning("readiness_self_check_failed", extra={"error_type": type(exc).__name__})
    # A sweep slower than every 100 seconds gets three of its own intervals.
    limit = max(SELF_CHECK_STALE, timedelta(seconds=3 * settings.recovery_interval_seconds))
    return "ok" if datetime.now(UTC) - last <= limit else "stale"


def readiness(app: Any) -> tuple[dict[str, Any], bool]:
    """The component checks, shared by /health/ready and the Super Admin's status page."""
    settings: Settings = app.state.settings
    checks: dict[str, Any] = {
        "database": _check_database(app.state.engine),
        "redis": _check_redis(settings),
        "storage": _check_storage(app.state.storage),
    }
    checks["self_check"] = _check_self_check(app, checks["database"])
    is_ready = all(value in READY_STATES for value in checks.values())
    return {"status": "ready" if is_ready else "not_ready", "checks": checks}, is_ready


@router.get("/ready")
def ready(request: Request) -> JSONResponse:
    body, is_ready = readiness(request.app)
    return JSONResponse(body, status_code=200 if is_ready else 503)
