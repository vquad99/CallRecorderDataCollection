# Database design

Status: proposed in Phase 0; built since through migrations 0001 to 0042
(`backend/app/db/migrations/versions/`). Each later change has its own section below, with its
migration and decision. PostgreSQL + Alembic (DB-003).

## 1. Conventions (DB-002)

- Primary key `id UUID` on every table.
- `created_at`, `updated_at TIMESTAMPTZ NOT NULL` on every mutable table; all times stored in UTC,
  converted to the project/user timezone only for display and date-boundary reporting.
- Foreign keys declared; deletion behaviour stated per table (section 3). Default `RESTRICT`.
- Status columns are PostgreSQL enums or `CHECK` constraints.
- Soft deletion (`deleted_at`) only on users, projects and participants.
- Indexes on every foreign key and on real filters: `(project_id, status)`, `(assignee, status)`,
  `(created_at)`, `(recording_mode)`; added or removed from measured query plans.
- Workflow state lives here, never only in the frontend (DB-004).
- No audio or other binary blobs; object storage keys and metadata only (DB-006).

## 2. Enumerations

Kept as `CHECK` constraints; the code's tuples are the source (for example `TASK_STATUSES`,
`ASSET_KINDS`, `CALL_STATES`), and these lists follow them (checked 2026-12-01, D-167).

| Values of | Values |
|---|---|
| role codes | SUPER_ADMIN, PROJECT_ADMIN, MODERATOR, QC_EXECUTIVE, CLIENT_VIEWER, SQC (0046, D-178) (TRANSCRIBER removed by migration 0008, D-062) |
| users.status | ACTIVE, DISABLED |
| projects.status | DRAFT, ACTIVE, PAUSED, COMPLETED, ARCHIVED |
| recording mode | TELEPHONY, FACE_TO_FACE |
| tasks.status | DRAFT, ASSIGNED, IN_PROGRESS, RECORDED, AUDIO_QC, CONSENT_FIX (0036, D-146), SQC_REVIEW (0046, D-178; ADMIN_REVIEW from 0016 before, still in old history), APPROVED, REJECTED, CANCELLED, ON_HOLD. The planned transcription states were never used (D-062) and RETURNED was removed (0026, D-118) |
| consent_records.status | GIVEN, REFUSED, WITHDRAWN |
| calls.state | DIALLING, DIAL_FAILED, CANCELLED, WAITING_FOR_RECORDING, NEEDS_MATCH, FETCH_FAILED, RECORDED (D-101) |
| recordings.state | RECORDING, INTERRUPTED, UPLOADED, PROCESSING, READY, FAILED, DISCARDED |
| audio_assets.kind | PROVIDER_ORIGINAL_TRACK, PROVIDER_ORIGINAL_MIXED, TELEPHONY_FINAL_STEREO, CONSENT_RECORDING, BROWSER_ORIGINAL, FTF_DERIVED_PCM, TELEPHONY_DERIVED_PCM, TRANSCRIPT_FILE, EXPORT_PACKAGE |
| audio_qc_results.outcome | PASS, NEEDS_REVIEW, FAIL, RETURN (before D-118), SEND_BACK_CONSENT (0036, D-146) |
| export_jobs.state | QUEUED, RUNNING, READY, FAILED, EXPIRED (D-105) |
| participant_documents.kind | CONSENT_FORM, ADDRESS_PROOF (D-144) |

## 3. Tables (DB-001: spec 8 + runbook N, E4, F1, I1)

S = sensitive column (personal data or secret reference), protection noted in SECURITY.md.

| Table | Key columns | Constraints / indexes | On delete |
|---|---|---|---|
| users | email (S), display_name (S), password_hash (S), status, mfa_secret_enc (S), mfa_last_step (last accepted authenticator time step, D-050), last_login_at, deleted_at | unique lower(email) | soft delete |
| roles | code, name | unique code | restrict |
| permissions | code, description | unique code | restrict |
| role_permissions | role_id, permission_id | unique pair | cascade with role |
| sessions | user_id, token_hash (S), created_at, last_seen_at, expires_at, revoked_at, ip (S), user_agent | index (user_id), unique token_hash | cascade with user |
| password_reset_tokens | user_id, token_hash (S), expires_at, used_at | unique token_hash | cascade with user |
| projects | code, name, status, recording_modes, daily targets per mode, phone_visibility_policy, consent_policy_version, the project's rules (later sections), deleted_at | unique code; index status | soft delete |
| project_languages | project_id, language_code, dialect | unique (project_id, language_code, dialect) | cascade |
| project_memberships | user_id, project_id, added_by, may_add_participants (0047, D-183), may_create_tasks (0048, D-184) | unique (user_id, project_id) | cascade |
| user_roles | user_id, role_id | primary key (user_id, role_id) | cascade with user |
| login_attempts | email, ip, succeeded | index (email, created_at), (ip, created_at) | kept for throttling |
| project_audio_rules | project_id, mode, sample_rate, bit_depth, channels, qc thresholds (silence %, clipping %, min/max duration, leakage) | unique (project_id, mode) | cascade |
| project_transcription_guidelines | dropped by migration 0008 (D-062) | - | - |
| project_retention_rules | project_id, asset_kind, retain_days, delete_action | unique (project_id, asset_kind) | cascade |
| participants | participant_code (P + 6 digits, from `participant_code_seq`), display_label (S), phone_e164_enc (S), phone_hash (S), phone_hint (last 2 digits), payment_enc (S, D-176), language_code, dialect, notes (S), created_by, deleted_at, deleted_by, deletion_reason | unique participant_code; index phone_hash (duplicate detection) | soft delete |
| participant_project_links | participant_id, project_id | unique pair | restrict |
| consent_records | participant_id, project_id, task_id, status, method, policy_version, captured_by, note | index (participant_id, task_id) | restrict |
| tasks | task_code (T + 6 digits, from `task_code_seq`), project_id, recording_mode, status, held_from, priority, due_at, participant_a_id, participant_b_id (must differ), reason_code, created_by | index (project_id, status), (due_at), (participant_a_id), (participant_b_id) (migration 0040) | restrict |
| task_assignments | task_id, user_id, role_code, active, assigned_by, reason, assigned_at, ended_at | partial unique (task_id, role_code) where active | restrict |
| task_status_history | task_id, from_status, to_status, actor_id, reason_code, comment, at | index (task_id, at) | restrict |
| task_comments | task_id, author_id, body, internal (bool) | index (task_id) | restrict |
| task_device_details | see "Device details and reminders" below (D-147) | unique (task_id, participant_id); index participant_id | task cascade; participant, filled_by restrict |
| calls | see "Phone calls" below (D-101, D-103) | one open call per task; one call per provider session | see below |
| call_events | call_id, kind, detail, actor_id, created_at: every step of a call (see "Phone calls" below) | index (call_id, created_at) | restrict |
| recordings | task_id, mode, state (RECORDING, INTERRUPTED, UPLOADED, PROCESSING, READY, FAILED, DISCARDED), created_by, native_sample_rate, channel_count (channels captured = original file's channels), device_channel_count (browser-reported, nullable), channel_handling (server-set), echo_cancellation, noise_suppression, auto_gain_control, device_label, user_agent, chunks_received, frames_received (per channel; was samples_received until migration 0005), interrupted, interruption_reason, started_at, ended_at, failure_reason (a phone call's recording is linked from `calls.recording_id`, D-101) | index task_id; at most one open recording per task | restrict |
| recording_chunks | recording_id, seq, sha256, size_bytes, storage_key, object_deleted | unique (recording_id, seq) | restrict |
| audio_assets | recording_id, kind, parent_asset_id, storage_key, version, container, codec, sample_format, sample_rate, bit_depth, channels, duration_ms, size_bytes, sha256, peak_dbfs, clip_count, clip_pct, silence_pct, rms_dbfs, provider_codec, provider_recording_spec, effective_ms, longest_pause_ms, pauses_ms, speech_error (D-148) | unique (storage_key, version); index sha256 | retention workflow |
| asset_processing_steps | asset_id, seq, tool, tool_version, parameters, input_asset_id, output_sha256 | unique (asset_id, seq) | cascade |
| audio_qc_results, audio_qc_checks | see "Audio quality check" below (built, D-079) | index recording_id, task_id, project_id | restrict; checks cascade |
| audio_qc_drafts | see "QC checklist and the consent fix" below (D-146) | unique task_id | task cascade |
| audio_qc_starts | see "Speaker order and QC time" below (D-206) | unique (recording_id, reviewer_id); index task_id | task and recording cascade; reviewer restrict |
| audit_logs | actor_id, action, entity_type, entity_id, project_id, before_summary, after_summary, ip (S), user_agent, request_id, occurred_at | append-only: a trigger refuses UPDATE and DELETE, and the app's own role (D-160, when used) has no UPDATE, DELETE or TRUNCATE grant; index (entity_type, entity_id), (occurred_at) | never deleted inside retention |
| export_jobs | see "Export bundles" below (D-105) | see below | see below |
| operation_alerts | see "Operation alerts" below (D-109) | unique code | see below |
| participant_portal_links | see "Participant personal page" below (D-067) | see below | see below |
| participant_documents | see "Consent by upload and participant documents" below (D-144) | see below | see below |
| payment_rates | see "Payment rates" below (D-137) | see below | see below |
| system_settings | key, value_type, value_text, value_int, updated_by | unique key | restrict |

Raw provider payloads are not stored: the fields the workflow reads have their own columns (`calls`).

**Planned in Phase 0, not built** (the plan's tables, kept here so their names are not mistaken for
missing work): `provider_accounts` and `provider_webhook_events` (TxContact has no webhooks and its
settings are server settings, D-101); `call_sessions` and `call_participants` (replaced by `calls`
and `call_events`, D-101); `recording_channels` (the channels stay in the files, D-134);
`transcription_jobs`, `transcripts`, `transcript_revisions`, `transcript_segments`,
`transcription_assignments`, `transcript_qc_results` (no manual transcription, D-062; AI
transcription not built); `exports` and `export_items` (replaced by `export_jobs`, D-105).

## 4. Sensitive columns (DB-005)

| Column | Protection |
|---|---|
| users.email, users.display_name | access by `users.manage` or self |
| users.password_hash, sessions.token_hash, password_reset_tokens.token_hash | never returned by any API (AUTH-015) |
| users.mfa_secret_enc, users.telephony_password_enc, participants.phone_e164_enc, participants.email_enc, participants.payment_enc | application-level encryption, key in secret manager; `payment_enc` holds the bank details and UPI ID as one value (D-176) |
| participants.phone_hash | keyed hash for duplicate detection; not reversible |
| participants.display_label | project-scoped access |
| sessions.ip, audit_logs.ip | admin and audit access only |
| provider_accounts.credentials_ref | reference only; secrets live in the secret manager |

## 5. Storage sizing (spec 9, runbook O, CAP-005)

16 kHz x 16 bit x 1 channel = 256 000 bit/s = 32 000 byte/s = 115.2 MB per hour (decimal).

| Asset | Per hour | At 125 h/day | 30 days | 365 days |
|---|---:|---:|---:|---:|
| Face-to-face derived (mono) | 115.2 MB | 14.4 GB | 432 GB | 5.26 TB |
| Telephony final (stereo) | 230.4 MB | 28.8 GB | 864 GB | 10.51 TB |
| **Spec/runbook total** | | **43.2 GB** | **1.296 TB** | **15.77 TB** |

Not in those figures, needed by this design, sized by the retention decision (B-05):

| Extra asset | Per hour | At 125 h/day |
|---|---:|---:|
| Face-to-face browser original (32-bit float, 48 kHz, mono) | 691.2 MB | 86.4 GB |
| Telephony provider originals, two 8 kHz 16-bit mono tracks | 115.2 MB | 14.4 GB |
| Telephony provider originals, two 16 kHz 16-bit mono tracks | 230.4 MB | 28.8 GB |

Keeping full browser originals for the whole retention period roughly triples storage. Backups,
replicas and export bundles are extra.

## Audio quality check (migration 0013, D-079)

- `audio_assets.dynamic_range_db`, `audio_assets.content_fingerprint` (indexed): measured when a file
  is made; files made earlier keep them empty.
- `audio_qc_results`: recording_id, task_id, project_id, asset_id, automated, outcome (PASS,
  NEEDS_REVIEW, FAIL, RETURN), reason_code, comment, reviewer_id, the measurements at the time
  (duration_ms, silence_pct, clip_pct, peak_dbfs, rms_dbfs, dynamic_range_db),
  duplicate_of_recording_id. Indexed by recording, task and project. Rows are never changed.
- `audio_qc_checks`: result_id (cascade), position, code, state (PASS, FAIL, REVIEW, INFO,
  NOT_APPLICABLE), measured, expected, message.

## Participant personal page (migration 0009, D-067)

- `participant_portal_links`: participant_id, project_id, token_hash (unique), expires_at,
  revoked_at, last_used_at, created_by.
- `projects.consent_text`: the consent form participants answer.
- `consent_records.captured_by` may be empty: the participant's own answer (method DIGITAL).

## Phone calls (migrations 0018-0020, D-101, D-103)

Built for the flow TxContact allows; the planned `provider_accounts`, `call_sessions`,
`call_participants` and `provider_webhook_events` tables above are not created (no conference API,
no webhooks).

| Table | Key columns | Constraints / indexes | On delete |
|---|---|---|---|
| calls | task_id, project_id, provider, moderator_id, agent_id, phone_hint (last two digits only), state, dialled_at, closed_at, cancel_reason, note, checklist (JSON: item -> time ticked), provider_reference (the dialer's id for the request), provider_session_id, provider_file, candidates (JSON), fetch_attempts, next_fetch_at, failure_code, failure_detail, recording_id | check state and cancel_reason; unique (task_id) where state is DIALLING or WAITING_FOR_RECORDING (one live call per task); unique (provider, provider_session_id) where set (a provider recording belongs to one call); index next_fetch_at where waiting; index (task_id, created_at); index dialled_at | restrict |
| call_events | call_id, kind, actor_id (null = the platform), detail | check kind; index (call_id, created_at) | restrict |

`users.telephony_agent_id`: the moderator's seat at the provider (one person per seat, checked by
the service). `users.telephony_password_enc` (migration 0028, D-130): that seat's password,
encrypted; removed with the seat. `audio_assets.kind` and the retention rules gain `TELEPHONY_DERIVED_PCM` (the 16 kHz
delivery file of a phone call); the provider's file is `PROVIDER_ORIGINAL_MIXED`.

No full phone number is stored in these tables: `calls.phone_hint` holds the last two digits, and a
provider's call id or file name (which may carry the number) is masked wherever it is shown or
exported; `calls.provider_session_id`, `provider_file` and `candidates` keep the real names because
the download needs them, and no API returns them unmasked.

Migration 0020 also sets telephony audio rules from 2 channels to 1 (D-103); migration 0029 sets
those still at 1 back to 2, as TxContact records calls in stereo (D-134).

## Export bundles (migration 0021, D-105)

| Table | Key columns | Constraints / indexes | On delete |
|---|---|---|---|
| export_jobs | project_id, requested_by, content (audio / metadata / both), scope (approved / finished), table_format (csv / tsv), filters (JSON: what was chosen, and the layout, D-149), state (QUEUED, RUNNING, READY, FAILED, EXPIRED), file_name, recordings, files, missing (D-149), size_bytes, storage_key, sha256, error, attempts, claimed_at, finished_at, expires_at, downloads, last_downloaded_at | checks on state, content, scope, table_format; index (project_id, created_at); partial index on state for QUEUED / RUNNING / READY | restrict |

The bundle itself is an object in storage under `exports/{project_id}/{job_id}-{attempt}.zip`; the row keeps
its size and SHA-256. A bundle is removed from storage when it expires (`EXPORT_BUNDLE_HOURS`,
default 24) or when a person removes it; the row stays as the record of what was exported.

## Operation alerts (migration 0022, D-109; 0041, D-167)

| Table | Key columns | Constraints / indexes | On delete |
|---|---|---|---|
| operation_alerts | code (one row per kind of problem), active, count, summary, first_seen_at, last_seen_at, last_emailed_at, emailed_count (0041: the count the last email told, lowered when the count falls), resolved_at | unique code | - |

A row stays after the problem is gone (`active` false, `resolved_at` set): the record of when it
was seen. No personal data: counts and fixed sentences only. When the self-check last looked is
one `system_settings` row, key `operations.checked_at` (an ISO time in `value_text`; not shown on
the Settings page).


## Payment rates (migration 0030, D-137)

| Table | Key columns | Constraints / indexes | On delete |
|---|---|---|---|
| payment_rates | project_id, moderator_rate, participant_rate (rupees per approved minute, NUMERIC(10,2), null = no rate yet), updated_by | unique project_id; check: rates not negative | cascade with the project |

Amounts are not stored: they are worked out from the approved tasks each time (exports/minutes.py).
Every change of a rate is in the audit log (`payments.rates_changed`, before and after). The same
migration adds the permission `payments.manage` for Super Admin and Project Admin.

## QC pass as the final approval (migration 0031, D-138)

`projects.qc_final_approval` (boolean, default false): when true, a QC pass approved the task and
the admin review step was skipped. Dropped by 0046 (D-178), below.

## Speaker details and pairing rules (migration 0033, D-143)

`participants` gains the speaker details, all nullable (people saved before have none): `age`
(check 20 to 60; 1 to 120 since 0035, D-145), `gender` (check MALE, FEMALE), `current_state`, `current_district`,
`current_pincode`, `native_state`, `native_pincode`, `native_language`, `education` (check
PRIMARY ... OTHER), `education_medium` (check ENGLISH, NON_ENGLISH), `recording_state`,
`recording_district`, `recording_pincode` (checks: each PIN code is 6 digits, not starting with 0).
The native district is the existing `district`. State names are checked by the application
(`participants/speakers.py`), not the database. They are personal data: a removal clears them.

`projects.max_conversations_per_speaker` (integer, default 3, null = no limit, check at least 1)
and `projects.unique_pairs` (boolean, default true): the task rules in `tasks/pairing.py`. Nothing
new is stored per task; the counts come from the tasks that are not CANCELLED or REJECTED.
`projects.max_speaking_minutes_per_speaker` (integer, null = no limit, check at least 1; migration
0053, D-213; the application gives a new project 30): speaking time is computed from the current
recordings' final files, half each, nothing stored.

## Consent by upload and participant documents (migration 0034, D-144)

`projects.consent_mode` (text, default `ONLINE`, check `ONLINE` or `UPLOAD`): how participants give
consent in the project. Every project made before is `ONLINE`.

`participant_documents`: one row per uploaded file. `participant_id`; `project_id` (set for a
consent form, empty for an address proof - a check keeps them so); `kind` (check `CONSENT_FORM`,
`ADDRESS_PROOF`); `storage_key` (unique; the file is in the private object storage); `file_name`
(as uploaded, at most 200 characters; once the participant is removed, `address_proof` or, D-179,
`consent_form`, as an uploaded name often carries the person's name); `content_type` (check `application/pdf`, `image/jpeg`,
`image/png`, found from the file's first bytes); `size_bytes` (check above 0; the application
takes at most 10 MB); `sha256`; `uploaded_by`, `uploaded_at`; `replaced_at`, `replaced_by` (set
when a newer upload of the same kind took its place; the row stays as history); `removed_at` (set
when the file was deleted because the participant was removed: address proofs only). Two partial
unique indexes keep one current document (`replaced_at` and `removed_at` empty) per participant
and project for consent forms, and per participant for address proofs; an index on
`(participant_id, kind)` serves the history. Which documents count is decided in
`participants/consent.py` (a consent form counts as consent only while its project is `UPLOAD`).

## Project speaker rules (migration 0035, D-145)

`projects.speaker_min_age` and `projects.speaker_max_age` (integers, defaults 20 and 60; a check
keeps both from 1 to 120 and the youngest not above the oldest): the ages the project takes.
`projects.required_speaker_details` (JSONB list of speaker detail names, default all 14; a check
keeps it a list; the names are checked by the application against `participants/speakers.FIELDS`):
the details a person needs before a task. Existing projects get the defaults, so nothing changes
for them. These are the first client's numbers as defaults only: each project changes them on its
**Rules** tab, and the application holds people to them (`participants/speakers.py`).

`participants.age`: the check is now 1 to 120 (what fits any person) instead of 20 to 60; the
project's own range is enforced by the application where a project is known. Going back to 0034
puts the 20 to 60 check back as `NOT VALID`: ages saved meanwhile outside it are kept, new values
are held to it.

## QC checklist and the consent fix (migration 0036, D-146)

`projects.qc_checklist` (JSONB list, a check keeps it a list): the questions the QC Executive
answers Yes or No for each recording, each `{key, question, scope, fails_on, required}`; the
application checks the items when they are saved (`audio_qc/checklist.py`). Every existing project
gets the first client's 28 questions (Konkani, NLTM), so the column's default is that list too;
each project changes it on its **Rules** tab.

`audio_qc_results.checklist` (JSONB, empty for the automatic check and for decisions made before):
a decision's answers with the questions as they read then, each participant's answers and consent
check (with the id of the consent form on file then) and the failing answers. A result's
`outcome` may now be `SEND_BACK_CONSENT`.

`audio_qc_drafts`: task_id (unique, cascade), answers (JSONB), saved_by (empty when the platform
wrote it after a send-back). One per task: the answers not yet sent, replaced on each save,
removed by the decision.

`tasks.status` and `tasks.held_from` may be `CONSENT_FIX` ("Consent form to fix"): QC found the
audio fine but a signed consent form not; the moderator uploads a new one and sends the same
recording back to Audio QC. Going back to 0035 moves such tasks back to `AUDIO_QC` (a history
entry by the platform), drops the drafts and the answers, and puts the old outcome check back as
`NOT VALID`: decisions that sent a task back are kept.

## Device details and reminders (migration 0037, D-147)

`projects.device_fields` (JSONB list, a check keeps it a list): the device details the moderator
fills for each speaker before a task goes to QC, names from `device_make`, `device_model`,
`bluetooth_earphones`, `wired_earphones`, `loudspeaker_on` (`projects/moderation.py` checks them
when saved). Every existing project asks all five (the first client's list, Konkani, NLTM), so the
column's default is that list too; each project changes it on its **Rules** tab.

`projects.recording_reminders` (JSONB object, a check keeps it an object): `{speaker_id, topics,
avoid, face_to_face, telephony}`, what the moderator reads before recording and calling. Every
existing project gets the first client's text, which is also the column's default.

`task_device_details`: task_id (cascade), participant_id (restrict), device_make and device_model
(varchar 60, empty = not answered), bluetooth_earphones, wired_earphones, loudspeaker_on (boolean,
empty = not answered), filled_by (the user who saved a change last), filled_at; one row per task
and participant (unique), indexed by participant for "Same as last time". The call type is the
task's `recording_mode`, not stored again. Deleting a task (D-115) removes its rows; a participant
is never deleted (removal keeps the row, D-143), so their rows stay. Going back to 0036 drops the
table and the two project columns.

## Effective speech, progress settings and targets (migration 0038, D-148)

`audio_assets.effective_ms` (bigint), `longest_pause_ms` (integer) and `pauses_ms` (integer
array): the time someone speaks in the file, the longest silence inside the speech, and every such
silence of a second or longer (the shortest pause limit a project may set), in milliseconds, so a
project's limit can change without measuring the file again. Measured with the file's other levels
when it is made (`recordings/media.speech_of`: 20 ms windows, speech at -50 dBFS on any channel,
gaps under 300 ms bridged, lone sounds under 100 ms dropped); a phone call cut to its marks
(D-113) is measured on the delivered, cut file. All empty for files made before: the backfill
(`audio_qc/speech.py`, a few files per recovery sweep, or `python -m app.cli
backfill-effective-speech`) reads each final file from storage, checks its SHA-256 and fills them;
`speech_error` (varchar 200) says why a file could not be measured (gone from storage, changed,
unreadable) so it is not tried again. The partial index `ix_audio_assets_speech_missing`
(created_at, final kinds with `effective_ms` and `speech_error` empty and the file not deleted)
finds the files still to measure. The minutes helpers read `effective_ms` with the length
(`final_length_subquery`: the largest per recording, as for `duration_ms`); a value stays after
retention deletes the file.

`projects`: `pause_limit_seconds` (integer, 1 to 30 by check, default 3), `long_pauses_need_review`
(boolean, default false), `progress_counts` (`EFFECTIVE`, default, or `FULL`, by check);
`target_hours` (numeric 10,2, empty = none), `target_speakers` (default 500) and
`target_conversations` (default 600) (integers, empty = none; a check keeps the targets at least 0
and 1); `target_age_bands` (JSONB list `[{from, to, percent}]`, default the first client's four
bands), `target_gender` (JSONB object `{MALE, FEMALE}`, default 50 / 50), `target_modes` (JSONB
object `{FACE_TO_FACE, TELEPHONY}`, default 50 / 50) and `target_districts` (JSONB list `[{state,
district}]`, default empty); checks keep their JSON types. What the values may be is checked when
saved (`projects/targets.py`), not by the database: they are the client's numbers, project
settings. Every existing project gets the defaults. Going back to 0037 drops the columns and the
index.

## The client's delivery format for exports (migration 0039, D-149)

`projects`: how the project's exports are laid out and named (`projects/delivery.py`), each
`varchar` and NOT NULL: `export_layout` (`CLIENT`, default, the client's delivery format, or
`PLATFORM`, the layout of D-105; by check), `speaker_id_style` (`NUMBER`, default, the
participant code's number padded to 3 digits, or `CODE`; by check), `conversation_id_style`
(`CON_NUMBER`, default, `CON` and the task code's number, or `CODE`; by check) and
`audio_name_pattern` (varchar 100, default `{a}_{b}_{a_pin}_{b_pin}_{conversation}`; its tokens
and characters are checked when saved, not by the database). Every existing project gets the
defaults: the client's format is the owner's rule for every project.

`export_jobs.missing` (integer, default 0): in the client's format, how many values and files a
bundle does not have (the rows of its `MISSING.csv`), counted when asked for and again when made.
The layout a job was asked in is kept in its `filters` (`layout`; a job from before reads
`PLATFORM`). Going back to 0038 drops the columns.

## Task participant indexes (migration 0040, D-155)

`tasks`: indexes `ix_tasks_participant_a_id` (participant_a_id) and `ix_tasks_participant_b_id`
(participant_b_id), so a participant's tasks (`participant_a_id = X OR participant_b_id = X`) are
found through an index on each side: the pairing rules, the consent checks, a participant's
details and the New task search all ask this. Nothing else changes. Going back to 0039 drops both.

## Tasks taken back after a time (migration 0042, D-168)

`projects.task_hold_hours` (integer, 1 to 720, empty = never; check
`ck_projects_task_hold_hours_range`): a task given to a moderator and not recorded after this many
hours is taken back (its moderator's assignment ends and it is DRAFT again). No default in the
database: projects that were there stay empty, and the application gives a new project 48. Nothing
else changes; the time a moderator has had a task is the active assignment's `created_at`. Going
back to 0041 drops the column.

## Participant approval (migration 0045, D-177)

`participant_project_links.approved_at` (timestamp with time zone, default now) and `approved_by`
(user, restrict): where `projects.moderator_participants_need_approval` (boolean, default false)
is on, a person a moderator adds is linked with `approved_at` empty and waits for an admin's
approval; no task is made with them until it is stamped. Every link that was there is filled with
the migration's time, so nobody already added waits. Going back to 0044 drops the three columns.

## SQC check (migration 0046, D-178)

Role `SQC` with the permission `sqc.review` (only that role) and projects.view,
participants.view, tasks.view, recordings.view, dashboard.view, notes.view.
`projects.sqc_percent` (smallint, default 10, check 0 to 100): the share of QC passes picked at
random for the SQC check; the others are approved at the pass. It replaces
`projects.qc_final_approval`, which is dropped (every project starts at 10).
Task status ADMIN_REVIEW becomes SQC_REVIEW: tasks waiting for an admin's approval move to it,
each with a history row by the platform; `held_from` is changed the same way; old history keeps
ADMIN_REVIEW. Going back to 0045: SQC_REVIEW tasks return to ADMIN_REVIEW (with a history row),
the role, its user-role rows and the permission are removed, `qc_final_approval` comes back as
true where the share was 0, and the share is dropped.

## Who may add participants (migration 0047, D-183)

`project_memberships.may_add_participants` (boolean, default false): a moderator adds people of
their own in this project only when it is true; the project's admins set it on the Team tab.
Every membership starts false, so no moderator adds people until allowed; people added before
stay theirs. A project made from now on asks an admin's approval for the people a moderator
adds (`moderator_participants_need_approval` true when made; the column's default stays false,
so projects made before keep their choice). Going back to 0046 drops the column.

## Who may make tasks; giving people to a moderator (migration 0048, D-184)

`project_memberships.may_create_tasks` (boolean, default false): a moderator makes tasks from
their own people in this project only when it is true; the project's admins set it on the Team
tab. `participant_project_links.added_by_moderator_id` now means the person's moderator in the
project: the moderator who added them, or the one an admin gave them to (no new column).
Going back to 0047 drops `may_create_tasks`.

## No clipping (migration 0049, D-185)

`project_audio_rules.max_clipping_pct`: rules with no limit (empty) were set to 0, so a recording
with any clipped sample fails the automatic check and cannot be sent to QC; limits already set
were kept. New projects get 0 from the application. Going back changes nothing (which rules were
empty is not known after the upgrade).

## Consent form pages (migration 0050, D-196)

`projects.consent_form_pages` (smallint, default 2, check 1 to 10): the pages of a signed consent
form. Every project, existing ones too, got 2. Forms already on file stay as they are.

## Address proof pages (migration 0051, D-200)

`projects.address_proof_pages` (smallint, default 2, check 1 to 10) and
`projects.address_proof_pages_required` (smallint, default 1, check 1 to `address_proof_pages`):
the pages of an address proof and how many must be there; the camera offers to skip the rest.
Every project, existing ones too, got 2 and 1. Address proofs already on file stay as they are.

## Speaker order and QC time (migration 0052, D-206)

`projects.speakers_in_id_order` and `projects.qc_takes_recording_length` (boolean, default true):
a new task's participant A has the lower speaker ID; a QC decision waits the recording's length.
Every project, existing ones too, got both on. `audio_qc_starts` (`task_id`, `recording_id`,
`reviewer_id`, `started_at`; unique per recording and reviewer; cascades with its task and
recording): when each person deciding a task's QC first opened each recording's checklist. Going
back to 0051 drops the table and both columns.
