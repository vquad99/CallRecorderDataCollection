"""The platform checks itself and tells the people who run it (OPS-006, D-109).

With every recovery sweep (each web process, every RECOVERY_INTERVAL_SECONDS) the platform looks
for things that need a person:

- STORAGE_UNREACHABLE, REDIS_UNREACHABLE: a part it depends on does not answer;
- RECORDINGS_FAILED: recordings whose processing failed in the last day;
- RECORDINGS_STUCK: uploads waiting for processing far longer than recovery should allow;
- CALLS_NEED_PERSON: phone calls whose recording a person must pick or fetch again;
- CALLS_WAITING, EXPORTS_WAITING: work nothing has taken up (the worker is not running);
- EXPORTS_FAILED: exports that failed in the last day;
- ENCRYPTION_KEY_WRONG, SECRET_KEY_CHANGED: this copy's keys do not fit the data it holds (after a
  move to another server or a restore, D-169).
- ALERT_EMAIL_UNSET: in production, nobody is set to receive these emails;
- BUCKET_SETTINGS_WRONG, BUCKET_SETTINGS_UNREADABLE: on AWS S3, the recordings bucket's public
  access, HTTPS, encryption, versioning, ACL or lifecycle settings are not as they must be, or the
  server's role may not read them (D-189; core/bucket_check.py).

What it finds is kept in `operation_alerts` and shown on the Super Admin's System status page.
When ALERT_EMAIL is set, one email names everything that is wrong: when something new appears,
when there is more of something already told (at most once an hour), then again every
ALERT_REPEAT_HOURS while anything is still wrong, and once more when all is clear. Several web
processes run the sweep; a database lock lets one of them do this at a time, and the one that does
notes the time (`last_checked`): the System status page shows it, and /health/ready is not ready
when it is old (D-167).
"""

from __future__ import annotations

import hmac
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.bucket_check import READ_ACTIONS, Finding
from app.core.config import Settings
from app.core.email import EmailSender, OutgoingEmail
from app.modules.audit.models import AuditLog
from app.modules.auth.security import FieldCipher
from app.modules.exports.models import ExportJob
from app.modules.operations.models import OperationAlert
from app.modules.participants.models import Participant
from app.modules.participants.service import phone_hash
from app.modules.recordings.models import Recording
from app.modules.settings.models import SystemSetting
from app.modules.telephony.models import Call

logger = logging.getLogger("app.operations")

LOCK_KEY = 0x0CC9A1E7  # one process reviews at a time (pg_try_advisory_xact_lock)
STUCK_FACTOR = 4  # times PROCESSING_STALE_MINUTES before waiting uploads count as stuck
# More of a problem already told is emailed again, but not more often than this: a count that
# rises every minute (DUPLICATE_PROBING, a worker failing every upload) is one email an hour.
MORE_EVERY = timedelta(hours=1)
# When the self-check last looked (a system_settings row; not a setting anyone edits).
CHECKED_KEY = "operations.checked_at"


@dataclass(frozen=True)
class Problem:
    code: str
    count: int
    summary: str


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


# Refused duplicates from other projects in a day before the people who run the platform hear.
DUPLICATE_PROBES_ALERT = 20
# How many stored phone numbers the key check reads (the newest ones).
KEY_CHECK_ROWS = 5


def _keys_problem(db: Session, settings: Settings) -> Problem | None:
    """Do this copy's keys fit the data it holds (D-169)? After a move to another server or a
    restore, a different DATA_ENCRYPTION_KEY leaves stored numbers unreadable, and a different
    SECRET_KEY is silent: every stored phone fingerprint stops matching, so a number already
    registered would be accepted a second time. Reads the newest few stored numbers and reports
    only when none of them fits: a changed key breaks them all."""
    stored = db.execute(
        select(Participant.phone_e164_enc, Participant.phone_hash)
        .where(Participant.phone_e164_enc.is_not(None), Participant.phone_hash.is_not(None))
        .order_by(Participant.created_at.desc())
        .limit(KEY_CHECK_ROWS)
    ).all()
    if not stored:
        return None
    cipher = FieldCipher(settings.data_encryption_key.get_secret_value())
    readable = fitting = 0
    for encrypted, fingerprint in stored:
        if encrypted is None or fingerprint is None:  # the query leaves these out
            continue
        try:
            phone = cipher.decrypt(encrypted)
        except ValueError:
            continue
        readable += 1
        fitting += hmac.compare_digest(phone_hash(settings, phone), fingerprint)
    if readable == 0:
        return Problem(
            "ENCRYPTION_KEY_WRONG",
            1,
            "Stored phone numbers cannot be read: DATA_ENCRYPTION_KEY is not the key they were "
            "stored with. Set the key this data came with.",
        )
    if fitting == 0:
        return Problem(
            "SECRET_KEY_CHANGED",
            1,
            "SECRET_KEY is not the one this data was made with: a phone number already "
            "registered is no longer recognised as a duplicate. Set the SECRET_KEY the data "
            "came with.",
        )
    return None


def _bucket_problems(findings: list[Finding] | None) -> list[Problem]:
    """The recordings bucket's settings as last read (D-189); None: not on AWS, or not read yet."""
    wrong = [f for f in findings or [] if not f.unreadable]
    unreadable = [f for f in findings or [] if f.unreadable]
    problems: list[Problem] = []
    if wrong:
        problems.append(
            Problem(
                "BUCKET_SETTINGS_WRONG",
                len(wrong),
                "The recordings bucket is not set as it must be: "
                + "; ".join(str(f) for f in wrong)
                + ". Fix it in the S3 console (docs/DEPLOYMENT_AWS.md 4.1).",
            )
        )
    if unreadable:
        settings_named = sorted({f.setting for f in unreadable})
        problems.append(
            Problem(
                "BUCKET_SETTINGS_UNREADABLE",
                len(unreadable),
                "The server cannot read the recordings bucket's "
                + ", ".join(settings_named)
                + ", so nothing checks them. Give the server's role these read rights on the "
                "bucket: " + ", ".join(READ_ACTIONS) + " (docs/DEPLOYMENT_AWS.md 4.1).",
            )
        )
    return problems


def find_problems(db: Session, settings: Settings, checks: dict[str, Any]) -> list[Problem]:
    """What needs a person now. `checks` are the component checks of /health/ready."""
    problems: list[Problem] = []
    # The emergency switch of OPERATIONS_RUNBOOK.md section 3 (two-step sign-in broken for
    # everyone): allowed, so the site can start, but never forgotten (D-166).
    if settings.app_env == "production" and not settings.admin_mfa_required:
        problems.append(
            Problem(
                "ADMIN_TWO_STEP_OFF",
                1,
                "Two-step sign-in for admins is switched off (REQUIRE_ADMIN_MFA=false). "
                "Switch it back on as soon as the problem that needed it is fixed.",
            )
        )
    # Without ALERT_EMAIL nobody is emailed about anything below; it stays optional so the site
    # can start, but it is never silently missing (security audit 2026-12-08).
    if settings.app_env == "production" and not (settings.alert_email or "").strip():
        problems.append(
            Problem(
                "ALERT_EMAIL_UNSET",
                1,
                "Nobody is emailed when something here goes wrong: ALERT_EMAIL is not set. Set it "
                "to the people who run the platform (comma-separated) and restart.",
            )
        )
    keys = _keys_problem(db, settings)
    if keys is not None:
        problems.append(keys)
    if checks.get("storage") == "error":
        problems.append(
            Problem(
                "STORAGE_UNREACHABLE",
                1,
                "File storage does not answer: nothing can be stored or played.",
            )
        )
    problems.extend(_bucket_problems(checks.get("bucket_settings")))
    if checks.get("redis") == "error":
        problems.append(
            Problem(
                "REDIS_UNREACHABLE",
                1,
                "The work queue (Redis) does not answer: recordings wait to be processed.",
            )
        )
    now = datetime.now(UTC)
    # In the last day only, like failed exports: a FAILED recording stays FAILED (the moderator
    # records again), so counting them all would keep this on for ever (D-167). updated_at is
    # when processing last failed.
    failed = int(
        db.scalar(
            select(func.count())
            .select_from(Recording)
            .where(Recording.state == "FAILED", Recording.updated_at >= now - timedelta(days=1))
        )
        or 0
    )
    if failed:
        problems.append(
            Problem(
                "RECORDINGS_FAILED",
                failed,
                f"{_plural(failed, 'recording', 'recordings')} could not be processed in the "
                "last 24 hours.",
            )
        )
    waiting_since = now - timedelta(minutes=settings.processing_stale_minutes * STUCK_FACTOR)
    stuck = int(
        db.scalar(
            select(func.count())
            .select_from(Recording)
            .where(
                Recording.state.in_(("UPLOADED", "PROCESSING")),
                Recording.updated_at < waiting_since,
            )
        )
        or 0
    )
    if stuck:
        problems.append(
            Problem(
                "RECORDINGS_STUCK",
                stuck,
                f"{_plural(stuck, 'recording has', 'recordings have')} waited for processing "
                f"for over {settings.processing_stale_minutes * STUCK_FACTOR} minutes.",
            )
        )
    calls = int(
        db.scalar(
            select(func.count())
            .select_from(Call)
            .where(Call.state.in_(("NEEDS_MATCH", "FETCH_FAILED")))
        )
        or 0
    )
    if calls:
        problems.append(
            Problem(
                "CALLS_NEED_PERSON",
                calls,
                f"{_plural(calls, 'phone call waits', 'phone calls wait')} for a person to pick "
                "or fetch the recording.",
            )
        )
    # Work nothing takes up (D-167): the sweep sends a call due for a look every minute and a
    # worker claims it at once (its next look moves on by the lease), so one due for longer than
    # PROCESSING_STALE_MINUTES (after which the code treats a recording's processing as abandoned
    # by a stopped process) means nothing is fetching recordings.
    fetch_minutes = settings.processing_stale_minutes
    unfetched = int(
        db.scalar(
            select(func.count())
            .select_from(Call)
            .where(
                Call.state == "WAITING_FOR_RECORDING",
                Call.next_fetch_at < now - timedelta(minutes=fetch_minutes),
            )
        )
        or 0
    )
    if unfetched:
        problems.append(
            Problem(
                "CALLS_WAITING",
                unfetched,
                f"The recordings of {_plural(unfetched, 'closed phone call', 'closed phone calls')}"
                f" have been due to be fetched for over {fetch_minutes} minutes: nothing is "
                "fetching them.",
            )
        )
    # An export still not ready EXPORT_STALE_MINUTES after it was asked for: a try that says
    # nothing for that long counts as stopped (exports/jobs.py sweep), and one that waits is sent
    # to a worker again every EXPORT_REQUEUE_SECONDS, so it found no worker or it stopped.
    export_minutes = settings.export_stale_minutes
    unmade = int(
        db.scalar(
            select(func.count())
            .select_from(ExportJob)
            .where(
                ExportJob.state.in_(("QUEUED", "RUNNING")),
                ExportJob.created_at < now - timedelta(minutes=export_minutes),
            )
        )
        or 0
    )
    if unmade:
        problems.append(
            Problem(
                "EXPORTS_WAITING",
                unmade,
                f"{_plural(unmade, 'export', 'exports')} asked for over {export_minutes} minutes"
                f" ago {'is' if unmade == 1 else 'are'} not ready yet.",
            )
        )
    exports = int(
        db.scalar(
            select(func.count())
            .select_from(ExportJob)
            .where(ExportJob.state == "FAILED", ExportJob.finished_at >= now - timedelta(days=1))
        )
        or 0
    )
    if exports:
        problems.append(
            Problem(
                "EXPORTS_FAILED",
                exports,
                f"{_plural(exports, 'export', 'exports')} failed in the last 24 hours.",
            )
        )
    # Phone numbers that matched people in projects the person adding them cannot see (D-160).
    probes = int(
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.action == "participant.duplicate_refused",
                AuditLog.created_at >= now - timedelta(days=1),
            )
        )
        or 0
    )
    if probes >= DUPLICATE_PROBES_ALERT:
        problems.append(
            Problem(
                "DUPLICATE_PROBING",
                probes,
                f"{probes} phone numbers added in the last 24 hours belong to people in other "
                "projects: someone may be testing numbers. The audit log names who "
                "(participant.duplicate_refused).",
            )
        )
    return problems


def recipients(settings: Settings) -> list[str]:
    return [a.strip() for a in (settings.alert_email or "").split(",") if a.strip()]


def active(db: Session) -> list[OperationAlert]:
    return list(
        db.scalars(
            select(OperationAlert)
            .where(OperationAlert.active.is_(True))
            .order_by(OperationAlert.first_seen_at)
        )
    )


def last_checked(db: Session) -> datetime | None:
    """When the self-check last looked (any web process), or None before its first look."""
    value = db.scalar(select(SystemSetting.value_text).where(SystemSetting.key == CHECKED_KEY))
    return datetime.fromisoformat(value) if value else None


def _note_checked(db: Session, now: datetime) -> None:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == CHECKED_KEY))
    if row is None:
        row = SystemSetting(key=CHECKED_KEY, value_type="text")
        db.add(row)
    row.value_text = now.isoformat()


def review(
    db: Session, settings: Settings, sender: EmailSender, problems: list[Problem]
) -> str | None:
    """Records what was found and emails when there is something new to say. Returns what was
    sent: "problems", "all_clear" or None (also None when another process is at it)."""
    if not db.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY}).scalar():
        db.rollback()
        return None
    now = datetime.now(UTC)
    _note_checked(db, now)
    rows = {r.code: r for r in db.scalars(select(OperationAlert))}
    was_active = [r for r in rows.values() if r.active]
    found = {p.code: p for p in problems}
    new: list[str] = []
    for code, problem in found.items():
        row = rows.get(code)
        if row is None:
            row = OperationAlert(code=code, first_seen_at=now, last_seen_at=now, emailed_count=0)
            db.add(row)
            rows[code] = row
        if not row.active:
            row.active = True
            row.first_seen_at = now
            row.resolved_at = None
            row.last_emailed_at = None
            row.emailed_count = 0
            new.append(code)
        row.count = problem.count
        # Fewer than told: when it rises again, that is news again (D-167).
        row.emailed_count = min(row.emailed_count, problem.count)
        row.summary = problem.summary
        row.last_seen_at = now
    for row in was_active:
        if row.code not in found:
            row.active = False
            row.resolved_at = now
    still = [rows[code] for code in found]
    to = recipients(settings)
    told = [r.last_emailed_at for r in still if r.last_emailed_at is not None]
    if not still:
        due = False
    elif new or len(told) < len(still):
        due = True  # something nobody has been told about yet (or the last try was not sent)
    else:
        since = now - max(told)
        more = any(r.count > r.emailed_count for r in still)
        due = since >= timedelta(hours=settings.alert_repeat_hours) or (
            more and since >= MORE_EVERY
        )
    sent: str | None = None
    if to and due:
        if _send(sender, to, _problems_email(settings, still)):
            for row in still:
                row.last_emailed_at = now
                row.emailed_count = row.count
            sent = "problems"
    elif to and not still and any(r.last_emailed_at for r in was_active):
        _send(sender, to, _clear_email(settings, was_active))
        sent = "all_clear"
    db.commit()
    if new:
        logger.warning("operation_alerts_new", extra={"codes": new})
    return sent


def send_test(settings: Settings, sender: EmailSender, to: list[str]) -> int:
    """One test message through the same sender and to the same addresses as the alerts
    (`python -m app.cli alert-test`, D-167). Returns how many addresses it was sent to."""
    body = "\n".join(
        [
            "This is a test. The platform sends its alerts to this address the same way.",
            "",
            f"System status: {settings.public_app_url.rstrip('/')}/status",
            "What each alert means and what to do: docs/OPERATIONS_RUNBOOK.md, section 4.",
        ]
    )
    done = _send(sender, to, ("[Conversation Collection] Test alert", body))
    logger.info("operation_alert_test", extra={"sent": done, "recipients": len(to)})
    return done


# A report from the server's jobs is cut to this much: a summary; the journal has the rest.
SERVER_REPORT_LINES = 50
SERVER_REPORT_LINE_CHARS = 300


def send_server_report(
    settings: Settings, sender: EmailSender, to: list[str], subject: str, lines: list[str]
) -> int:
    """A report from the server's own jobs (deploys, backups, the file check, the restore test;
    `python -m app.cli alert-send`, D-204), through the same sender and to the same addresses as
    the alerts. Returns how many addresses it was sent to."""
    subject = " ".join(subject.split())[:120] or "Report from the server"
    kept = [line[:SERVER_REPORT_LINE_CHARS] for line in lines[:SERVER_REPORT_LINES]]
    if len(lines) > SERVER_REPORT_LINES:
        kept.append(f"... and {len(lines) - SERVER_REPORT_LINES} more lines")
    body = "\n".join(
        [
            "The server reported:",
            "",
            *kept,
            "",
            f"System status: {settings.public_app_url.rstrip('/')}/status",
            "What each line means and what to do: docs/DEPLOYMENT_AWS.md, section 10.",
        ]
    )
    done = _send(sender, to, (f"[Conversation Collection] {subject}", body))
    logger.info("operation_server_report", extra={"sent": done, "recipients": len(to)})
    return done


def _problems_email(settings: Settings, rows: list[OperationAlert]) -> tuple[str, str]:
    lines = [f"- {r.summary} (since {r.first_seen_at:%Y-%m-%d %H:%M} UTC)" for r in rows]
    subject = (
        f"[Conversation Collection] {_plural(len(rows), 'thing needs', 'things need')} attention"
    )
    body = "\n".join(
        [
            "The platform checked itself and found:",
            "",
            *lines,
            "",
            f"System status: {settings.public_app_url.rstrip('/')}/status",
            "What to do for each of these is in docs/OPERATIONS_RUNBOOK.md, section 4.",
            "",
            "This message comes again when there is more of something (at most once an hour),"
            f" every {settings.alert_repeat_hours} hours while anything is still wrong, and once"
            " more when all is clear.",
        ]
    )
    return subject, body


def _clear_email(settings: Settings, rows: list[OperationAlert]) -> tuple[str, str]:
    lines = [f"- {r.summary}" for r in rows]
    body = "\n".join(
        [
            "Everything the platform reported earlier is in order again:",
            "",
            *lines,
            "",
            f"System status: {settings.public_app_url.rstrip('/')}/status",
        ]
    )
    return "[Conversation Collection] All clear", body


def _send(sender: EmailSender, to: list[str], message: tuple[str, str]) -> int:
    """Sends to every address; returns how many were sent. One that cannot be sent must not
    stop the sweep: the problem stays on the status page and the email is tried again."""
    subject, body = message
    done = 0
    for address in to:
        try:
            sender.send(OutgoingEmail(to=address, subject=subject, body=body))
            done += 1
        except Exception:
            logger.exception("operation_alert_email_failed")
    return done
