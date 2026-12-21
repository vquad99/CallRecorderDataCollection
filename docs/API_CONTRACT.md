# API contract

Status: planned in Phase 0; the routes are now built and this file is kept in step with the code
(each change names its decision). Not built: AI transcription (`/projects/{id}/asr`,
`/transcription-jobs`) and the conference-by-API calls named under Telephony. Every route below is
under `/api/v1` (FND-012) except health checks. Each route declares one permission (ARCHITECTURE.md section 5); responses are scoped to
the caller's projects and assignments. Exact request/response schemas are written as OpenAPI from the
code in each phase; this file lists the planned surface so the traceability table can point at it.

## Conventions

- JSON bodies; UTF-8; ISO-8601 UTC timestamps.
- Error body: `{"error": {"code": "...", "message": "...", "request_id": "..."}}`; no stack traces.
- Validation errors 422; auth 401; permission 403; not found or not visible 404; conflict 409
  (state transition, stale version); rate limit 429 with `Retry-After`. A session cookie that is
  not a live session counts as signed out (and calls that never use one, such as sign-in, the
  password links and the participant's page, always do), so a made-up cookie buys no extra
  requests (D-160).
- Days (`date_from`, `date_to`, `recorded_from`, `recorded_to`) are between 2000-01-01 and
  2100-12-31, else 422 `VALIDATION_ERROR` (D-160).
- A change the database refuses because it clashes with another (most often the same thing saved
  twice at the same moment) is 409 `CONFLICT`, never 500 (D-163). A path ending in `/` is 404,
  not redirected (D-163). A state-changing request that the browser marks as coming from another
  site (`Sec-Fetch-Site: cross-site` or `same-site`) is 403 `CSRF_FAILED` (D-163).
- State-changing requests need the CSRF header; session is an HttpOnly cookie.
- List endpoints: `page`, `page_size`, `sort`, filters as query parameters.
- External service not configured: 503 with code `NOT_CONFIGURED` (GEN-004).
- Request limits (D-052): bodies over MAX_REQUEST_BYTES (2.5 MB; audio chunks MAX_CHUNK_BYTES, 8 MB;
  a participant's document upload 10 MB, D-144) get 413 `PAYLOAD_TOO_LARGE`; a NUL character in the path, query string or a JSON body gets 422
  `VALIDATION_ERROR`. Every /api response carries `Cache-Control: no-store` and
  `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`.
- An object in a project the caller cannot see answers exactly like an object that does not exist.
- Capacity (D-059): creating, importing or re-enabling an account beyond the staff-account capacity
  setting answers 409 `CAPACITY_REACHED` (details: limit, active, adding).
- Temporary outages (D-055): 503 `STORAGE_UNAVAILABLE` or `DATABASE_UNAVAILABLE` with `Retry-After: 5`;
  clients keep their data and try again (the recorder's uploader retries every 5xx).

## Health (FND-007)

| Method | Path | Notes |
|---|---|---|
| GET | /health/live | process alive |
| GET | /health/ready | 200 `{"status":"ready","checks":{...}}` or 503 `{"status":"not_ready",...}`; checks: database, redis, storage (`ok` / `error` / `not_configured`) and `self_check`: `ok`, `stale` (no look by the self-check for over 5 minutes: 503), `starting` (this process has not had its first look yet: still ready) or `not_configured` (this process does not sweep: no storage, or `RECOVERY_INTERVAL_SECONDS=0`) (D-167) |

## Meta (built in Phase 1)

| Method | Path | Notes |
|---|---|---|
| GET | /api/v1/version | public; `{name, version, environment}` |

## Auth (AUTH-*)

| Method | Path | Permission |
|---|---|---|
| GET | /auth/csrf | public; sets the CSRF cookie |
| POST | /auth/login | public, throttled |
| POST | /auth/logout | authenticated |
| GET | /auth/me | authenticated. Carries `mfa_setup_required` (D-106), `session_idle_minutes` (D-122, D-125), and the user's own phone seat: `telephony_agent_id`, `telephony_has_password` (D-130; never the password) |
| GET | /auth/phone-seat/password | authenticated, own seat only. `{password}`: the saved password of the caller's phone seat; 404 when none is saved. Audited as `user.seat_password_shown` (D-130). `?purpose=line`: taken by the caller's page to sign the seat in to TxContact (D-133), audited as `user.phone_line_signed_in` instead |
| POST | /auth/password/forgot | public, throttled; same response whether or not the email exists |
| POST | /auth/password/reset | public, single-use token; only the newest link a person was sent works (a new link ends the earlier ones, D-160) |
| GET | /auth/sessions | authenticated (own). Only sessions that still work: not signed out, not past their absolute end, not idle longer than `SESSION_IDLE_MINUTES` (D-155) |
| DELETE | /auth/sessions/{id} | authenticated (own sessions only; an admin ends someone else's with `POST /users/{id}/sessions/revoke`) |
| POST | /auth/password/change | authenticated. New passwords (here, on reset and on an invitation): at least 12 characters, not the email address, at least 5 different characters, no run of letters, digits or keys, and not a common password or the account's own name with digits or symbols added (422 `WEAK_PASSWORD` with the reason, D-160). After a change the session goes on under a new `ccp_session` cookie and the old value stops working (D-163) |
| POST, DELETE | /auth/view-as | Super Admin only (D-100). POST `{user_id}`: this session sees the app exactly as that active user does (404 "Active user" otherwise; 422 for oneself); every change is then 403 `VIEW_AS_READ_ONLY`. DELETE: back to one's own view (also when not viewing). Both answer `/auth/me` and are audited (`auth.view_as_started`, `auth.view_as_stopped`) |
| POST | /auth/mfa/enroll, /auth/mfa/confirm, /auth/mfa/disable | authenticated |

## Users and roles (USER-*, ROLE-*)

| Method | Path | Permission |
|---|---|---|
| GET, POST | /users | `users.manage` |
| GET, PATCH | /users/{id} | `users.manage` |
| GET | /users/{id}/tasks | `users.manage`. The tasks this person had a part in, the one they touched last first (D-214): a page of `{task_id, task_code, project_id, project_code, project_name, recording_mode, status, parts, assigned_now, last_at}`. `parts`, in this order: `CREATED` (made it), `MODERATOR`, `QC_EXECUTIVE` (held it, now or before; `assigned_now` when they hold it now), `STATUS_CHANGED` (moved it on). `last_at`: the last time they made, took, left or moved it. 404 for an unknown user |
| GET | /users/{id}/tasks/export | `users.manage`. Every task of `GET /users/{id}/tasks` as a file (D-216), with the columns of `GET /tasks/export` and `their_part` (`CREATED; MODERATOR (now); STATUS_CHANGED`, `(before)` for a task they no longer hold). `?format=csv` (default; UTF-8 with BOM, safe cells, D-088) or `xlsx` (an Excel workbook, one sheet); another format is 422 `VALIDATION_ERROR`; times in `REPORT_TIMEZONE`. Named `tasks_<display name>_<YYYYMMDD>`. 404 for an unknown user. Audited as `user.tasks_exported` |
| POST | /users/{id}/disable, /users/{id}/enable | `users.manage` |
| PUT | /users/{id}/roles | `users.manage` |
| POST | /users/import/preview, /users/import/confirm | `users.manage` |
| GET | /users/export | `users.manage` |
| POST | /users/{id}/send-password-link | `users.manage` |
| POST | /users/{id}/sessions/revoke | `users.manage`. `{sessions_revoked}` counts the sessions that could still be used; a session past its absolute end is neither ended nor counted (the same for /mfa/reset, disable, password change and reset, and MFA confirm; D-155) |
| POST | /users/{id}/mfa/reset | `users.manage`. For a lost authenticator: two-step sign-in off and signed out everywhere; `{sessions_revoked}`. 409 `MFA_NOT_ENABLED`, `USE_ACCOUNT_PAGE` (one's own account). Audited as `user.mfa_reset` (D-106) |
| GET | /roles | `users.manage` |

## Settings (CAP-*)

| Method | Path | Permission |
|---|---|---|
| GET, PATCH | /settings | `settings.manage` |

## Projects (PROJ-*)

| Method | Path | Permission |
|---|---|---|
| GET | /projects | member. Newest first (D-105). `?search=` (code or name), `?status=` (one status). `?hide_archived=true` leaves archived projects out when no status is given (the Projects page, D-172); left out or false, every project comes back (the pickers on other pages) |
| POST | /projects | `projects.create`. A project records one recording type (D-153, below): exactly one of `allows_face_to_face` and `allows_telephony` |
| GET, PATCH | /projects/{id} | member / `projects.manage`. Includes `sqc_percent` (0 to 100, default 10; POST and PATCH take it, PATCH left out keeps it): the share of QC passes picked at random for the SQC check, the others approved at the pass (D-178; it replaces D-138's `qc_final_approval`). Includes `max_conversations_per_speaker` (1 to 1000, default 3, null = no limit) and `unique_pairs` (default true); `payment_details_required` (D-176: default true for a new project and every project made before; PATCH left out keeps it); `moderator_participants_need_approval` (D-177: default false; PATCH left out keeps it); POST and PATCH take them (D-143). Includes `speakers_in_id_order` (a new task's participant A has the lower speaker ID, 422 `SPEAKER_ORDER` below) and `qc_takes_recording_length` (a QC decision waits the recording's length, 409 `QC_TOO_SOON`) (D-206: true for a new project and every project made before; POST and PATCH take them, PATCH left out keeps them). Includes `consent_mode` (`ONLINE`, default, or `UPLOAD`); POST takes it, audited with the project (D-144); PATCH may send it back unchanged or leave it out (kept), another value is 409 `SET_AT_CREATION` (D-173). Includes `consent_form_pages` (D-196: 1 to 10, 2 for a new project and every project made before; POST and PATCH take it, PATCH left out keeps it). Includes `address_proof_pages` (1 to 10) and `address_proof_pages_required` (1 to 10, never more than `address_proof_pages`, else 422 `INVALID_ADDRESS_PROOF_PAGES` "The address proof has 1 page: at most 1 can be required."): 2 and 1 for a new project and every project made before (D-200); POST and PATCH take them, PATCH left out keeps them. Includes `speaker_min_age`, `speaker_max_age` (1 to 120, defaults 20 and 60) and `required_speaker_details` (default every speaker detail); POST and PATCH take them (D-145, below). Includes `qc_checklist`, the QC checklist (D-146, below; a PATCH that leaves it out keeps it). Includes `device_fields` and `recording_reminders`, what the moderator fills and reads (D-147, below; a PATCH that leaves them out keeps them). Includes the audio and progress settings and the targets (D-148, below). Includes `export_layout`, `speaker_id_style`, `conversation_id_style` and `audio_name_pattern`: how exports are laid out and named (D-149, below; a PATCH that leaves them out keeps them). D-155: includes `updated_at`. PATCH takes `expected_updated_at` (that value, a date-time with its zone; a time without a zone is 422): if someone saved the project since, it answers 409 `PROJECT_CHANGED` "Someone else saved this project after you opened it. Reload the page to see their changes, then save again." (the row is locked while the save is checked); left out, nothing is compared. The web app reads the project again just before each save and sends its page's own fields as typed, the rest as it read them, and `expected_updated_at` from that read; if the page's own fields changed since the page was opened, it sends nothing and shows the same words. An archived project's PATCH is 409 `PROJECT_ARCHIVED` "Reopen the project before editing it". `name` is kept on one line: spaces and line breaks of any kind (LF, CR, U+2028, ...) become one space; nothing but spaces is 422 `VALIDATION_ERROR`. POST: null for `max_conversations_per_speaker`, `target_speakers` or `target_conversations` is stored as no limit / no target, and `project.created` records what was stored |
| GET | /projects/{id}/progress | `projects.manage` in the project (others 403; a project the caller cannot see 404). The Progress tab (D-148, below), with `still_needed` (D-153, below) |
| GET | /projects/{id}/progress/export | `projects.manage` in the project (others 403; a project the caller cannot see 404). The Progress tab as a file, made from the same answer (D-155, below): `?format=xlsx` (default; an Excel workbook, one sheet per table) or `csv` (one long table, UTF-8 with BOM); another format is 422 `VALIDATION_ERROR`. Attachment `progress_summary_<CODE>_<YYYYMMDD>.xlsx` or `.csv` (the day in `REPORT_TIMEZONE`). Audited as `project.exported` `{content: progress_summary, format}` |
| POST | /projects/{id}/status | `projects.manage` (reopen needs reason) |
| GET, PUT | /projects/{id}/languages, /audio-rules, /retention | member / `projects.manage` (guidelines withdrawn, D-062). D-155: a PUT on an archived project is 409 `PROJECT_ARCHIVED` "Reopen the project before editing it" (like PATCH; members can still be added and removed). `project.languages_changed`, `project.audio_rules_changed` and `project.retention_changed` are written only when something changed. The audio-rules entry carries every setting of each rule, before and after, in the same form (`mode`, `sample_rate`, `bit_depth`, `channels`, `max_silence_pct`, `max_clipping_pct`, `min_duration_seconds`, `max_duration_seconds`): numbers stay numbers, percents are text (`"25.00"`), none is null. Retention: `asset_kind` is one of `BROWSER_ORIGINAL`, `FTF_DERIVED_PCM`, `PROVIDER_ORIGINAL_MIXED`, `TELEPHONY_DERIVED_PCM` (the files a recording keeps in storage), at most 4 rules; another kind is 422 `VALIDATION_ERROR`. A rule saved before for another kind still shows in GET. The rules are applied once an hour to files of closed tasks only, when `RETENTION_SWEEP_ENABLED` is on (off by default) |
| GET, PUT | /projects/{id}/asr | member / `projects.manage` (AI transcription on/off, Deepgram settings; shows Not configured without a key) |
| GET, POST, PATCH, DELETE | /projects/{id}/members | GET: `tasks.assign` in the project (Super Admin, Project Admin; 403 for others, D-112); each member carries `may_add_participants` (D-183) and `may_create_tasks` (D-184). POST/PATCH/DELETE: `projects.members`. PATCH `/members/{user_id}` `{may_add_participants?, may_create_tasks?}` (D-183, D-184; one left out stays): whether a moderator may add participants of their own / make tasks from their own people in this project; 204, audited `project.member_changed`; 404 for someone not on the team, 422 `NOT_A_MODERATOR` for someone without the Moderator role. DELETE is 409 `MEMBER_HAS_OPEN_TASKS` while work in the project still needs the person: the active moderator of a task at ASSIGNED, IN_PROGRESS, RECORDED, ON_HOLD or CONSENT_FIX, or the active QC Executive of a task that is not APPROVED, REJECTED, CANCELLED or SQC_REVIEW. Message: "<name> still has 2 open tasks in this project (T000001, T000002). Reassign them, or let them finish, before removing this person."; `details[0]`: `{open_tasks, task_codes}` (the first 5) (D-155) POST by anyone but a Super Admin: a Super Admin as the new member is 404 "User not found", as the picker never offers one (D-160), and the body carries the person's `email` as the picker found them (any case) with `user_id`; without it, or with another address, 404 "User not found": an id alone adds no one (D-163) |
| GET | /projects/{id}/member-candidates | `projects.members` (D-032) |

## Participants (PART-*)

| Method | Path | Permission |
|---|---|---|
| GET, POST | /projects/{id}/participants | `participants.manage` in the project for both (the whole list: Super Admin, Project Admin; 403 for others, D-112). D-174: or `participants.add_own` (a Moderator): GET lists only the people they added (searchable by name), POST adds a person who is theirs (`participant_project_links.added_by_moderator_id`; no scans), only where an admin of the project allowed it (`project_memberships.may_add_participants`; 403 `ADDING_NOT_ALLOWED` otherwise, D-183); GET answers `can_add` (the caller may POST here) and `can_create_task` (the caller may `POST /tasks` here: `tasks.assign`, or a moderator an admin allowed, D-184); for people who manage participants each row carries `moderator_id` and `moderator_name` (the person's moderator, D-184). `PUT .../participants/{id}/moderator` `{moderator_id}` (`participants.manage`; null: back to the admins): gives the person to a moderator of the project (`added_by_moderator_id`); 422 `NOT_PROJECT_MEMBER` / `NOT_A_MODERATOR`, 409 `PARTICIPANT_DELETED`; audited `participant.moderator_changed`; a phone number or name and email of someone not theirs is 409 `DUPLICATE_PARTICIPANT` without the code. Others see the participants of their own tasks on those tasks. POST answers the participant with `consent_email` (D-129). Rows carry the speaker details, `speaker_details_complete` and, for people with `tasks.assign`, `pairing` (D-143). POST: 409 `DUPLICATE_PARTICIPANT` "Already in this project as P000123" (`details[0].participant_code`) when a participant not removed has the same name (trimmed, any case) and the same email (any case); the same email with another name is allowed (D-155). A phone number already held by someone in a project the caller cannot see: 409 `DUPLICATE_PARTICIPANT` without the code, audited as `participant.duplicate_refused`; after 20 of those in a day the caller gets 429 `DUPLICATE_LIMIT` (Super Admins excepted), and 20 in a day platform-wide raise the `DUPLICATE_PROBING` alert. An import's preview reports only duplicates the caller can see (D-160) |
| POST | /projects/{id}/participants/link | `participants.manage` (add an existing participant by code); answers with `consent_email` (D-129) |
| GET, PATCH | /projects/{id}/participants/{pid} | `participants.view` / `participants.manage` (corrections audited) |
| | (bank details, D-176) | Create and correct take `account_holder`, `account_number`, `ifsc`, `upi_id` (all optional strings): the holder, number (9 to 18 digits, spaces allowed) and IFSC (`^[A-Z]{4}0[A-Z0-9]{6}$`, any case) together, the UPI ID (`handle@bank`) alone or with them; a wrong one is 422 `INVALID_PAYMENT_DETAILS` with `details=[{field}]`. Where the project has `payment_details_required`, neither is 422 `PAYMENT_DETAILS_REQUIRED` (on a correction too, when none is stored). On PATCH all four left out keep the stored ones; any sent replace them all. Stored encrypted (`participants.payment_enc`); the audit log says `has_payment_details` / `payment_details_changed`, never the values. Every participant row carries `has_payment_details` and `payment` `{account_holder, account_number, ifsc, upi_id, masked, upi_masked}`: whole for `participants.manage` and the person's moderator (who added them or was given them, while still a moderator, D-187), `masked` (`••••1234`, `as••••@okaxis`, holder and IFSC empty) for others who see the name, null otherwise. `upi_masked` (D-187): shown whole but a UPI ID whose handle holds 8 or more digits, which is `••••@ybl`, where the project keeps the person's phone from this caller; a form does not send these details back. Import takes the same four columns. Removing a participant removes them |
| | (approval, D-177) | Where the project has `moderator_participants_need_approval`, a person a moderator adds (POST by `participants.add_own`) waits: each participant carries `waiting_approval` (false where the project does not ask). GET takes `waiting=true` (the people who wait; none where the project does not ask). `POST /tasks` (single, bulk and file) with someone who waits is 422 `PARTICIPANT_NOT_APPROVED` "P000123 is waiting for an admin's approval" with `details=[{participant_code}]`. People added before the setting, or by an admin, never wait; turning it off lets everyone go on tasks |
| POST | /projects/{id}/participants/{pid}/approve | `participants.manage` (D-177): stamps the approval (`participant.approved` in the audit log) and answers with the participant; again, or for someone who does not wait, nothing changes; a removed person is 409 `PARTICIPANT_DELETED` |
| POST | /projects/{id}/participants/{pid}/delete | `participants.manage` (reason required; removes personal data) |
| GET | /projects/{id}/participants/{pid}/consent | `consent.view` + participant manager, or the moderator on an open task with that person (D-049); each participant row carries `consent_visible` |
| GET | /projects/{id}/participants/export | `participants.export` |
| GET | /projects/{id}/participants/export/details | `participants.manage` in the project (Super Admin, Project Admin; others 403; a project the caller cannot see 404). Every participant of the project with their details (D-216): `participant_code, name, language, dialect, age, gender, current_state, current_district, current_pincode, native_state, native_district, native_pincode, native_language, education, education_medium, recording_state, recording_district, recording_pincode, moderator, added_at, approved_at, consent, consent_at, address_proof, tasks, conversations_recorded, recorded_minutes, approved_minutes`. Never phone, email or bank details (those stay with `participants.export`). `?format=csv` (default; UTF-8 with BOM, safe cells, D-088) or `xlsx` (an Excel workbook, one sheet); another format is 422 `VALIDATION_ERROR`; times in `REPORT_TIMEZONE`. Named `participants_<CODE>_<YYYYMMDD>`. Audited as `participant.details_exported` `{format, rows}` |
| GET | /projects/{id}/participants/{pid}/documents | People who manage participants, the moderator of an open task with the person, a QC Executive who decides the QC of a task with them; 403 for others in the project (D-144) |
| POST | /projects/{id}/participants/{pid}/documents/{kind} | `kind` `consent-form` (people who manage participants, the moderator of an open task with the person; Upload projects only) or `address-proof` (people who manage participants; D-175: in Upload projects also the task's moderator, under the same rule as the consent form, without seeing it). The body is the file (D-144). D-155: a signed form is frozen while a task of the project with the person is at AUDIO_QC (409 `CONSENT_FORM_IN_QC`, for admins and that person's task moderators; anyone else 403). A moderator uploads only at their task's CONSENT_FIX, or while it is ASSIGNED, IN_PROGRESS, ON_HOLD or RECORDED and the person has no task of the project at SQC_REVIEW or APPROVED (403 otherwise); `may_upload_consent_form` and the task's `can_upload_consent_form` follow the same rule |
| POST | /projects/{id}/participants/{pid}/documents/{document_id}/url | Whoever may see that kind (D-144): a short-lived link |

## Tasks (TASK-*)

| Method | Path | Permission |
|---|---|---|
| GET, POST | /tasks | `tasks.view` / `tasks.assign` (D-174: or `tasks.create_own`, a Moderator: both participants must be their own people (added by them, or given to them by an admin, D-184), else 422 `NOT_YOUR_PARTICIPANT` "Put only your own people on your tasks: those you added or an admin gave you"; the task is assigned to them at once, ASSIGNED; a `moderator_id` other than their own is 403; D-184: only where an admin allowed them, `project_memberships.may_create_tasks`, else 403 `CREATING_NOT_ALLOWED`); GET filters: project_id, status, mode, mine, search (task or participant code, D-057), page, page_size (at most 100). D-178: an SQC (`sqc.review`) lists, in their projects, the tasks at SQC_REVIEW and those they decided, and opens them (`GET /tasks/{id}`). GET items also carry `moderator_name` (the active moderator's name or null), `participant_a_code` and `participant_b_code` (D-155). POST: both participants must have agreed to the project's consent form (D-175: not in an `UPLOAD` project, where the form is photographed when the session starts), else 422 `CONSENT_REQUIRED` naming them ("P000009 and P000010 have not agreed to this project's consent form yet.", `details[0].participants`, D-129), and be within the project's pairing rules: 422 `SPEAKER_DETAILS_MISSING`, 422 `SPEAKER_AGE_OUT_OF_RANGE` (D-145), 409 `SPEAKER_LIMIT_REACHED`, 409 `PAIR_ALREADY_USED` (D-143) |
| GET | /tasks/export | `tasks.assign` (Super Admin, Project Admin; others 403). The task list as a file (D-216): the tasks `GET /tasks` shows the caller under the same filters (`project_id`, `status`, `mode`, `search`), every page, newest first. `?format=csv` (default; UTF-8 with BOM, safe cells, D-088) or `xlsx` (an Excel workbook, one sheet); another format is 422 `VALIDATION_ERROR`; times in `REPORT_TIMEZONE`. Columns: `project_code, project_name`, the Progress report's task columns (`task_code` … `last_call_state`, unchanged), then `reason, created_by, last_change_at`. No participant names, phones or emails. Named `tasks_<YYYYMMDD>.csv` or `.xlsx`. Audited as `tasks.exported` `{format, rows, status, mode, search}` |
| GET | /tasks/{id} | `tasks.view`. Includes `consent_missing` (`["A"]`, `["B"]`, both or empty): who has not agreed to the project's consent form (D-119, D-129), and `consent_mode`; each participant carries `consent_form` and `can_upload_consent_form` (D-144). D-175, `UPLOAD` projects: `address_proof_missing` (sides with no address proof on file; empty elsewhere) and on each participant `has_address_proof` and `can_upload_address_proof`. D-182: each participant carries `can_view_details` (the caller may open `.../participants/{id}/details`: the project's admins, and the task's moderator while the task is open). At CONSENT_FIX, `consent_fix`: `{comment, by, at, participants: [{side, participant_id, participant_code, replaced}], forms_replaced, by_upload, can_send_back}`, QC's send-back for a consent form (D-146); null otherwise. `by_upload` false: the project was switched to Online since, and `replaced` means the person has agreed online (D-155). D-155 adds `project_code`, `project_name`, `ended_from` (for a REJECTED or CANCELLED task, the status it ended from: the newest history row whose `from_status` is neither null nor ON_HOLD; null otherwise) and `can_delete` (the caller holds `tasks.assign` in the project, the status is DRAFT, ASSIGNED or CANCELLED, and the task has no recording, phone call, consent record or audio-QC result), here and in every answer that returns a task. D-147: `device_fields` (the device details the project asks; empty: none), `device_details_missing` (participant codes, A first, whose asked details are missing; only while IN_PROGRESS or RECORDED, empty otherwise), D-185 `recording_clipped` (at RECORDED: the current recording failed the CLIPPING check, so Send to QC is refused; false otherwise) and `reminders` (`{speaker_id, speaker_id_words, topics, avoid, tips}`: the project's reminders for the task's mode). D-195: each participant carries `speaker_id`, their ID in the client's files ("012", or the code by `speaker_id_style`). D-196: `consent_form_pages` |
| POST | /tasks/{id}/transition | depends on target (backend/app/modules/tasks/workflow.py); body `{to, reason_code, comment}`; platform-only targets refused (D-037). AUDIO_QC -> CONSENT_FIX only by the QC decision; CONSENT_FIX -> AUDIO_QC (the task's moderator or someone who assigns tasks) is the same as `POST /tasks/{id}/consent-fix/send-to-qc`; CONSENT_FIX -> CANCELLED by someone who assigns tasks (D-146). RECORDED -> AUDIO_QC also needs every device detail the project asks for both participants: 422 DEVICE_DETAILS_MISSING, checked before CHECK_PENDING (D-147); and then a recording whose automatic check did not fail CLIPPING (more clipping than the project's `max_clipping_pct`): 422 `RECORDING_CLIPPED` "This recording is too loud in places (clipped), so it cannot go to QC. Record it again." (D-185). SQC_REVIEW -> APPROVED or REJECTED: only `sqc.review` in the project (the SQC role; D-178), checked first (403); APPROVED then needs both participants' consent as it counts now (409 `CONSENT_MISSING`, `details[0].missing`). The task row is locked (FOR NO KEY UPDATE) and read again before any check, so two changes sent at once run one after the other: the second gets 409 `INVALID_TRANSITION` or `TASK_LOCKED`, or 404 when the task was deleted meanwhile; a refused change writes nothing (D-155). APPROVED or REJECTED from SQC_REVIEW by the task's moderator or anyone who made one of its recordings: 422 `SAME_PERSON` (D-163); by the QC Executive who passed it: 422 `SAME_PERSON` "The QC Executive who passed this recording cannot also check it for SQC" (D-178) |
| GET, PUT | /tasks/{id}/device-details | `tasks.view` and the task visible (404 otherwise; client viewers 403). The device each speaker used (D-147, below). PUT: the task's moderator or someone who assigns tasks in the project (403 otherwise), while the task is IN_PROGRESS or RECORDED (409 DEVICE_DETAILS_LOCKED) |
| POST | /tasks/{id}/assign | `tasks.assign` (reason required on reassignment; DRAFT, ASSIGNED, ON_HOLD and, D-179, RECORDED, else 409 `TASK_LOCKED`); 409 `CONSENT_REQUIRED` while a participant has not agreed to the consent form (D-129; not in an `UPLOAD` project, D-175). Locks the task row like a transition. On an ON_HOLD task held from DRAFT, `held_from` becomes ASSIGNED, so Resume brings it back as Assigned (D-155) |
| POST | /tasks/{id}/unassign | `tasks.assign` in the project (D-168). Body `{reason}` (required). Takes the task back from its moderator: the assignment ends, the task is DRAFT again (history: "Taken back from the moderator: <reason>"; audit `task.moderator_unassigned`) and can be given to someone else; the moderator no longer sees it. Only from ASSIGNED or IN_PROGRESS, else 409 `TASK_LOCKED`; 409 `TASK_BUSY` while a recording of the task is unfinished or being processed, or a phone call is under way or waits for its recording. The task's detail has `can_take_back` (the caller assigns tasks and the status allows it). The platform does the same by itself for a task whose moderator has had it longer than the project's `task_hold_hours` (below): history "Taken back automatically: with <name> for more than N hours", no actor. DRAFT is never reached through `/transition` |
| POST | /tasks/{id}/comments | `tasks.view` |
| GET | /tasks/{id}/timeline | `tasks.view` (status history, assignments, comments). Status entries also carry `from_status`, `to_status`, `reason_code`, `comment` (null on other entries, D-125) |

## Storage and face-to-face recording (STOR-*, FTF-*)

| Method | Path | Permission |
|---|---|---|
| POST, GET | /tasks/{id}/recordings | POST: `recordings.create` + assigned moderator + task IN_PROGRESS + `native_sample_rate` equal to the project's face-to-face rate (422 `SAMPLE_RATE_NOT_ALLOWED`, D-123; at most 48000 Hz and 2 captured channels; a recording larger than `MAX_RECORDING_BYTES`, default 3 GB, gets 422 `TOO_LARGE`, D-124) + both participants have consent (409 `CONSENT_MISSING` with `details[0].missing`, D-119) and, in an `UPLOAD` project, an address proof (409 `ADDRESS_PROOF_MISSING` with `details[0].missing`, D-175) (503 NOT_CONFIGURED without storage); body `{native_sample_rate, channel_count (captured, 1-8), device_channel_count (browser-reported or null), echo_cancellation, noise_suppression, auto_gain_control, device_label, user_agent}`; the response's `channel_handling` is set by the server (D-048); GET: task visibility. Each recording has `current`: the task's newest finished one, the one QC checks and an export delivers (D-135). People with `tasks.assign` in the project and the task's moderator get every recording; anyone else only the current one. An unfinished recording of the task (RECORDING or INTERRUPTED) gives 409 `RECORDING_OPEN` with `details[0].recording_id`, also when two starts are sent at the same moment (never 500, D-155). While the last finished recording is still UPLOADED or PROCESSING: 409 `RECORDING_PROCESSING` (D-163) |
| PUT | /recordings/{id}/chunks/{seq} | raw float32 body of whole frames (a multiple of 4 × channel_count bytes, else 422 INVALID_CHUNK), only real numbers (NaN or infinity: 422 INVALID_AUDIO), `X-Content-SHA256` header checked; same chunk again is accepted, a different one is 409. Only the moderator who started the recording (403 otherwise, D-155). Only while the task is IN_PROGRESS, or ON_HOLD from IN_PROGRESS: else 409 `TASK_NOT_RECORDING` (D-163) |
| POST | /recordings/{id}/interrupted | the moderator who started it, or the task's current moderator (D-155); body `{reason}` |
| POST | /recordings/{id}/complete | the moderator who started it, or the task's current moderator (D-155); body `{chunk_count}`; 409 MISSING_CHUNKS lists gaps; starts processing. The task row is locked and read again: only while it is IN_PROGRESS, or ON_HOLD from IN_PROGRESS, else 409 `TASK_NOT_RECORDING`, so a recording cannot be finished after the task went on to QC or approval (D-163) |
| POST | /recordings/{id}/discard | the moderator who started it, or the task's current moderator (D-155); deletes uploaded chunks |
| GET | /recordings/{id} | task visibility; includes assets with the full validation record and `current`. Each asset also has `effective_ms`, `longest_pause_ms` (D-148; null until the file is measured), and `long_pauses` with `pause_limit_seconds`: how many pauses are longer than the project's limit (here and in `GET /tasks/{id}/recordings`). A replaced recording (not current) answers 404 for anyone but the project's managers and the task's moderator (D-135), as do its asset links, details file and consent record |
| POST | /assets/{id}/url | body `{purpose: play or download}`; play needs `recordings.view`, download `recordings.download`; signed link valid SIGNED_URL_SECONDS (300) |
| GET | /storage/usage | `dashboard.view` + `projects.manage` (D-049); files and bytes per managed project and asset kind |

## Telephony (TEL-*) - built for TxContact (D-101, D-102, D-103); not yet tested on the account

The moderator is the TxContact agent: the platform asks TxContact to ring participant A and
connect them to the moderator's seat; the moderator adds B in TxContact's own screen. There are
no provider webhooks: after the call is closed the platform looks for its recording itself.
The moderator's seat is signed in and kept Ready by their own page, at TxContact's agent
manager (a WebSocket, D-133); the API gives the page the settings and the seat password.

| Method | Path | Who | What |
|---|---|---|---|
| GET | /telephony/status | `tasks.view` | `{configured, provider, seat_login}`; "Not configured" until the TxContact logins are set. `seat_login` (D-133): how the caller's page signs their seat in, `{url, tenant_id, agent_id, extension, has_password}` with the caller's own seat (`agent_id` and `extension` null without one); null when phone calls are not configured or `TXCONTACT_SEAT_LOGIN` is off |
| GET | /tasks/{id}/calls | sees the task | The task's newest 20 calls, each with its checklist, candidates and history |
| POST | /tasks/{id}/calls | the assigned moderator (`calls.start`) | Rings A. Task must be telephony and In progress; the moderator needs an agent seat; nobody is called before both agreed to the consent form (409 `CONSENT_MISSING`) and, in an `UPLOAD` project, both have an address proof on file (409 `ADDRESS_PROOF_MISSING`, also when a call's recording starts, D-175); at most `TELEPHONY_MAX_CALLS_PER_TASK_PER_HOUR` (6) calls an hour for a task (429 `TOO_MANY_CALLS`). 201 also when TxContact refused: the call is `DIAL_FAILED` with TxContact's answer |
| POST | /calls/{id}/checklist | `calls.end`; the task's moderator or a manager | `{item, done}`: A_JOINED, B_JOINED, MODERATOR_MUTED, QUALITY_OK |
| POST | /tasks/{id}/delete | `tasks.assign` in the project | `{reason}`; 204. Only while nothing has happened on the task (409 `TASK_HAS_WORK` otherwise: cancel it instead; on a task already cancelled the message does not say so). Audited as `task.deleted` (D-115). `can_delete` on the task says beforehand (D-155) |
| POST | /calls/{id}/call-b | the task's moderator (`calls.start`) | Rings participant B into the call on the moderator's seat (D-111). 409 `A_NOT_JOINED` until A_JOINED is ticked, `CALL_STATE` when the call is not on; 429 `TOO_MANY_CALLS` after 3 rings. The call carries `b_dial_attempts`, `b_dialled_at`, `b_dial_status` (ACCEPTED, REFUSED, UNREACHABLE), `b_phone_hint` |
| POST | /calls/{id}/recording/start, /calls/{id}/recording/stop | the task's moderator | Marks where the conversation starts and stops (D-113). Start needs A_JOINED and B_JOINED (409 `CHECKLIST_INCOMPLETE`); Stop needs a start (409 `RECORDING_NOT_STARTED`). The call carries `record_started_at`, `record_stopped_at` |
| POST | /calls/{id}/close | same | Needs A_JOINED and B_JOINED ticked (409 `CHECKLIST_INCOMPLETE`) and consent Given for A and B (409 `CONSENT_MISSING`). The call waits for its recording |
| POST | /calls/{id}/cancel | same | `{reason, note}`: NO_ANSWER, WRONG_NUMBER, CALL_DROPPED, POOR_QUALITY, CONSENT_REFUSED, OTHER (note needed). Allowed at every stage before the recording is stored |
| POST | /calls/{id}/match | same | `{key}`: one of the listed candidates, when the platform could not tell which TxContact call is this one |
| POST | /calls/{id}/retry | same | Look for the recording again |
| PUT | /users/{id}/telephony-agent | `users.manage` | `{agent_id, password?}`; one seat per person; empty `agent_id` removes the seat and its password. `password` (D-130), stored encrypted: left out keeps the saved one, `""` removes it; a password without a seat is 422. Answers `{user_id, telephony_agent_id, has_password}`, never the password. `GET /users` and `/users/{id}` carry `telephony_has_password`. Audited as `user.agent_seat` without the password |
| GET | /users/{id}/telephony-agent/password | `users.manage`, Super Admin only | `{password}`: the saved seat password (D-130); 404 when none is saved. Audited as `user.seat_password_shown`. A user reads their own with `GET /auth/phone-seat/password` |
| GET | /telephony/analytics | `tasks.assign` | `?project_id&days` (1-90). Figures for the calls the caller may see: Super Admin all, Project Admin their projects. 403 for everyone else (D-104). `target_minutes_per_day`: the chosen project's telephony target, else the sum over the ACTIVE projects the caller manages (every project for a Super Admin); the same rule for every role, as on the dashboard; null for someone who manages no project (D-155). Counted by the database, whatever the number of calls in the period; `truncated` is always false (D-165) |
| GET | /calls | `tasks.view` | `?project_id&state&days&page&page_size` (max 100). `state=NEEDS_PERSON`: needs a match, failed to fetch, or left open. `days` (1-90): only the calls of the last `days` days, today included, counted in `REPORT_TIMEZONE` as on `/calls/export`, so the list and the CSV hold the same calls; left out, every call (D-159). Super Admin all, Project Admin their projects, moderators their own calls only |
| GET | /calls/export | `tasks.assign` | `?project_id&days`: the same calls as a CSV file (no phone numbers), UTF-8 with BOM, times in `REPORT_TIMEZONE` (YYYY-MM-DD HH:MM:SS), named `phone_calls_<YYYYMMDD>.csv` (the day in `REPORT_TIMEZONE`). More than 20,000 calls in the period: 422 `TOO_LARGE` "More than 20,000 calls in this period: choose a project or a shorter period" (never a file cut short). Audited as `calls.exported`. 403 for everyone else (D-104, D-155) |
| GET | /telephony/provider-traffic | `tasks.assign` | TxContact's own calls per hour of the day; `available: false` with the reason when TxContact does not answer |

Call states: `DIALLING` (on the call), `DIAL_FAILED`, `CANCELLED`, `WAITING_FOR_RECORDING`,
`NEEDS_MATCH`, `FETCH_FAILED`, `RECORDED`. A provider's call id and file name are only ever shown
masked (a run of nine or more digits is cut to its last two): they may carry the caller's number.
Times from TxContact (a candidate's `start`, a phone recording's start and end) are real times:
TxContact's clock runs ahead, and every time it reports is moved back by
`TXCONTACT_CLOCK_AHEAD_MINUTES` (D-131).

`GET /tasks/{id}/recordings` returns each recording **with its files** (`assets`), so the task page
can offer Listen and the download (D-103; the page relied on this since D-092).
`GET /recordings/{id}/metadata` has a `call` section for a phone recording: provider, call
reference, agent seat, moderator, times, note, checklist, history.
`GET /projects/{id}/export?content=progress` has two more columns: `phone_calls`, `last_call_state`.

Not built (the specification's conference-by-API design; TxContact has no such API, D-101):
`/calls/{id}/add-b`, `/moderator/join`, `/moderator/leave`, `/mute`, `/webhooks/telephony/{provider}`,
`/admin/webhook-events`.

## Audio QC (AQC-*)

| Method | Path | Permission |
|---|---|---|
Built 2026-11-10 (D-079). The QC Executive's queue is the task list (`mine=true`, status AUDIO_QC).

**QC checklist answers (D-146).** `answers` is `{conversation: {key: "yes" | "no"}, speakers: {"A": {key: ...}, "B": {key: ...}}, consent: {"A": "yes" | "no", "B": ...}}` (A and B: the task's participants). A question left out, or null, is not answered; answers to questions not in the project's checklist are dropped; `consent` counts only in an UPLOAD project (the consent check: "Consent form checked: signed, the right person, this project"). Each decision keeps them on its result as `checklist`: `items` (the questions as they read then), `consent_check`, `conversation`, `participants` (`side`, `participant_id`, `participant_code`, `answers`, `consent`, `consent_form_id`: the form on file then) and `failing` (`{key, side, answer}`), so a checklist changed later does not change answers given.

| Method | Path | Permission |
|---|---|---|
| GET | /tasks/{id}/audio-qc | `tasks.view` and the task visible. The automatic results of the task's current recording, with their checks (a replaced recording's are left out, D-155), every decision, the assigned QC Executive and what the caller may do; `sqc_percent`: the project's share of passes picked for the SQC check (0: a pass approves, D-178). |
| GET | /tasks/{id}/audio-qc/checklist | `tasks.view` and the task visible. The QC checklist of the task (D-146): `items` (the project's checklist now), `consent_check` (true in an UPLOAD project: QC checks each signed form), `consent_question`, `can_answer` (the caller decides the task's QC and it is at AUDIO_QC), `draft` (`{answers, saved_at, saved_by_name}`, only for the person who decides; null for others or when none), `min_time` (D-206: for the person who answers, where the project has `qc_takes_recording_length` and the current recording has a measured length, `{length_seconds, wait_seconds}`: its length and how long they still wait before deciding, 0 when they may; null otherwise; while the project asks it, this request records the first time that person opened that recording, kept in `audio_qc_starts`; a Super Admin viewing as them (D-100) sees the wait and records nothing) and `latest` (the newest decision with answers: `outcome`, `reason_code`, `comment`, `reviewer_name`, `decided_at` and its stored checklist below; null when none). |
| PUT | /tasks/{id}/audio-qc/draft | The person who decides the task's QC (as for the decision), while it is at AUDIO_QC. Body: `answers` (below). Replaces the task's one draft, kept so a page reload keeps the ticks; answers `{answers, saved_at, saved_by_name}`. 403; 409 TASK_NOT_IN_QC. Not audited. |
| POST | /tasks/{id}/assign-qc | `tasks.assign` in the project. Body `user_id`, `reason` (required when reassigning). 422 NOT_PROJECT_MEMBER, NOT_A_QC_EXECUTIVE, SAME_PERSON; 409 TASK_LOCKED. Not needed normally: a task reaching AUDIO_QC is given by the platform to the project's active QC Executive with the fewest AUDIO_QC tasks, ties to the one given a task longest ago; never the moderator or a recorder; audited `task.qc_auto_assigned` with no actor (D-116). |
| POST | /tasks/{id}/audio-qc/decision | `audio_qc.review` and the task's assigned QC Executive (Super Admin: any). Body `outcome` PASS / FAIL / SEND_BACK_CONSENT (FAIL = reject; RETURN no longer accepted, D-118), `reason_code`, `comment`, `answers` (the QC checklist, D-146, below; left out = nothing answered). 409 TASK_NOT_IN_QC, NO_AUTOMATIC_CHECK, CONSENT_ONLINE (SEND_BACK_CONSENT in an ONLINE project), QC_TOO_SOON (D-206, any outcome, a Super Admin too: where the project has `qc_takes_recording_length`, the recording's length has not yet passed since the caller first opened its checklist, or they never did: "QC takes at least as long as the recording (10 min 12 s). You can send your decision in 7 min 7 s.", or, never opened, "... Open the task's QC checklist first: the time counts from then."; `details[0]` `{length_seconds, wait_seconds}`); 422 REASON_REQUIRED, COMMENT_REQUIRED, and for PASS and SEND_BACK_CONSENT: CHECKLIST_INCOMPLETE (a required question unanswered) and CHECKLIST_FAILED (an answer equal to its question's `fails_on`), each naming the questions in `details[0].questions` ("P000123: Is speech intelligible?" for a speaker question). PASS in an UPLOAD project also needs both consent checks `yes` (422 CONSENT_NOT_CHECKED, CONSENT_NOT_OK). PASS moves the task to APPROVED (history comment "Approved by the QC decision." and the QC Executive's comment), or, picked at random with the project's `sqc_percent` chance, to SQC_REVIEW (history "QC passed; picked at random for the SQC check."; the audit entry carries `sqc: true`) (D-178). FAIL takes whatever was answered. SEND_BACK_CONSENT (UPLOAD projects) needs a consent check `no` (422 CONSENT_NOT_MARKED) and a `comment` saying what is wrong with the form (422 COMMENT_REQUIRED); it moves the task to CONSENT_FIX (history "Consent form to fix: P000123. <comment>") and keeps the answers as the next draft with the consent check cleared; other decisions remove the draft. Audited `audio_qc.decision` with `failing` (keys; `A:key` for a speaker) and, for a send-back, `consent_to_fix` (codes). D-155: the decision is stored on the task's current recording (D-135) and uses that recording's newest automatic check (409 `NO_AUTOMATIC_CHECK` when it has none; Check again runs one). PASS also needs both participants' consent as it counts now: 409 `CONSENT_MISSING` with `details[0].missing`, for example after the project switched from UPLOAD to ONLINE, where a signed form no longer counts; this also covers a pass that approves. A second decision sent at the same moment waits for the first and gets 409 `TASK_NOT_IN_QC`. |
| POST | /tasks/{id}/audio-qc/recheck | Manager of the project or the assigned QC Executive. Downloads the delivery file and checks its bytes. 503 STORAGE_UNAVAILABLE. |
| POST | /tasks/{id}/consent-fix/send-to-qc | `tasks.view`; the task's moderator or someone who assigns tasks in the project (403 otherwise). Body `comment` (optional, at most 2000). Sends the same recording back to QC once every consent form QC marked `no` was replaced since the send-back (in a project that takes signed forms: the current form is not the one QC saw; in a project switched to ONLINE since: the person has agreed online, and CONSENT_FORM_NOT_REPLACED then says "Participant P000123 has not agreed on the consent form online yet. This project now takes consent online, so a signed form no longer counts."; D-155): 409 TASK_NOT_IN_CONSENT_FIX, CONSENT_FORM_NOT_REPLACED (`details[0].participants`), CONSENT_FIX_UNKNOWN (no send-back on record). The task goes to AUDIO_QC with its QC Executive; answers the task. Audited `audio_qc.consent_fixed` (participant codes, the new forms' ids, the send-back). D-146. |
| GET | /recordings/{id}/metadata | `recordings.download` in the project and the task visible. The details file (JSON attachment, format `ccp.recording-metadata/1`), audited. Each file carries `effective_ms` and `longest_pause_ms` (D-148; null until measured). |

**Long pauses (D-148).** The automatic check has a check `PAUSES` ("Long pauses"): `measured` "3 over 3 s, longest 7.2 s" (or "None over 3 s (longest 2.1 s)"), `message` "Effective speech 6 min 12 s of 9 min 40 s". State `INFO` ("Shown, not judged") by default; where the project's `long_pauses_need_review` is on, `REVIEW` with reason `LONG_PAUSES` when a pause is longer than `pause_limit_seconds` (the outcome becomes NEEDS_REVIEW), else `PASS`. A file made before D-148 and not measured yet: `INFO` "Not measured yet". Checked with the project's settings at the time of the check; a re-check measures the stored file again.

## AI transcription (ASR-*)

| Method | Path | Permission |
|---|---|---|
| GET | /transcription-jobs | `asr.view` (admin) |
| POST | /transcription-jobs/{id}/retry, /cancel | `asr.manage` |

## Human transcription and transcript QC (TRN-*, TQC-*) - WITHDRAWN (D-062)

No endpoints: nobody transcribes or reviews transcripts by hand. AI transcripts (when a project turns
them on) are read with the recording.

## Exports (EXP-*) - built (D-094, D-105)

All under `/projects/{id}` and for people with `exports.create` in the project (Super Admin,
Project Admin, Client Viewer). Recordings are exported as a bundle made in the background;
reports are one table each.

| Method | Path | What |
|---|---|---|
| GET | /projects/{id}/export/summary | `?content=audio/metadata/both&scope=approved/finished&mode&language&recorded_from&recorded_to&originals`: `{recordings, face_to_face, telephony, audio_bytes, file_name, layout, missing}` for that choice: `layout` is the project's (`CLIENT` or `PLATFORM`, D-149) and `missing` how many values and files a bundle in the client's format would not have (its `MISSING.csv` rows; 0 in the platform's layout). 422 for a choice that makes no sense (unknown language, days the wrong way round, originals with metadata only) |
| GET | /projects/{id}/export | `?content=progress/participants&format=csv/tsv`: one report as a table, as an attachment, UTF-8 with BOM, named `<content>_<CODE>_<YYYYMMDD>` (the day in `REPORT_TIMEZONE`). The progress report's `created_at` and `approved_at` are in `REPORT_TIMEZONE` (India time), written YYYY-MM-DD HH:MM (D-155). Audited as `project.exported` |
| POST | /projects/{id}/exports | `{content, scope, table_format, mode?, language?, recorded_from?, recorded_to?, originals?, contact?}`: 202 with the job (`QUEUED`). `originals` needs `projects.manage` and `contact` needs `participants.export` (403). 422 `NOTHING_TO_EXPORT`, `TOO_LARGE` (more than 5000 recordings, or more than 300 GB of audio: "This export would be larger than 300 GB: narrow it by mode, language or days", D-155); 409 `TOO_MANY_EXPORTS` (3 open per project). Bundles are made on their own Celery queue, `exports` (D-155). The bundle takes the project's layout (D-149), kept in the job's `filters.layout`; in the client's format it needs `participants.manage` too (403, below). Audited as `export.requested` (with `missing`) |
| GET | /projects/{id}/exports | `?page&page_size` (max 50), newest first |
| GET | /projects/{id}/exports/{job_id} | The job: `state` (QUEUED, RUNNING, READY, FAILED, EXPIRED), `recordings`, `files`, `missing` (D-149: counted when asked for, again when made), `size_bytes`, `sha256`, `error`, `expires_at`, `downloads`, `requested_by`. A stored file that does not match its checksum, or is missing from storage, stops the bundle: `state` FAILED with `error` naming its task or speaker, e.g. "A stored file of T000002 is missing from storage: export stopped" (D-155) Every job carries `can_remove` (its maker or a project manager, D-160) |
| POST | /projects/{id}/exports/{job_id}/download-link | `{url, valid_seconds, file_name, sha256}`: a link that works for `SIGNED_URL_SECONDS` (300). The caller must be allowed to ask for the job's own choice (403). 409 `EXPORT_NOT_READY`, `EXPORT_EXPIRED`. Audited as `export.download_link` |
| DELETE | /projects/{id}/exports/{job_id} | Takes a READY bundle out of storage now, or withdraws a QUEUED one (state `EXPIRED`); 409 while it is being made. Only the person who asked for it or someone with `projects.manage` in the project, and only if they may ask for the job's own choice (403 otherwise, D-160). Audited as `export.removed` |

In the platform's layout (`PLATFORM`; the client's format is D-149's, below) a bundle holds `face_to_face/` and `telephony/` (each with `audio/`, `originals/` when asked for,
`metadata/`, `consent/`), `recordings.csv` or `.tsv`, `recordings.json`, `participants.csv` or
`.tsv`, `schema/` (JSON Schemas: `ccp.export-recordings/1`, `ccp.export-manifest/1`,
`ccp.recording-metadata/1`), `README.txt`, `manifest.json`, `manifest.csv` and `SHA256SUMS`.
Tables are UTF-8 with a byte-order mark; a cell that starts with `=`, `+`, `-` or `@` has an
apostrophe put before it. No transcripts: this version makes none.

One task's bundle (D-136):

| Method | Path | What |
|---|---|---|
| GET | /tasks/{id}/export | `exports.create` in the task's project and the task visible (Super Admin, Project Admin). A ZIP attachment made at once: the same folders and tables as a bundle above, in the project's layout (D-149), for this task's current recording only (audio + metadata, approved tasks, CSV); name `both_<project>_<task>_<YYYYMMDD_HHMM>.zip`. 409 `TASK_NOT_APPROVED` before the task is approved, `NOTHING_TO_EXPORT` without a finished recording, `EXPORT_FAILED` when a stored file no longer matches its checksum or is missing from storage (the message names the task, D-155); 503 without storage, and 503 `BUSY` when two are already being made in this server process (D-142). Audited as `task.exported` |

## The client's delivery format (D-149)

How a project's exports are laid out and named, on `GET`, `POST` and `PATCH /projects/{id}`, audited with the project (`project.updated`). The Rules tab's card **Export** edits them. Like `qc_checklist`, a PATCH that leaves one out (or sends null) keeps the project's own; a new project, and every project at migration 0039, gets the client's.

| Field | Value |
|---|---|
| `export_layout` | `CLIENT` (default): the client's delivery format below; `PLATFORM`: the platform's layout above (D-105), unchanged |
| `speaker_id_style` | `NUMBER` (default): the participant code's number, at least 3 digits (P000123 is `123`, P000007 is `007`); `CODE`: the code (`P000123`) |
| `conversation_id_style` | `CON_NUMBER` (default): `CON` and the task code's number, at least 3 digits (T000045 is `CON045`); `CODE`: the task code |
| `audio_name_pattern` | default `{a}_{b}_{a_pin}_{b_pin}_{conversation}`: the two speakers' IDs (A, B), their native PIN codes and the conversation ID; `.wav` is added. Only those tokens, letters, digits, `_` and `-` between them, at most 100 characters, and it must hold `{conversation}` (every name unique), else 422 `INVALID_AUDIO_NAME_PATTERN` ("The audio file name needs {conversation}, so that every name is unique", `details[0].field`); spaces around it are dropped. A wrong layout or style: 422 `VALIDATION_ERROR` |

A bundle (any content) and one task's ZIP in the client's format hold:

```
face_to_face/audio/001_002_570001_576101_CON002.wav     the delivery WAV, named by audio_name_pattern
face_to_face/originals/...                              when asked for (projects.manage)
face_to_face/metadata/001_CON002_570001_METADATA.json   per speaker of each conversation
telephonic/audio/, telephonic/originals/, telephonic/metadata/   the same for phone calls
speakers/001_570001_METADATA.json                       per speaker: <speaker ID>_<native PIN>_METADATA.json
speakers/001_consent.pdf                                the signed form as uploaded (.pdf, .jpg, .png), or
speakers/002_consent.html                               the speaker's online consent record
speakers/001_speaker_proof.jpg                          the address proof as uploaded (.pdf, .jpg, .png)
SPEAKER_METADATA_README.json                            each key's meaning
MISSING.csv                                             what is not on file
recordings.csv (.tsv), recordings.json, participants.csv (.tsv), schema/, README.txt,
manifest.json, manifest.csv, SHA256SUMS
```

`audio` has no metadata files, `speakers/` or `SPEAKER_METADATA_README.json`; `metadata` has no audio. No transcript folders. JSON files are UTF-8 with lowercase keys and text values (`""` when not on file):

- speaker file (`ccp.speaker-metadata/1`): `speaker_id`, `age` ("29"), `gender` ("male", "female"), `current_residing_district`, `current_residing_state`, `current_residing_pincode`, `native_state`, `native_district`, `native_language`, `native_pincode`, `educational_background` ("Primary School", "Secondary School", "Higher Secondary", "Diploma", "Bachelor's Degree", "Master's Degree", "PhD", "Other"), `medium_of_education` ("English", "Non-English"), `speaker_state_during_recording`, `speaker_district_during_recording`, `speaker_pincode_during_recording`;
- speaker of a conversation (`ccp.speaker-conversation-metadata/1`): `speaker_id`, `device_make`, `device_model`, `call_type` ("Telephonic", "Face-to-face"), `is_bluetooth_earphones_used`, `if_wired_earphones_used`, `is_loudspeaker_switched_on` ("Yes", "No"), then the speaker's QC answers ("Yes", "No") under the checklist keys of the recording's newest QC decision with answers (its snapshot, D-146; without one, the project's speaker questions, empty).

A consent form: in an `UPLOAD` project the current signed form as uploaded; otherwise, or without one, the speaker's own answers on the project's consent form as an HTML record (by speaker ID and code). Documents keep their real extension (no image-to-PDF conversion) and are checked against their SHA-256 like audio. A native PIN code not on file is `000000` in file names. `MISSING.csv` (`speaker_id, participant_code, conversation_id, task_code, item, detail`) lists every value and file not on file; `item` is the client's key or `consent`, `speaker_proof`, `device_details`, `qc_answers`, `audio`. `recordings` rows carry `conversation_id`, `speaker_a_id`, `speaker_b_id`, `speaker_a_metadata_file`, `speaker_b_metadata_file` instead of `metadata_file` and `consent_file` (`ccp.export-recordings-client/1`); `participants` rows carry `speaker_id`, `metadata_file`, `consent_file`, `proof_file`; the manifest's `counts.missing` and `selection.layout`. No name, phone number or email address in the client's files.

**Who.** The format holds speaker details, which only people with `participants.manage` in the project see (D-143). In a `CLIENT` project `GET .../export/summary`, `POST .../exports` and `GET /tasks/{id}/export` answer 403 to anyone else with `exports.create` (a Client Viewer): "This project's exports use the client's delivery format, which holds speaker details (age, gender, PIN codes). Only people who may see speaker details (the project's admins) can prepare or download them." The download link of a job made in the client's format (`filters.layout` `CLIENT`) is refused the same way, whatever the project's layout now. Listing, reading and removing jobs are as before.

## Payments (D-137)

All under `/payments` and for people with `payments.manage` (Super Admin: every project; Project
Admin: their own). Moderators, QC Executives and Client Viewers get 403; a project the caller does
not run answers 404. Money and minutes are text with two places; rates are rupees per approved
minute.

| Method | Path | What |
|---|---|---|
| GET | /payments/rates | One row per project the caller runs: `{project_id, project_code, project_name, moderator_rate, participant_rate, updated_at, updated_by}` (a rate is null when not set) |
| PUT | /payments/rates/{project_id} | Body `{moderator_rate, participant_rate}`: null or 0 to 100000 with at most two decimals (422 otherwise). Audited as `payments.rates_changed` with before and after |
| GET | /payments/moderators | `?project_id&date_from&date_to&search`. APPROVED tasks only, by approval day in `REPORT_TIMEZONE`; one row per moderator and project: `{project_id, project_code, user_id, name, approved_tasks, approved_minutes, rate, amount}` (the full length of the tasks whose current recording they made). `search` matches the name. Answer `{timezone, date_from, date_to, totals: {count, minutes, amount, minutes_without_rate}, rows}`. 422 when the first day is after the last |
| GET | /payments/participants | The same filters; one row per participant and project: `{project_id, project_code, participant_id, participant_code, name, approved_sessions, payable_minutes, rate, amount}` (the participant's equal share; `name` only for people who manage participants in that project). `search` matches the code or the name |
| GET | /payments/moderators/export, /payments/participants/export | The same rows as CSV (UTF-8 with BOM, safe cells) with a Total line; `amount_inr` is `No rate set` where the project has no rate. Named `payments_<who>_<CODE or all>_<YYYYMMDD>.csv` (the day in `REPORT_TIMEZONE`, D-155). Audited as `payments.exported`. The participants' file ends with `account_holder,account_number,ifsc,upi_id`, whole, where the name is shown (D-176) |

`amount` is null when the project has no rate for that kind of person. Minutes are rounded to two
places first; the amount is minutes x rate, rounded half up to the paisa. The current rate applies
to all approved work, including work approved before it was changed.

## Dashboards (DASH-*)

| Method | Path | Permission |
|---|---|---|
| GET | /dashboard?project_id=&days=7..90 | `dashboard.view` (built 2026-11-10, D-065). Answer shaped by role: `view` = `client` (progress only: hours recorded / approved, daily targets, per mode, per day), `worker` (the same for the caller's own tasks and recordings, plus tasks by status and QC counts) or `manager` (whole projects, plus `queues`, `team` output per moderator and `storage_bytes`; `queues.consent_forms_to_fix` counts the tasks at CONSENT_FIX, D-146). Fields a view does not get are `null`. A project the caller cannot see answers 404 like a missing one. Days are calendar days in `REPORT_TIMEZONE`. D-155: hours count each task's current recording only (its newest finished one, D-135): a take replaced with Record again or Call again is not counted, except in `team` (moderator output), which counts every finished take the moderator made. `target_hours_per_day` and each `by_mode` target are the chosen project's own; with no project chosen they are the sum over the caller's ACTIVE projects only (draft, paused, completed and archived projects add nothing). |
| GET | /dashboard (effective speech, D-148) | The answer and each `by_mode` entry add effective speech: `effective_hours` (all the recordings counted), `approved_effective_hours`, and `completed_hours`: the approved tasks' current recordings counted as each project's `progress_counts` says (effective speech or the full length); over several projects each adds its own. `effective_pending`: recordings whose effective speech is not measured yet (they count as none until they are). Each `daily` day adds `completed_hours` |
| GET | /dashboard (filters, D-108) | The same address takes `mode` (FACE_TO_FACE / TELEPHONY), `language`, `dialect`, `district` (D-121), `status` (a task status), `staff_id` (managers only, 403 otherwise) and `date_from` / `date_to` (days in the report time zone, at most 366; 422 when the first is after the last). Without chosen days the totals count everything and `daily` holds the last `days` days; with them every figure counts those days only and `daily` holds exactly them. The answer adds `options` (`languages`, `dialects`, `districts`, and for managers `staff` `[{id, name}]`), `date_from`, `date_to`, and for managers `calls` `{placed, recorded, could_not_be_placed, needs_a_person, open}`. Separate addresses for productivity, failures and provider usage are not built: this one carries them |

## Audit (SEC-*)

| Method | Path | Permission |
|---|---|---|
| GET | /audit-logs | `audit.view`. Filters: `action` (or its area, `task` for `task.*`), `entity_type`, `entity_id`, `project_id`, `actor_id` (who did it: a user's Activity, D-214), `since`, `until`. A Project Admin sees their projects' entries only |
| GET | /audit-logs/export | `audit.view`. The entries of `GET /audit-logs` under the same filters as a file, newest first (D-216; a user's Activity passes `actor_id`): `when, who, action, about, about_id, project_code, before, after` (no IP). `?format=csv` (default; UTF-8 with BOM, safe cells, D-088) or `xlsx` (an Excel workbook, one sheet); another format is 422 `VALIDATION_ERROR`; times in `REPORT_TIMEZONE`. More than 50,000 entries: 422 `TOO_MANY_ROWS` (narrow the filters; never a file cut short). Named `activity_<YYYYMMDD>`. Audited as `audit.exported` |

## Security review changes (D-064)

- **Two-step sign-in is required for Super Admin and Project Admin (D-106).** While such an account has not set it up, every request answers 403 `MFA_SETUP_REQUIRED` except `GET /auth/me`, `POST /auth/mfa/enroll`, `POST /auth/mfa/confirm` and `POST /auth/logout`. `POST /auth/login` and `GET /auth/me` answer with `mfa_setup_required: true`. Setting: `REQUIRE_ADMIN_MFA` (unset: on everywhere except development and test).
- Confirming two-step sign-in (`POST /auth/mfa/confirm`, 204) ends every other session of the account; the session that confirmed stays signed in (audit `auth.mfa_enabled`, after `{sessions_revoked}`, D-155).
- `POST /auth/mfa/enroll` takes `{"password": "..."}`; a wrong password answers 400 `INVALID_CREDENTIALS` and counts as a failed sign-in.
- `POST /auth/password/forgot` answers 202 at once for every address; the lookup and email happen afterwards.
- `GET /projects/{id}/members`: `email` is `null` unless the caller manages the team (`projects.members` in that project).
- `GET /projects/{id}/member-candidates?search=`: a Super Admin may search part of a name or email; anyone else gets a match only for a full email address, and Super Admins are never offered.
- `POST /auth/login` (D-155): the right password with a wrong code answers 401 `MFA_INVALID`. Ten of these within the sign-in window close the account to every address (429 `RATE_LIMITED`, the right code included) until the window passes. The first one in a window emails the account's owner. `POST /auth/mfa/disable` counts a wrong code given with the right password the same way. Spaces in a code are ignored.
- `POST /users`, `PATCH /users/{id}` (D-155): `display_name` is trimmed; empty or only spaces answers 422.
- `PATCH /settings` (D-155): 422 `OUT_OF_RANGE` names the setting: "<label>: enter a whole number from <min> to <max>."
- `auth.login_failed` (D-155): `after.email` is kept only when the text names an account; otherwise `email: null` plus `fingerprint` (16 hex characters, keyed).
- `POST /auth/logout` while viewing as someone is audited as the Super Admin's own sign-out (D-155).

## Participant personal page (PART-013, PART-014, D-067)

| Method | Path | Access |
|---|---|---|
| DELETE | /projects/{id}/participants/{id}/portal-link | `participants.manage`. Ends the link. |
| GET | /portal/me | Public; header `X-Portal-Token`. The participant's code, project name, consent form and answer, own sessions, accepted minutes. 404 `LINK_INVALID` for any link that does not work. D-155: `consent_status` is GIVEN, REFUSED, WITHDRAWN, UPLOADED or null; UPLOADED: staff uploaded the person's signed form in a project whose `consent_mode` is UPLOAD (D-144), and `consent_at` is the upload time. `consent_text` and `consent_policy_version` are the answer's own when the status is GIVEN (or WITHDRAWN, from before D-129); otherwise the project's current form. The same holds for `GET /projects/{id}/participants/{pid}/page`. |
| POST | /portal/consent | Public; header `X-Portal-Token` and the CSRF token. Body `{decision: GIVEN / REFUSED}`; WITHDRAWN is refused (422). The answer counts at once (D-129). The same answer again changes nothing; any other answer after GIVEN gets 409 `ALREADY_AGREED`; 409 `CONSENT_FORM_MISSING`. 409 `CONSENT_FORM_ON_FILE` "Your signed consent form is on file with the project team: there is nothing to answer here." when the project takes uploads and a signed form is on file; nothing is stored (D-155). |

Projects carry `consent_text` (up to 20 000 characters) beside `consent_policy_version`. In consent
history, `captured_by` is `null` for the participant's own answers.

| GET | /recordings/{id}/consent-form | `recordings.download` in the project and the task visible. A printable HTML consent record for the recording, as an attachment (D-068). |
| POST | /projects/{id}/participants/{id}/portal-link/email | `participants.manage`. Creates a fresh link and emails it to the participant; answers `{sent, expires_at}`; 409 `NO_EMAIL`; 409 `EMAILED_RECENTLY` within 10 minutes of the last email of this project's link (D-142; joining, import and bulk rows say "Emailed less than 10 minutes ago: not sent again."). A link whose email could not be sent is ended at once. Staff never get the link itself: the old `POST .../portal-link` that answered `{url}` is removed (405, D-142). Participants carry `email` (contact viewers only) and `has_email`; create/correct accept `email` (omitted = keep, empty = remove). |
| POST | /projects/{id}/participants/import | `participants.manage`. `{csv, confirm}`; columns `name,phone,email,language,dialect[,district]`, the speaker details (D-143) and `account_holder,account_number,ifsc,upi_id` (D-176); answers each row's result, `ready`, `created`; an added row's message says what happened to the consent form email (D-129). D-155: the check (confirm false) fails each row Add would refuse: "A participant with this phone number already exists", "Already in this project as P000123", "This person is repeated in this file", "Language code is too long (at most 35 characters)", "Dialect is too long (at most 100 characters)"; an age is digits `int()` reads, in any script. A row the database still refuses fails alone ("This row could not be saved: a value is too long or not valid"); the rows added stay and are emailed. Participants carry `district` (free text, at most 100) on create, correct and read (D-121) |
| POST | /projects/{id}/participants/bulk | `participants.manage`. `{action: assign / remove, participant_ids (1-200), target_project_id?, reason?}` (remove: a reason of at least 3 characters, else 422 `REASON_REQUIRED`, as for removing one person, D-179); answers each participant's result (an assigned one's message says what happened to the other project's consent form email, D-129). Participants carry `consent_status` (their answer as it counts now; `NONE` = no answer yet) and `link_active` for callers who may see consent. |
| GET | /projects/{id}/participants/{id}/consent-form | `consent.view`, same rule as consent history. The form text answered, version, current answer, earlier answers. |
| GET | /projects/{id}/participants/{id}/consent-form/file | Same access. The same as a printable HTML attachment (audited). |
| GET | /projects/{id}/participants/{id}/details | `participants.manage` in the project, a Moderator for a person they added (D-174), or the moderator of an open task with the person (D-182); 403 otherwise (D-104). For a moderator, `sessions`, `sessions_total` and `calls` count only the tasks they moderate (D-182). Everything about the participant there: `participant` (as in the list), `updated_at`, `added_by`, `projects` (only those the caller may see), `removed` `{at, by, reason}`, `link` `{active, created_at, created_by, expires_at, last_used_at, handed_out}`, `consent_form` (as above), `minutes` (for people who may export), `calls` `{total, recorded, last_at, last_state}` (the calls that rang this person: as participant A every call of their sessions, as participant B the calls in which the moderator rang them in; `last_at` is when this person was rung, D-155), `sessions` (newest 200: `task_id, task_code, mode, slot, status, other_participant_code, moderator, recordings, recording_seconds, recorded_at, phone_calls, created_at`) and `sessions_total`. |
| GET | /system/status | `settings.manage` (Super Admin only, D-075). `{status, checks, version}` for the System status page. Also `alerts` `{email_configured, recipients, active: [{code, summary, count, since}], checked_at}`: what the platform found wrong with itself at its last look (D-109), and when that look was (null before the first, D-167). |

## Request guard (D-124)

A POST, PUT, PATCH or DELETE under `/api/v1/` without the session cookie gets 401, and one without the CSRF cookie or `X-CSRF-Token` header gets 403 `CSRF_FAILED`, **before its body is read**. Only `/auth/login`, `/auth/password/forgot`, `/auth/password/reset` (also invitation accept) and `/portal/consent` work without a session. Large bodies are read at most 16 at a time per process; a request that waits more than 15 s gets 503 `BUSY`. nginx limits `/api/` to 30 requests/s per address (burst 120) and chunk uploads to 5/s (burst 30, slowed rather than refused), with a JSON 429 when exceeded. Every list's `page` is at most 10 000. `TaskDetail` carries `can_reassign`; participants carry `phone_masked` (D-125). The task status `RETURNED` no longer exists (D-118, migration 0026): sending it gives 422.

## The page's own requests (D-141)

A request with the header `X-Background-Request: 1` (the page's own polling: a phone call or an export being prepared) is answered as usual but does not count as use: it does not move the session's idle clock (`last_seen_at`), so a session left open still ends after `session_idle_minutes` without the person's own requests (D-140). The header is optional and changes nothing else.

## Consent on tasks (D-127)

Each participant in `GET /tasks/{id}` carries `consent_status` and `consent_at` (their answer on the project's consent form as it counts now, D-129) and `may_record`. `POST /tasks/{id}/calls` answers 409 `CONSENT_MISSING` until both have agreed.

## Consent sent by itself, accepted at once (D-129)

Everyone who joins a project (added, added from a file, added as an existing participant, assigned in bulk) is emailed a fresh personal link to that project's consent form after the answer (`portal.send_links`, by the worker when there is one). The answer says what happened in `consent_email` (add, link) or the row's `message` (import, bulk assign): `Consent form emailed.`, `Write the project's consent form, then send it.` (the project has no consent form: nothing is sent), `No email address: add one with Edit, then email the consent form.`, or `The consent form could not be emailed now: use Email consent form again.` `POST .../portal-link/email` is the one manual resend. A participant's own "agree" counts at once; there is no review and no withdrawing. Removed: `POST /projects/{id}/participants/{pid}/consent-review`, the bulk action `send_consent`, `POST /tasks/{id}/consent` (consent noted by a moderator; older ones stay in the consent history) and the `consent.capture` permission (migration 0027). An "agree" that staff sent back before D-129 does not count as agreed.

## Participants need an email (D-128)

`POST /projects/{id}/participants` and `PATCH .../participants/{pid}` answer 422 `EMAIL_REQUIRED` without an email (a PATCH that leaves `email` out keeps the stored one; an empty one is refused). File imports need an `email` on every row. Task participants also carry `display_label` and `has_email`.

## Bulk consent form again (D-139)

`POST /projects/{id}/participants/bulk` also takes `action: send_consent`: everyone listed who has not agreed gets this project's consent form again (in the background); people who agreed get `ok: false` with "Already agreed: no form sent".

## Speaker details and pairing rules (D-143)

**Speaker details.** Participants carry these fields on create (`POST /projects/{id}/participants`), correct (`PATCH .../participants/{pid}`), list rows, `GET .../participants/{pid}` and `.../details`. Each may be null (people saved before D-143 have none); a value that is given is checked, else 422 `INVALID_SPEAKER_DETAILS` with the message and `details: [{"field": "<name>"}]`:

| Field | Value |
|---|---|
| `age` | whole number, 1 to 120 (any person); in a project, also within its speaker ages (D-145) |
| `gender` | `MALE`, `FEMALE` |
| `current_state`, `native_state`, `recording_state` | one of the 28 states and 8 union territories of India, written in full (any case; answered as the list writes it) |
| `current_district`, `recording_district` | free text, at most 100 |
| `district` | the native district (D-121): free text, at most 100; empty string when not given |
| `current_pincode`, `native_pincode`, `recording_pincode` | 6 digits, the first not 0 (spaces are dropped) |
| `native_language` | free text, at most 50 (e.g. `Konkani`) |
| `education` | `PRIMARY`, `SECONDARY`, `HIGHER_SECONDARY`, `DIPLOMA`, `BACHELORS`, `MASTERS`, `PHD`, `OTHER` |
| `education_medium` | `ENGLISH`, `NON_ENGLISH` |

Codes are taken in any case, with spaces or hyphens for underscores (`higher secondary`, `non-english`). On PATCH a field left out keeps its stored value; null (or an empty string) removes it. They are shown like the name: to people who manage participants in the project and to the moderator of an open task with the person; everyone else gets null, except `district` (shown as before). Every row also carries `speaker_details_complete` (every field the project needs is given: its `required_speaker_details`, D-145), for everyone who sees the row. Removing a participant removes them. The correction's audit entry names the fields that changed (`speaker_details_changed`), not their values.

**File import.** `POST .../participants/import` takes, after `district`, the columns `age,gender,current_state,current_district,current_pincode,native_state,native_pincode,native_language,education,education_medium,recording_state,recording_district,recording_pincode` (any of them may be left out of the file or empty). A value that is given is checked as above (the age also against the project's speaker ages, D-145) and a wrong one fails its row with the same message. A row without every detail the project needs is added; its message says `Ready to add (speaker details missing: add them with Edit before making tasks)` and `Added (...)`.

**Taking tasks back (D-168).** `projects.task_hold_hours` on `GET`, `POST` and `PATCH /projects/{id}`: a task ASSIGNED or IN_PROGRESS whose moderator was given it more than this many hours ago is taken back by the platform (every minute, in ACTIVE projects only, never while a recording or call of the task is under way, a call whose download failed included). D-179: the hours count from the later of the assignment and the task's last return from ON_HOLD or RECORDED. 1 to 720; null on `GET` = never. On `POST` and `PATCH`: 0 = never; left out (or null), a new project gets 48 and a change keeps the project's own, so a page loaded before the rule existed cannot switch it on. Projects made before migration 0042 have it empty until someone sets it (the Rules tab, Speakers).

**Project options.** `projects.max_conversations_per_speaker` (integer 1 to 1000, default 3 until D-213, null since: no limit) and `projects.unique_pairs` (boolean, default true) on `GET`, `POST` and `PATCH /projects/{id}` (migration 0033 gives every existing project 3 and true). A PATCH that leaves them out sets the defaults, like the other project fields.

**Speaking time (D-213).** `projects.max_speaking_minutes_per_speaker` on `GET`, `POST` and `PATCH /projects/{id}`: at most this many minutes of speaking time per speaker in the project; null = no limit. POST and PATCH take 0 to 6000: 0 = no limit (stored as null); left out, a new project gets 30 and a change keeps the project's own (migration 0053 gives existing projects null). A speaker's speaking time is half the length (the final file's `duration_ms`) of the current recording of each of their tasks that is not `CANCELLED` or `REJECTED`; a task with no finished recording adds nothing. `GET /projects/{id}/participants` gives, for people who make tasks, `pairing.speaking_seconds` (null where the project has no limit).

**Task rules.** `POST /tasks` and every row of `POST /tasks/import` (the check counts the rows above it) refuse, in this order:

| Code | Status | When |
|---|---|---|
| `SPEAKER_ORDER` | 422 | First, before `CONSENT_REQUIRED` too, where the project has `speakers_in_id_order` (D-206): participant A (Speaker 1) has the higher speaker ID (the participant code's number): "Speaker 1 must have the lower speaker ID. Swap them: P000102 (speaker ID 102) as participant A (Speaker 1), P000105 (speaker ID 105) as participant B (Speaker 2)." (with `speaker_id_style` CODE, the codes alone; `details[0].participants`, A first) |
| `SPEAKER_DETAILS_MISSING` | 422 | A participant lacks a speaker detail the project needs (D-145): "Participant P000123 has no complete speaker details yet: add them with Edit." (`details[0].participants`) |
| `SPEAKER_AGE_OUT_OF_RANGE` | 422 | A participant's age is outside the project's speaker ages (D-145): "Participant P000123 is outside this project's speaker ages (20 to 60)." (`details[0].participants`, `min_age`, `max_age`) |
| `SPEAKER_LIMIT_REACHED` | 409 | A participant already has `max_conversations_per_speaker` conversations in the project: "Participant P000123 already has 3 conversations in this project, the most for one speaker." (`details[0].participants`, `details[0].limit`) |
| `SPEAKER_TIME_REACHED` | 409 | A participant already has `max_speaking_minutes_per_speaker` minutes of speaking time in the project (D-213): "Participant P000123 already has 30 minutes of speaking time in this project, the most for one speaker (so far: 30:00)." (two people: "Participants P000123 and P000124 already have ... (so far: P000123 30:00 and P000124 31:00)."; `details[0].participants`, `details[0].limit_minutes`). Also on `POST /tasks/{id}/recordings` and `POST /tasks/{id}/calls`, after the consent and address-proof checks, counting the speakers' other tasks only, with " This task cannot be recorded: cancel it, or pair someone else." added |
| `PAIR_ALREADY_USED` | 409 | With `unique_pairs`, the two (either way round) already share a task: "P000123 and P000124 already have a conversation together in this project (T000045): each pair of speakers only once." (`details[0].participants`, `details[0].task`) |

A conversation counts while its task is not `CANCELLED` or `REJECTED`; a deleted task counts for nothing. Tasks made before stay as they are.

**Pairing on the list.** For callers with `tasks.assign` in the project, each row of `GET /projects/{id}/participants` carries `pairing: {conversations, paired_with}`: the conversations that count toward the limit, and the ids of the participants they already share one with. Null elsewhere (one participant's own answer, other callers).

## Consent online or by upload, and participant documents (D-144)

**Pages (D-196).** `projects.consent_form_pages` (1 to 10, default 2): a signed consent form of more than one page is taken as a PDF only (the web app joins a photo of each page into one PDF); a single JPEG or PNG is 422 `CONSENT_FORM_PAGES` "The signed consent form has 2 pages. Photograph each page, or upload one PDF with every page." `GET .../participants/{pid}/documents` and `GET /tasks/{id}` carry `consent_form_pages`. **Address proof pages (D-200).** `projects.address_proof_pages` (1 to 10, default 2) and `address_proof_pages_required` (default 1): the web app's camera asks for each page and offers to skip those after the required ones; one photo goes as it is, several as one PDF. Where more than one page is required, a single JPEG or PNG is 422 `ADDRESS_PROOF_PAGES` "The address proof needs 2 pages in this project. Photograph each page, or upload one PDF with every page."; a PDF is taken. Both documents and task responses carry `address_proof_pages` and `address_proof_pages_required`.

**Project option.** `projects.consent_mode`: `ONLINE` (default; every project made before) or `UPLOAD`, on `GET`, `POST` and `PATCH /projects/{id}` (a value outside the two is 422). D-173: chosen when the project is made: a PATCH that leaves it out keeps it, the same value saves, the other is 409 `SET_AT_CREATION` "How participants give consent is chosen when the project is made and cannot change. Make another project for the other way." (`details[0].field` `consent_mode`). In an `UPLOAD` project nothing is emailed: `consent_email` on add and link, and the row messages of a file and of a bulk assignment, say "This project takes a signed consent form uploaded by staff: no consent form is emailed. Upload it with Documents."; `POST .../participants/{pid}/portal-link/email` and `POST .../participants/bulk` with `action: send_consent` answer 409 `CONSENT_BY_UPLOAD` with the same words.

**Consent that counts.** In an `UPLOAD` project a participant whose current signed consent form for the project is uploaded counts as having agreed, for calls and the recorder (D-175: making and assigning tasks no longer asks for it there); an online "I agree" still counts too. Participant rows (`consent_status`) and task parties (`consent_status`, `consent_at` = when it was uploaded) then read `UPLOADED`. A form counts only while the project is `UPLOAD`. `CONSENT_REQUIRED` says "P000009 has no signed consent form uploaded in this project yet." The recording details file's `consent_form_answer` (and the export's `participant_a_consent`, `participant_b_consent`) may be `UPLOADED`.

**Rows.** Participant rows carry `has_consent_form` (this project's signed form is uploaded) and `has_address_proof`, for people who manage participants; null for others. `GET /tasks/{id}` carries `consent_mode` and, on each participant in an `UPLOAD` project, `consent_form` (the document below, for people who may see it; null otherwise) and `can_upload_consent_form`.

**Who.** People who manage participants in the project (Super Admin, Project Admin): both kinds. The moderator of an open task (not `APPROVED`, `REJECTED` or `CANCELLED`) with the participant: view, upload and replace the project's consent form. A QC Executive who decides the QC of a task with the participant: view the consent form. Others in the project: 403; a project the caller is not in, a participant not in the project, or a document of another participant or project: 404. A document of a kind the caller may not see answers 404 like one that does not exist.

`GET /projects/{id}/participants/{pid}/documents` answers:

| Field | Value |
|---|---|
| `consent_mode` | the project's |
| `consent_form`, `address_proof` | the current one (below) or null (none, or a kind the caller may not see) |
| `earlier` | replaced ones of the kinds the caller may see, newest first |
| `may_view_address_proof`, `may_upload_consent_form`, `may_upload_address_proof` | what the caller may do now (no consent form upload in an `ONLINE` project, nothing for a removed participant) |
| `consent_form_held_by_qc` | D-201: the codes of the person's tasks in the project at `AUDIO_QC`, when they alone stop the caller (a project admin, or a moderator who could upload now) uploading the signed form; `[]` otherwise. D-202: a moderator gets only the codes of tasks they moderate |
| `consent_form_held_by_other_tasks` | D-202: how many more such tasks there are that the caller may not see (another moderator's); `0` for a project admin and otherwise |
| `max_bytes` | 10485760 |

A document: `{id, kind (CONSENT_FORM, ADDRESS_PROOF), file_name, content_type, size_bytes, sha256, uploaded_by, uploaded_at, replaced_by, replaced_at}` (`uploaded_by`, `replaced_by` are names).

`POST /projects/{id}/participants/{pid}/documents/{kind}` (`consent-form` or `address-proof`): the body is the file itself, its name percent-encoded in `X-File-Name` (at most 200 characters are kept; no name gives `consent_form.pdf` and the like). Answers 201 with the document; the current one of that kind (per project for a consent form) is marked replaced. Refusals:

| Code | Status | When |
|---|---|---|
| `INVALID_FILE_TYPE` | 422 | Not a PDF, JPEG or PNG by its first bytes (`%PDF-`, `FF D8 FF`, `89 50 4E 47 0D 0A 1A 0A`), whatever its name or `Content-Type`: "Only PDF, JPEG or PNG files can be uploaded, and this file is none of them. ..." |
| `INVALID_FILE` | 422 | An empty file |
| `INVALID_FILE_CONTENT` | 422 | More than a scanned page inside (D-160): bytes after a PNG's IEND or after the end of a JPEG's segments (zero padding or another whole JPEG aside, D-187), a PDF without `%%EOF` at its end, HTML in it, or a JavaScript, launch, submit-form, import, embedded-file, rich-media, XFA, go-to-another-file, sound, movie or rendition name (also #-escaped, and inside compressed object streams); a PDF object hidden inside another stream's data, a stream without `endstream`, or an object stream coded other than once with Flate (D-187) |
| `ADDRESS_PROOF_ON_FILE` | 409 | A moderator uploads an address proof for someone who already has one (D-187): "This person's address proof is already on file. Ask a project admin if it needs replacing." |
| `SHARED_PARTICIPANT` | 403 | Replacing an address proof of someone also in a project the caller does not manage participants in (D-187) |
| `INFECTED_FILE` | 422 | The ClamAV virus check (when `CLAMAV_HOST` is set) found something (D-160) |
| `SCANNER_UNAVAILABLE` | 503 | `CLAMAV_REQUIRED=true` and the virus check cannot be reached |
| `PAYLOAD_TOO_LARGE` | 413 | Over 10 MB (10485760 bytes): "The file is larger than 10 MB. Scan it again at a lower resolution, or save it as a smaller PDF." |
| `CONSENT_ONLINE` | 409 | A consent form in an `ONLINE` project |
| `PARTICIPANT_DELETED` | 409 | The participant was removed |
| `STORAGE_UNAVAILABLE` / `NOT_CONFIGURED` | 503 | Storage failed / is not set up |

`POST /projects/{id}/participants/{pid}/documents/{document_id}/url` answers `{url, expires_in}`: a signed link to the file that shows it in the browser (no download name), valid `SIGNED_URL_SECONDS`.

**Audit.** `participant.document_uploaded` or `participant.document_replaced` (the replaced document's id and SHA-256 in `before`), and `participant.document_view_link`; with the kind, type, size and SHA-256, never the file or its name. Removing a participant (`participant.deleted`, with `address_proofs_removed`) deletes their address proofs from storage; their signed consent forms stay.

## Project rules (D-145)

What a client asks of a project is the project's own setting; the first client's numbers are only the defaults. All are on `GET`, `POST` and `PATCH /projects/{id}` (a PATCH takes the whole project: a field left out takes its default, like the other project fields) and are audited with the project (`project.updated`, before and after). The Rules tab edits them; Overview sends them back as they are.

| Field | Value |
|---|---|
| `speaker_min_age`, `speaker_max_age` | whole numbers, 1 to 120; defaults 20 and 60 (migration 0035 gives every existing project these). A youngest above the oldest: 422 `INVALID_AGE_RANGE` "The youngest speaker age (61) is above the oldest (60)" (`details[0].field`: `speaker_min_age`); outside 1 to 120: 422 `VALIDATION_ERROR` |
| `required_speaker_details` | the speaker details a person needs before a task: names of the fields in the speaker details table above (`age`, `gender`, `current_state`, `current_district`, `current_pincode`, `native_state`, `district`, `native_pincode`, `native_language`, `education`, `education_medium`, `recording_state`, `recording_district`, `recording_pincode`); default all of them; may be empty. Answered once each, in that order. Another name: 422 `UNKNOWN_SPEAKER_DETAIL` "shoe_size is not a speaker detail. Choose from: ..." |
| `max_conversations_per_speaker`, `unique_pairs` | as in D-143 |
| `consent_mode` | as in D-144 |
| `sqc_percent` | as in D-178 |
| `qc_checklist` | D-146: the QC checklist, at most 60 `{key, question, scope, fails_on, required}`: `key` lowercase snake_case (`speech_intelligible`), at most 50, each once; `question` at most 200 (spaces tidied); `scope` `conversation` (answered once) or `speaker` (answered for each participant); `fails_on` `yes`, `no` or null (an observation: recorded, never failing); `required` (default true). Default the first client's 28 (13 conversation questions failing on `no`, 15 speaker observations; migration 0036 gives every existing project these). Unlike the fields above, a PATCH that leaves it out (or sends null) keeps the project's own. A wrong key, a key used twice or an empty question: 422 `INVALID_QC_CHECKLIST` "QC checklist, item 2: the key ok is used twice" (`details[0]`: `field`, `item`); a wrong shape, length or count: 422 `VALIDATION_ERROR`. The audit entry carries it only when it changed |
| `device_fields` | D-147: the device details the moderator fills for each speaker before Send to QC, names from `device_make`, `device_model`, `bluetooth_earphones`, `wired_earphones`, `loudspeaker_on`, kept each once in that order; empty = none asked. Default all five (migration 0037 gives every existing project these). Another name: 422 `UNKNOWN_DEVICE_FIELD` (`details[0]`: `field`, `value`). Like `qc_checklist`, a PATCH that leaves it out (or sends null) keeps the project's own |
| `recording_reminders` | D-147: `{speaker_id, speaker_id_words, topics, avoid, face_to_face, telephony}`: whether each speaker is asked to start with their speaker ID and how (D-195: `speaker_id_words` DIGITS, the speaker ID only, digit by digit, the default and what reminders saved before read as; NAME_AND_ID, their first name and speaker ID; another value 422 `INVALID_REMINDERS`), and four lists of lines (spaces tidied, empty lines dropped; a list left out is empty). At most 20 lines per list and 200 characters per line, else 422 `INVALID_REMINDERS` "Avoid, line 2: at most 200 characters" (`details[0]`: `field`, `list`, `line`). Default the first client's text (migration 0037 gives every existing project it). Like `qc_checklist`, a PATCH that leaves it out keeps the project's own, and the audit entry carries it only when it changed |

**The ages.** A participant's `age` may be 1 to 120. Where a project is known it must also be within that project's ages, else 422 `SPEAKER_AGE_OUT_OF_RANGE`:

- `POST /projects/{id}/participants` and `PATCH .../participants/{pid}` when the age changes (an age sent as it is stored is not checked again: it may have been saved in another project): "Age must be from 20 to 60 in this project (its speaker ages)", `details: [{"field": "age", "min_age": 20, "max_age": 60}]`;
- each row of `POST .../participants/import` (the row fails with the same message);
- `POST .../participants/link` and each participant of `POST .../participants/bulk` with `action: assign` (checked against the target project; `GET .../participants/link-candidates` leaves out people outside the ages): "Participant P000123 is outside this project's speaker ages (20 to 60).", `details: [{"participants": [...], "min_age", "max_age"}]` (their age is not told);
- `POST /tasks` and each row of `POST /tasks/import`, for both people, after `SPEAKER_DETAILS_MISSING` and before `SPEAKER_LIMIT_REACHED`.

No age is not checked here: when `age` is needed, `SPEAKER_DETAILS_MISSING` says so at task time.

**Complete.** `speaker_details_complete` on participant rows, `SPEAKER_DETAILS_MISSING` and a file row's `(speaker details missing: ...)` are judged against the project's `required_speaker_details`, so the same person may be complete in one project and not in another.

## Audio, progress and targets (D-148)

Also on `GET`, `POST` and `PATCH /projects/{id}`, audited with the project (`project.updated`). The Rules tab edits them (cards **Audio and progress** and **Targets**).

| Field | Value |
|---|---|
| `pause_limit_seconds` | 1 to 30, default 3: a silent stretch inside the speech longer than this is a long pause (422 `VALIDATION_ERROR` outside) |
| `long_pauses_need_review` | default false: long pauses make the automatic check ask for a listen (`PAUSES` REVIEW) instead of only showing them |
| `progress_counts` | `EFFECTIVE` (default) or `FULL`: what the Progress tab and the dashboard count as completed for approved conversations. Payments (D-137) always count the full length |
| `target_hours` | hours (two decimals, above 0; 0 is 422 `VALIDATION_ERROR`, D-155) of completed minutes as `progress_counts` says; null (default) = no target; a 0 saved earlier reads as no target on the Progress tab |
| `target_speakers`, `target_conversations` | whole numbers from 1, defaults 500 and 600; null = no target |
| `target_age_bands` | `[{from, to, percent}]`, at most 12: a band holds the ages from `from` up to, but not including, `to`; the band that ends highest also holds `to`. Ages 1 to 120, `from` below `to`, no overlap, percents whole 0 to 100 adding up to 100; saved in age order; `[]` = no age target. Default the first client's 20-30 40, 30-40 30, 40-50 20, 50-60 10 |
| `target_gender` | `{MALE, FEMALE}` percents adding up to 100, or `{}` for none; default 50 / 50 |
| `target_modes` | `{FACE_TO_FACE, TELEPHONY}` percents adding up to 100, or `{}` for none; default 50 / 50 |
| `target_districts` | `[{state, district}]`, at most 100: a state of India as on the participant form (written in full; capitals and spaces tidied), a district of at most 100 characters, each pair once (ignoring capitals and spaces); an equal share is expected of each; default `[]` |

Wrong shares or districts: 422 `INVALID_TARGETS` naming the list and the row ("Age bands: the percents add up to 90, not 100", "Age bands 20-35 and 30-40 overlap", "Gender: give a percent for each of MALE, FEMALE", "District 2: North Goa is listed twice"; `details[0]`: `field` and `band`, `row` or `key`). Like `qc_checklist`, a PATCH that leaves out (or sends null for) `target_age_bands`, `target_gender`, `target_modes` or `target_districts` keeps the project's own; the scalar fields above take their defaults when left out, like the other project fields. The audit entry carries `target_age_bands` and `target_districts` only when they changed. Migration 0038 gives every existing project the defaults.

**`GET /projects/{id}/progress`** answers, from three set-based queries over the project's tasks (8 in all with the sign-in check, the same for 2 tasks or 10 000):

- `pause_limit_seconds`;
- `completed`: `counts` (`progress_counts`), `completed_ms`, `target_hours`, `percent_of_target`, `approved_conversations`, `approved_ms` (full length), `approved_effective_ms`, `not_measured` (approved conversations whose effective speech is not measured yet; they count as none), `recorded_conversations`, `recorded_ms`, `recorded_effective_ms` (finished, not approved, not rejected or cancelled) and `effective_share_pct` (effective speech of the finished audio, measured files only; null when none). A conversation is its task's current recording (D-135);
- `conversations`: `approved`, `target`, `percent_of_target`, `not_started` (DRAFT, ASSIGNED), `in_progress` (IN_PROGRESS, RECORDED, ON_HOLD, CONSENT_FIX), `waiting_qc` (AUDIO_QC, SQC_REVIEW), `rejected`, `cancelled`, `by_status`;
- `speakers`: `with_approved` (distinct participants with an approved conversation), `target`, `percent_of_target`, `registered` (in the project, not removed), `limit` (`max_conversations_per_speaker`) and `at_limit` (registered people, in the project and not removed, with that many counted conversations, D-143, D-155; null without a limit), `time_limit` (`max_speaking_minutes_per_speaker`) and `at_time_limit` (registered people with that much speaking time, D-213; null without a limit);
- `recording_mode` (D-153): the project's one type, `FACE_TO_FACE` or `TELEPHONY`; null for a project made before D-153 that allows both;
- `age_bands`, `gender`, `modes`, `districts`: each `{basis, total, has_target, rows: [{key, label, count, percent, target_percent, variance}]}`; `modes` is null for a project that records one type (D-153). Basis `speakers` (the people with an approved conversation, each once, details as they are now; districts by native district and state, a person without a state matched by district alone) or `conversations` (approved ones, for `modes`). `percent` is of the whole basis; `variance` is `percent - target_percent` in percentage points. Rows `OTHER` ("Other ages", "Other districts") and `NOT_GIVEN` ("Not given") appear when anyone is in them and have no target. With no age bands, `rows` is empty; with no districts listed, the rows are the speakers' own districts (most common first, at most 30, the rest under "Other districts").
- `still_needed` (D-153): what the targets still need, below.

**`still_needed`** (D-153), from the same three queries (still 8 in all). A group's speakers are counted as in the shares: `done` = speakers with an approved conversation in the group; `registered` = people registered in the project (not removed) with details in the group and no approved conversation yet; `still_needed` = `target - done - registered`, at least 0, null without a target. Targets are whole people that add up to the speakers target exactly: the largest remainder method (`projects/targets.split`: each group gets the whole part of its exact share, the people left over go to the largest fractions, the first in order on a tie).

- `speakers`: `{target, by_age, by_gender, rows, total}`. `rows`: one per age band (`key` and `label` "20-30"), then `OTHER` ("Other ages") and `NOT_GIVEN` ("Not given") when anyone is in them (no target); without age bands one row `ALL` ("All ages"). Each row has `male`, `female` and `total` (everyone in the band, people without a gender too), each `{target, done, registered, still_needed}`. A cell's target is `target_speakers` x band percent x gender percent, shared out over all the cells at once, so the cells add up to `target_speakers`; without a gender target `male` and `female` have no target and `total` takes the band's share. A row's `total.still_needed` adds up its genders' when there is a gender target (people without a gender fill neither). `total` (`key` `TOTAL`): each column added up; its `still_needed` adds up the groups' (extra people in one group do not fill another).
- `districts`: `{has_target, rows, total}`: with districts listed, a row per district (`key` `state|district`, `label` "North Goa (Goa)") with an equal share of `target_speakers` (largest remainder: 500 over 8 is 63 for the first four, 62 for the others), then `OTHER` ("Other districts") and `NOT_GIVEN` ("Not given") when anyone is in them (no target), and `total`; none listed: `{has_target: false, rows: [], total: null}`.
- `conversations`: `[{key, label, target, approved, in_pipeline, still_to_make}]`: `ALL` ("All conversations": `target_conversations`, approved tasks, open tasks (not started, in progress, waiting for QC or approval), `target - approved - in_pipeline` at least 0); for a project made before D-153 that records both, then `FACE_TO_FACE` and `TELEPHONY` with `target_conversations` shared by `target_modes` (largest remainder; null without one).
- `capacity`: `{limit, unique_pairs, registered, places_left, conversations_to_make, more_speakers_needed}`: `limit` the conversations per speaker (null = no limit); `places_left` the conversations the registered people may still take part in, added up (each at most `limit`, less their conversations in the project, rejected and cancelled ones aside); `more_speakers_needed` (D-155) is the fewest k >= 0 more people with whom the registered ones could give `conversations_to_make`. Under two people, none can be given. With a limit, at most (places_left + k x limit) / 2. With `unique_pairs`, at most the pairs not used yet: C(registered + k, 2) minus the pairs of registered people who already share a counted conversation. It is 0 when the registered people are enough, and null without a conversations target (with or without a limit). Still from the same three queries (8 in all).

**Download** (`GET /projects/{id}/progress/export`, D-155). The same answer as a file. Sheets, in this order:

- About: Item, Value (project code, project name, recording type, generated "YYYY-MM-DD HH:MM (UTC+05:30, Asia/Kolkata)" in `REPORT_TIMEZONE`, completed counts, conversations per speaker, each pair of speakers only once).
- Key figures: Figure, Value, Target, % of target. Completed hours, approved conversations, speakers, registered, at the limit, not measured yet, effective speech %.
- Speakers by age and gender: Age band, Gender, Target, Done, Registered, Still needed. Male, Female and Total for each band, then Total.
- Speakers by district: every row and Total; no rows when no districts are listed.
- Conversations to make: Target, Approved, Open tasks, Still to make.
- Capacity: registered speakers, places left, conversations still to make, more speakers needed.
- Balance: Group, Row, Count, Share (%), Target share (%), Variance (points). Every row, all districts; a group with nobody yet is left out.
- Conversations by status: every status by stage, share of all tasks, Total.
- Completed: approved, and recorded but not yet approved: number, full length (h), effective speech (h). Hours have two decimals.

Excel cells: text is always an inline string, never a formula; numbers are numbers. CSV columns: `section, group, label, target, done, registered, still_needed, count, percent, target_percent, variance`, one row per sheet row, `section` = the sheet name. About: `group` = item, `label` = value. Key figures: `count` = value, `percent` = % of target. Conversations to make: `done` = approved, `count` = open tasks, `still_needed` = still to make. Capacity and Completed: `count` = value. By status: `group` = stage, `label` = status. Text starting with `=`, `+`, `-`, `@`, a tab or CR gets a `'` in front (D-088); numbers have no prefix, so a variance of -6.0 stays a number.

## One recording type per project (D-153)

A project records face-to-face conversations or phone calls, never both. The API keeps the two fields `allows_face_to_face` and `allows_telephony` (no new field): `POST /projects` and `PATCH /projects/{id}` take exactly one as true, else 422 `ONE_RECORDING_TYPE` "Choose one recording type: face-to-face or phone call. Make another project for the other." (`details[0].field` `recording_mode`; it replaces `MODE_REQUIRED` for neither). A project made before D-153 that allows both keeps them: a PATCH that keeps both as they are is accepted (the Rules tab sends them back as they are); a PATCH with one chooses it, and from then on both are refused. D-173: the type is chosen when the project is made: a PATCH of a one-type project that sends the other type is 409 `SET_AT_CREATION` "The recording type is chosen when the project is made and cannot change. Make another project for the other type." (`details[0].field` `recording_mode`); a project that allows both may still choose one, once. The daily target of the type not recorded must be 0 (422 `MODE_NOT_ALLOWED`, as before). `PUT /projects/{id}/audio-rules` needs a rule for the project's type and may send back the rule of a type it no longer records (kept for that type's earlier tasks); any other type is 422 `MODE_NOT_ALLOWED`.

`POST /tasks`: `recording_mode` may be left out: the task takes the project's type. A type the project does not record is 422 `MODE_NOT_ALLOWED` ("This project records phone calls only"). A project made before D-153 that allows both needs it (422 `MODE_REQUIRED` "Choose the recording type: this project allows face-to-face and phone calls"). `POST /tasks/import`: an empty `mode` is the project's type (face-to-face in a project that allows both); another type fails its row with the same words.

## Device details and reminders (D-147)

`GET /tasks/{id}/device-details` answers `{fields, call_type, editable, complete, participants}`: `fields` the details the project asks (in the order above), `call_type` `Telephonic` or `Face-to-face` (the task's mode), `editable` (the caller may save now), `complete` (nothing asked is missing), and for A then B `{side, participant_id, participant_code, details: {device_make, device_model, bluetooth_earphones, wired_earphones, loudspeaker_on}, filled_by, filled_at, missing, last_time}`. A detail not answered is null. `last_time` (only when `editable`): the person's newest details on another task of the same project, with `task_code` and `filled_at`, for "Same as last time"; null when none.

`PUT /tasks/{id}/device-details` takes `{participants: [{side: "A", device_make, device_model, bluetooth_earphones, wired_earphones, loudspeaker_on}, {side: "B", ...}]}`: both sides, each once (422 `INVALID_DEVICE_DETAILS`); text at most 60 characters (422 `VALIDATION_ERROR`), spaces tidied, empty = null; booleans or null. Face to face (`call_type` `Face-to-face`), one device records both speakers: B is saved with A's values, whatever was sent for B (D-211); a phone call keeps each side's own. Answers like GET. A side whose values changed is saved with `filled_by` and `filled_at`; the change is audited `task.device_details_changed` (`before` and `after` by participant code, with the values). Saving the same values changes nothing.

**Send to QC.** `POST /tasks/{id}/transition` to AUDIO_QC from RECORDED: after who may send it, every detail in the project's `device_fields` must be answered for both people, else 422 `DEVICE_DETAILS_MISSING` "Fill in the device details before sending the task to QC. Missing: P000123 (Device make, Loudspeaker on); P000124 (Device model)." with `details: [{"participants": {"P000123": ["device_make", "loudspeaker_on"], ...}}]`. A project that asks none never holds a task for them.

**Reminders.** `GET /tasks/{id}` carries `reminders` `{speaker_id, speaker_id_words, topics, avoid, tips}` from the project's `recording_reminders`, with `tips` its `face_to_face` or `telephony` list by the task's mode. The page builds the speaker-ID line from the task's participants: with DIGITS (D-195) each one's `speaker_id` (each participant carries it: the ID in the client's files by the project's `speaker_id_style`, "012" or the code) said digit by digit ("zero one two"); with NAME_AND_ID "I am <first name> and speaker ID <participant_code>", the first word of `display_label` where the caller sees it, else "<their name>". `GET /tasks/{id}` also carries `consent_form_pages` (D-196), `address_proof_pages` and `address_proof_pages_required` (D-200).

## End-to-end review 5 (D-155)

Changes not tied to one row above:

- **CSV imports** (participants, users, tasks): a file the reader cannot read (a value over 131 072 characters, usually a quote never closed) is 422 `INVALID_CSV` "The file could not be read: a value is too long or a quote is not closed".
- **Participants.** `GET .../participants/link-candidates` lists only people whose (language_code, dialect) pair is one of the project's, when it has a list. `GET .../participants/{pid}/consent`: an own answer's note reads "Answered by the participant on their personal page (link emailed to ka•••@example.org)", the address on file when they answered, masked. Background consent emails skip anyone emailed a still-working link of the project less than 10 minutes ago (logged `consent_link_skipped`, why `EMAILED_RECENTLY`).
- **Audit entries.** `participant.corrected`: before `{language_code, dialect[, email]}`, after `{language_code, dialect, name_changed, phone_changed, email_changed, speaker_details_changed, speaker_details_complete[, email]}`; no name and no district. `email` there, `participant.portal_link_emailed` `after.to` and `consent.self_recorded` `after.emailed_to` are keyed fingerprints (HMAC-SHA256 with the secret key, first 16 hex characters), never the address.
- **Consent wording.** `CONSENT_MISSING` (calls and recording) uses "have" for two people ("Participant A and B have not agreed ..."). For a task at RECORDED, AUDIO_QC, CONSENT_FIX or SQC_REVIEW it says approval waits for consent.
- **Pickers.** `GET /projects` lists are read page by page (page_size 100) until `total` is reached (web: `api.listAllProjects`), so a picker offers every project.
- **Download names.** Reports, the Progress download, payments and the calls CSV are dated with the day in `REPORT_TIMEZONE`, so a file saved at 01:00 in India carries that day. Export bundles keep their UTC stamp, as their README says.
