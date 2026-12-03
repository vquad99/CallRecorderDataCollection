"""Central role and permission registry (ROLE-009).

This module is the single source the database is seeded from (migration 0002) and that tests compare
against. Permission checks at runtime read the database (role_permissions), never this mapping.
Scope ("own projects", "assigned items") is enforced in each service on top of the permission.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    PROJECT_ADMIN = "PROJECT_ADMIN"
    MODERATOR = "MODERATOR"
    QC_EXECUTIVE = "QC_EXECUTIVE"
    CLIENT_VIEWER = "CLIENT_VIEWER"
    # Checks a random share of the recordings QC passes, the final word on them (D-178).
    SQC = "SQC"


class Perm(StrEnum):
    SETTINGS_MANAGE = "settings.manage"
    USERS_MANAGE = "users.manage"
    AUDIT_VIEW = "audit.view"
    WEBHOOKS_VIEW = "webhooks.view"
    PROJECTS_CREATE = "projects.create"
    PROJECTS_VIEW = "projects.view"
    PROJECTS_MANAGE = "projects.manage"
    PROJECTS_MEMBERS = "projects.members"
    PARTICIPANTS_VIEW = "participants.view"
    PARTICIPANTS_MANAGE = "participants.manage"
    PARTICIPANTS_CONTACT = "participants.contact"
    PARTICIPANTS_EXPORT = "participants.export"
    # A moderator adds people of their own to a project and makes tasks from them (D-174).
    PARTICIPANTS_ADD_OWN = "participants.add_own"
    CONSENT_VIEW = "consent.view"
    TASKS_VIEW = "tasks.view"
    TASKS_ASSIGN = "tasks.assign"
    TASKS_CREATE_OWN = "tasks.create_own"
    CALLS_START = "calls.start"
    CALLS_END = "calls.end"
    RECORDINGS_CREATE = "recordings.create"
    RECORDINGS_VIEW = "recordings.view"
    RECORDINGS_DOWNLOAD = "recordings.download"
    AUDIO_QC_REVIEW = "audio_qc.review"
    # Approves or rejects a recording picked for the SQC check (D-178): the SQC only, never an
    # admin.
    SQC_REVIEW = "sqc.review"
    ASR_VIEW = "asr.view"
    ASR_MANAGE = "asr.manage"
    EXPORTS_CREATE = "exports.create"
    DASHBOARD_VIEW = "dashboard.view"
    NOTES_VIEW = "notes.view"
    ASSETS_DELETE = "assets.delete"
    PAYMENTS_MANAGE = "payments.manage"


# Mirrors docs/ARCHITECTURE.md section 5 (checked by tests/test_permissions.py). Super Admin holds
# every permission except starting calls and recording face-to-face, which belong to the assigned
# moderator only, and the SQC check, which belongs to the SQC (D-178).
ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.SUPER_ADMIN: frozenset(Perm) - {Perm.CALLS_START, Perm.RECORDINGS_CREATE, Perm.SQC_REVIEW},
    Role.PROJECT_ADMIN: frozenset(
        {
            Perm.PROJECTS_VIEW,
            Perm.PROJECTS_MANAGE,
            Perm.PROJECTS_MEMBERS,
            Perm.PARTICIPANTS_VIEW,
            Perm.PARTICIPANTS_MANAGE,
            Perm.PARTICIPANTS_CONTACT,
            Perm.CONSENT_VIEW,
            Perm.TASKS_VIEW,
            Perm.TASKS_ASSIGN,
            Perm.CALLS_END,
            Perm.RECORDINGS_VIEW,
            Perm.RECORDINGS_DOWNLOAD,
            Perm.EXPORTS_CREATE,
            Perm.DASHBOARD_VIEW,
            Perm.AUDIT_VIEW,
            Perm.NOTES_VIEW,
            Perm.ASSETS_DELETE,
            Perm.PAYMENTS_MANAGE,
        }
    ),
    Role.MODERATOR: frozenset(
        {
            Perm.PROJECTS_VIEW,
            Perm.PARTICIPANTS_VIEW,
            Perm.PARTICIPANTS_CONTACT,
            Perm.PARTICIPANTS_ADD_OWN,
            Perm.CONSENT_VIEW,
            Perm.TASKS_VIEW,
            Perm.TASKS_CREATE_OWN,
            Perm.CALLS_START,
            Perm.CALLS_END,
            Perm.RECORDINGS_CREATE,
            Perm.RECORDINGS_VIEW,
            Perm.DASHBOARD_VIEW,
            Perm.NOTES_VIEW,
        }
    ),
    Role.QC_EXECUTIVE: frozenset(
        {
            Perm.PROJECTS_VIEW,
            Perm.PARTICIPANTS_VIEW,
            Perm.TASKS_VIEW,
            Perm.RECORDINGS_VIEW,
            Perm.AUDIO_QC_REVIEW,
            Perm.DASHBOARD_VIEW,
            Perm.NOTES_VIEW,
        }
    ),
    Role.SQC: frozenset(
        {
            Perm.PROJECTS_VIEW,
            Perm.PARTICIPANTS_VIEW,
            Perm.TASKS_VIEW,
            Perm.RECORDINGS_VIEW,
            Perm.SQC_REVIEW,
            Perm.DASHBOARD_VIEW,
            Perm.NOTES_VIEW,
        }
    ),
    Role.CLIENT_VIEWER: frozenset(
        {
            Perm.PROJECTS_VIEW,
            Perm.PARTICIPANTS_VIEW,
            Perm.RECORDINGS_VIEW,
            Perm.RECORDINGS_DOWNLOAD,
            Perm.EXPORTS_CREATE,
            Perm.DASHBOARD_VIEW,
        }
    ),
}
