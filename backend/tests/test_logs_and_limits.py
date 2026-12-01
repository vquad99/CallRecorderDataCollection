"""The worker keeps the app's logs, and the site stays up without Redis (D-167).

Requirements: FND-004, SEC-005

Found by the Forward Deployed Engineer playbooks' observability and NFR passes (2026-12-01):
Celery replaced the app's JSON log handler when a worker started, and with it the redaction of
secrets and of the database's DETAIL lines; and every request failed while Redis did not answer,
because the rate limiter had no fallback.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from app.core import ratelimit
from tests.test_config import VALID

BACKEND = Path(__file__).resolve().parents[1]


def test_the_worker_keeps_the_apps_json_logs_and_their_redaction() -> None:
    """Started in a process of its own, as Celery starts a worker's logging."""
    code = (
        "import logging\n"
        "import app.worker as worker\n"
        "worker.celery_app.log.setup_logging_subsystem(loglevel='INFO')\n"
        "print(','.join(type(h.formatter).__name__ for h in logging.getLogger().handlers))\n"
    )
    env = {**os.environ, **VALID, "REDIS_URL": "redis://127.0.0.1:1/0"}
    done = subprocess.run(  # noqa: S603 (this interpreter, a fixed script)
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().splitlines()[-1] == "JsonFormatter"


def test_the_site_stays_up_when_redis_does_not_answer() -> None:
    limiter = ratelimit.RedisLimiter("redis://127.0.0.1:1/0")  # nothing listens there
    assert limiter.hit("someone", 2) is None  # counted in this process, not an error
    started = time.monotonic()
    assert limiter.hit("someone", 2) is None
    assert limiter.hit("someone", 2) is not None, "the limit still holds"
    assert time.monotonic() - started < 1, "Redis is not asked again until the retry time"
