# Architecture

Status: proposed in Phase 0; the system is now built and live (README.md, BUILD_STATUS.md).
Sections 6 to 10 describe what is built; sections 1 to 5 are the plan it followed, still true
in shape. Where anything here differs from the decisions log, the log is the truth. AI
transcription is not built. Related: DATABASE.md, API_CONTRACT.md, SECURITY.md,
AUDIO_SPECIFICATION.md, DEPLOYMENT.md, TECH_STACK.md.

## 1. Shape (ARCH-001)

A modular monolith: one backend application, one worker image, one web frontend, plus managed services.

```
             Browser / installed PWA (React + TypeScript)
               |  HTTPS, session cookie + CSRF token
               v
         Cloudflare, then nginx (TLS, static files, size limits, rate limits)
               |
               v
  FastAPI application  /api/v1  ---------------------------------+
  | auth | users | projects | participants | tasks | telephony    |
  | recordings | audio_qc | exports | payments | dashboard        |
  | operations | audit | settings | portal (participant page)     |
  +------+-------------------+------------------+-----------------+
         |                   |                  |
     PostgreSQL            Redis           Private S3-compatible storage
   (all state, no audio)  (queue, limits)  (recordings, documents, exports, backups)
         ^                   |
         |                   v
  Celery workers: celery (recordings, phone-call fetches, emails) | exports
         |
         +--> TxContact (dialer, recording service): asked, never calls back (section 6)
         +--> Email (SMTP)

  Browser phone seat <--WebSocket--> TxContact agent manager (D-133)
```

Built as drawn (sections 6 to 10). AI transcription (an `asr` module and queue in the plan) is not
built.

## 2. Repository layout (created in Phase 1, runbook D1/D2)

```
backend/
  app/main.py                 application factory
  app/core/                   config.py, logging.py, security.py, errors.py, permissions.py
  app/api/router.py           mounts module routers under /api/v1
  app/db/                     base.py, session.py, migrations/ (Alembic)
  app/modules/<module>/       models, schemas, service, router per module
  app/adapters/               telephony.py, txcontact.py - the only place provider code lives
                              (the storage client is app/core/storage.py)
  app/cli.py, app/worker.py   operations commands (DEPLOYMENT.md section 5); Celery worker
  pyproject.toml, Dockerfile
  tests/                      pytest (outside app/, never shipped in the image - D-021)
frontend/
  src/{app,api,auth,components,features,layouts,routes,styles,test}
  public/  (manifest.webmanifest, icons)
  package.json, vite.config.ts, tsconfig.json
  nginx.conf, Dockerfile      the web server image
infra/                        docker-compose (local), backup scripts, AWS Terraform (infra/aws/)
deploy/aws/                   the AWS server's own files (D-132)
tools/                        repository checks run by CI (check_repo.py, requirements_checklist.py)
docs/
```

## 3. Stack

See TECH_STACK.md. Baseline (runbook B4): React + TypeScript, FastAPI, PostgreSQL + Alembic,
Celery + Redis, audio in Python (numpy, soundfile, libsoxr instead of an FFmpeg program, D-040), private
S3-compatible storage (Wasabi while on Render, S3 on AWS after the move, SeaweedFS locally;
D-019, D-020, D-132),
Docker, Nginx or managed ingress, web manifest + service worker; pytest, Vitest + React Testing Library,
Playwright.

## 4. Cross-cutting rules

- Every route sits under `/api/v1` and declares a permission from one central registry (ROLE-009/010).
- Every query is scoped to the caller's projects and assignments in the service layer; a changed ID in a
  URL returns 403/404, never another project's data.
- Workflow state (task, call, job, QC) lives in PostgreSQL; transitions go through one service per state
  machine, in a transaction with their history row (TASK-009/010).
- External services not configured return a truthful `Not configured` state (GEN-004).
- No audio bytes in PostgreSQL; only storage keys and metadata (DB-006).
- Security model: SECURITY.md.

## 5. Permission matrix (ROLE-008)

Legend: **F** full, **O** own (member) projects only, **A** items assigned to the user only,
**S** read-only on explicitly shared project results, **R** read, **-** none.
TA-ROLE-01 is generated from this table.

| Capability (permission code) | Super Admin | Project Admin | Moderator | QC Executive | SQC | Client Viewer |
|---|---|---|---|---|---|---|
| System settings, integrations, provider accounts (`settings.manage`) | F | - | - | - | - | - |
| Create/disable users, assign roles (`users.manage`) | F | - | - | - | - | - |
| Project membership (`projects.members`) | F | O | - | - | - | - |
| Create projects (`projects.create`) | F | - | - | - | - | - |
| Edit project settings (`projects.manage`) | F | O | - | - | - | - |
| Participant IDs, language, dialect (`participants.view`) | F | O | A, own people (D-174) | A (IDs) | A (IDs) | S (IDs) |
| Participant phone number (`participants.contact`) | F | O | A, if project policy allows | - | - | - |
| Participant contact export (`participants.export`) | F | O, explicit grant | - | - | - | - |
| Consent records (`consent.view`) | F | O | A | - | - | - |
| Create / assign / reassign tasks (`tasks.assign`) | F | O | - | - | - | - |
| Add participants of their own, seen by them and the project's admins only (`participants.add_own`, D-174) | F | - | O | - | - | - |
| Make tasks for themself from their own participants (`tasks.create_own`, D-174) | F | - | O | - | - | - |
| See tasks (`tasks.view`) | F | O | A | A | A (waiting for or decided by them) | - |
| Start / control calls (`calls.start`) | - | - | A | - | - | - |
| End participant conference (`calls.end`) | F | O | A | - | - | - |
| Face-to-face recording (`recordings.create`) | - | - | A | - | - | - |
| Play audio (`recordings.view`) | F | O | A | A | A | S (final assets) |
| Download audio (`recordings.download`) | F | O | - | - | - | S (final assets) |
| Audio QC decision (`audio_qc.review`) | F | O (R) | - | A | - | - |
| SQC check: approve or reject a recording QC passed and the project's share picked (`sqc.review`, D-178) | - | - | - | - | O | - |
| Exports (`exports.create`) | F | O | - | - | - | S (no personal data) |
| Dashboards (`dashboard.view`) | F | O | own work | own work | own work | S |
| Audit log (`audit.view`) | F | O | - | - | - | - |
| Webhook event viewer (`webhooks.view`) | F | - | - | - | - | - |
| Delete assets (`assets.delete`) | F | O (request only) | - | - | - | - |
| Internal staff notes (`notes.view`) | F | O | A | A | A | - |
| Payments: rates and amounts per person (`payments.manage`, D-137) | F | O | - | - | - | - |

Proposed, not stated by the sources: only Super Admin creates users and projects (D-010).

## 6. Telephony (Module 6): TxContact (D-101)

The phone provider is TxContact (Telenetix, through DesiCrew). What its API offers is in
docs/integrations/txcontact/API_NOTES.md; the platform's side is `backend/app/adapters/txcontact.py`
and `backend/app/modules/telephony/`. TxContact sends no webhooks: the platform asks.

How a call goes (D-111, D-113, D-133):

1. The moderator's phone seat (seat number and password, given by a Super Admin) signs in from the
   browser to TxContact's agent manager; the phone line in the top bar shows **Ready**.
2. **Start call**, only on a phone task that is In progress and whose two participants agreed to the
   consent form: TxContact's dialer rings A (campaign `dc-new-call`).
3. **A answered – call B**: B is rung into the same call (`dc-attach-call`).
4. **B answered – start recording**; the moderator ticks the checklist (A joined, B joined,
   moderator muted, quality OK) and closes the call.
5. The platform looks for the call's recording in TxContact's recording service: first 30 seconds
   after the call (`TELEPHONY_FIRST_LOOK_SECONDS`), then less often, for up to 60 minutes
   (`TELEPHONY_FETCH_MINUTES`). When the match is not certain, a person chooses (NEEDS_MATCH).
6. The file (at most 500 MB; refused when longer than `MAX_RECORDING_SECONDS` once decoded, D-163)
   is kept as TxContact sent it (`provider-original`), a 16 kHz delivery file is made (`final`,
   D-101, D-134), the automatic audio check runs and the task becomes Recorded.

Call states (`calls.state`; every step also in `call_events`): DIALLING, then WAITING_FOR_RECORDING,
then RECORDED; or DIAL_FAILED, CANCELLED (with a reason), NEEDS_MATCH, FETCH_FAILED. One live call
per task (DIALLING or WAITING_FOR_RECORDING; a unique index), and at most
`TELEPHONY_MAX_CALLS_PER_TASK_PER_HOUR` (6) calls on a task in an hour.

NOT VERIFIED: no real call has been made yet. Tests and the browser journeys use a stand-in,
`backend/tests/fake_txcontact.py`. Audio handling: AUDIO_SPECIFICATION.md section 2.

## 7. Face-to-face (Module 7)

Capture, chunked upload, recovery and conversion: AUDIO_SPECIFICATION.md section 3. In short:
AudioWorklet raw PCM (not MediaRecorder), browser processing requested off, ~5-second chunks uploaded
during recording (nothing kept in browser storage), server assembles the original, worker derives the
16 kHz mono s16 WAV, both validated and linked.

## 8. Storage layout (STOR-002)

```
<project code>/face-to-face/YYYY/MM/DD/<task>/original/chunks/<recording>/<seq>.f32  (removed once saved)
<project code>/face-to-face/YYYY/MM/DD/<task>/original/<recording>.wav
<project code>/face-to-face/YYYY/MM/DD/<task>/derived/<recording>_v<n>.wav
<project code>/telephony/YYYY/MM/DD/<task>/provider-original/<recording>.<ext>
<project code>/telephony/YYYY/MM/DD/<task>/final/<recording>_v1.wav
documents/<participant code>/<consent_form|address_proof>/<project code>/<document>
exports/<project>/<export job>-<attempt>.zip      (expires, EXPORT_BUNDLE_HOURS)
backups/db/                                       (database dumps with their SHA-256)
storage-check/                                    (test files of `storage-check`, removed at once)
```

All under `STORAGE_KEY_PREFIX` (for example `staging/`). Task, recording, export and document ids
are random UUIDs. Where the files are: Wasabi bucket `callrec57` while the site runs on Render; an
S3 bucket in the client's AWS account after the move (D-132, DEPLOYMENT_AWS.md); SeaweedFS locally
and in CI. The bucket is private (public access blocked); on AWS also encrypted, versioned and
HTTPS only, reached through the server's own role, no keys. People get a file only through a
5-minute signed link issued after a permission check. Files of closed tasks are deleted by the
projects' retention rules (`RETENTION_SWEEP_ENABLED`, D-155). `python -m app.cli storage-check`
proves a bucket works the way the app uses it (D-165).

## 9. Background jobs (D-155)

| Queue | Jobs |
|---|---|
| `celery` (Celery's default) | process face-to-face recordings (join the parts, original, 16 kHz delivery file, measure, automatic audio check); fetch phone-call recordings; send emails |
| `exports` (`EXPORTS_QUEUE`) | build export bundles (ZIP with manifest and checksums), streamed to storage in parts (D-164); a queue of its own on Docker Compose and AWS, one bundle at a time; on Render the default queue |

Besides the queues, every web process runs a sweep at start-up and every
`RECOVERY_INTERVAL_SECONDS`: it sends recordings left half-done by a stopped process to processing
again, looks for phone-call recordings that are due, sends stale exports again and, when
`RETENTION_SWEEP_ENABLED` is on, applies the retention rules once an hour. Each job's state is in the
database (the recording's or call's state, an export's state and attempts), and problems are listed
for the Super Admin and emailed as alerts (OPERATIONS_RUNBOOK.md). There is no webhook queue
(TxContact has no webhooks) and no transcription queue (not built). Details: DEPLOYMENT.md section 5.

## 10. Environments

Local: Docker Compose (`infra/docker-compose.yml`) or the services run by hand (README.md). CI:
GitHub Actions (tests, browser journeys, scans). Live: one copy on Render (`render.yaml`), used for
testing and real work (D-077, D-081), moving to one AWS server in the client's account (D-132).
Capacity claims come only from load tests (CAP-004).
