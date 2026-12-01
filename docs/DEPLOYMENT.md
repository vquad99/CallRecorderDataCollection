# Deployment

Status: written as the plan in Phase 0, kept up to date since. The live copy runs on Render at
https://dubdesk.live (section 3, D-081); the move to the client's AWS account is written but not
done (DEPLOYMENT_AWS.md, D-132). Requirement IDs: OPS-*, FND-024..029, SEC-002..003, SEC-008,
SEC-014. The client's confirmation on hosting and data residency is still open (DECISIONS.md B-04).

## 1. Environments (OPS-001)

| Environment | Where | Purpose |
|---|---|---|
| local | developer machine, Docker Compose | development, automated tests |
| test/staging | cloud, same shape as production | provider proof, load tests, PWA install tests, restore tests |
| production | cloud, region chosen for data residency | live use |

## 2. Components (OPS-002)

| Component | local | staging / production |
|---|---|---|
| Frontend (static build) | Vite dev server / Nginx | Nginx or CDN behind TLS |
| Backend (FastAPI) | container | containers, 2+ replicas |
| Workers (Celery) | `worker` container: default queue `celery` (recordings, phone-call recordings, emails); `exports-worker`: queue `exports` (`EXPORTS_QUEUE=exports`), one bundle at a time (D-155) | containers, scaled per queue (D-043) |
| ASR worker (not built: AI transcription is not started) | same worker image, `asr` queue | same; calls the Deepgram API (key in secret manager); idle when AI transcription is off (D-018) |
| PostgreSQL | container with volume | managed PostgreSQL, automated encrypted backups |
| Redis | container | managed Redis |
| Object storage | SeaweedFS container (S3 API, D-020) | Wasabi private bucket (D-019): encryption, versioning, lifecycle as confirmed in Wasabi docs |
| Reverse proxy / ingress | Nginx container | Nginx or managed ingress, TLS |
| Monitoring and logs | container logs | central logs, metrics, error tracking, alerts |
| Secrets | `.env` (never committed) | cloud secret manager (OPS-003) |

## 3. Local setup (Phase 1, FND-024..029)

See README.md. Commands (Makefile): `make install`, `make deps-up` (PostgreSQL, Redis, SeaweedFS in
Docker, bound to 127.0.0.1), `make migrate`, `make seed-dev` (one demo account per role, development
only, D-025), `make backend`, `make worker`, `make frontend`, `make check`, `make e2e`,
`make journeys`, `make up` / `make down` (whole stack in containers, web on 127.0.0.1:8080). CI runs
the same checks plus a container job that starts every service, migrates, and proves data survives a
database restart (D-026).

### Proxy addresses, report time zone, health checks (D-064, D-065)

- `FORWARDED_ALLOW_IPS`: the address (or subnet) of the proxy in front of the backend - in the local
  stack the web container's fixed address `172.30.57.10`. With a cloud load balancer in front of
  nginx, configure nginx's real-IP module for the balancer and keep this pointing at nginx. Never
  `*`: anyone could choose the address they are counted under (login limits, rate limits, audit).
- `REPORT_TIMEZONE` (default `Asia/Kolkata`): calendar days for dashboards.
- nginx answers `/health/live` to anyone and `/health/ready` only to private networks (load
  balancer, monitoring, the host). Its access log leaves out query strings, so one-time sign-in
  tokens never reach the log.

### The hosted copy on Render: one copy for testing and real work (D-077, D-081)

Moving to AWS (D-132): one EC2 server in the client's account in Mumbai with RDS and S3, procedure
`docs/DEPLOYMENT_AWS.md`. Until the move is done, the Render copy below is the live one.

`render.yaml` at the repository root describes the ONE hosted copy (owner 2026-11-10: "use
one..both test n prod"), Blueprint `ccp-staging` in the dubdesk Render account (manual sync),
Singapore region, address `https://dubdesk.live`, `APP_ENV=production`:

- `ccp-web` (public; nginx serving the app and forwarding /api to the API);
- `ccp-api` (private service; only reachable over Render's private network);
- `ccp-worker` (background worker: turns uploads into delivery files and runs the automatic audio
  check; copies its settings from the API, so the two cannot disagree). It takes both queues
  (`-Q celery,exports`, D-155);
- `ccp-redis` (private Key Value: the work queue and shared sign-in limits; never evicts a queued
  job);
- `ccp-db` (PostgreSQL 16, private network only).

`APP_ENV=production` makes the application refuse to start without real email (SMTP), Redis, an
https address and storage keys; demo accounts are never created. Files stay under `staging/` in the
Wasabi bucket: every file stored before the copy became the only one lives there, and the prefix is
applied when a file is read. Before each deploy goes live, a pre-deploy step
(`python -m app.cli prepare-deploy`) runs the migrations and creates the first Super Admin. It is
one command with no quotes or `&&`: Render ran a quoted `sh -c "..."` as a single word on the first
deploy.

Values marked `sync: false` are entered in the dashboard on `ccp-api`, never in `render.yaml`;
Render asks for them only when a Blueprint is first created and ignores them on later syncs:

- `DATA_ENCRYPTION_KEY`: the line in `render_data_encryption_key` (where the secret files are kept:
  HANDOVER.md section 5; keep a copy: without it stored phone numbers and emails cannot be read).
- `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY`: Wasabi keys.
- `ADMIN_EMAIL`, `ADMIN_PASSWORD` (12+ characters): the first Super Admin.
- `PUBLIC_APP_URL`: `https://dubdesk.live` (links in emails are built from it).
- Email (B-13), Resend's SMTP service from `dubdesk.live` (domain verified in Resend on 2026-11-10,
  records at GoDaddy): `SMTP_HOST=smtp.resend.com`, `SMTP_USERNAME=resend`,
  `SMTP_PASSWORD=<Resend API key>`, `EMAIL_FROM=Conversation Collection <no-reply@dubdesk.live>`.

To apply a change to `render.yaml`: Render dashboard > Blueprints > `ccp-staging` > Manual sync.
Code changes deploy by themselves on every push to `main`.

Address: custom domain on `ccp-web`; `www.dubdesk.live` redirects to it; GoDaddy `A @ 216.24.57.1`,
`CNAME www ccp-web-5mws.onrender.com`.

Cost at Render's published prices (read 2026-11-11): three `starter` services at USD 7 each, Key
Value `starter` (256 MB) USD 10, Postgres `basic-256mb` USD 6 plus storage (USD 0.30 per GB):
about USD 37 a month, plus Wasabi storage. Approved by the owner on 2026-11-10.

Notes:

- How Render passes the visitor's address is not documented by Render. Tested on the live copy
  (2026-11-10): the address reached the API correctly, but a false `X-Forwarded-For` sent by the
  visitor dodged the per-address sign-in limit (the per-account limit held). Fixed: on Render,
  nginx takes the address from `CF-Connecting-IP` (`REAL_IP_FROM` / `REAL_IP_HEADER`) and sends the
  API exactly one address. Re-tested after the change on 2026-11-10 at 19:19 IST: 22 sign-in
  attempts with a different false address in `X-Forwarded-For`, `X-Real-IP` and `True-Client-IP`
  each time gave 401 twenty times, then 429. A request that sets `CF-Connecting-IP` itself is
  refused by Cloudflare before it reaches Render (403, error 1000).
- Free plans are not used: a free Postgres is deleted after 30 days and private services and
  workers have no free plan.

### Settings that live in two places

- The phone seat's address: the backend's `TXCONTACT_AGENT_URL` (default from `TXCONTACT_BASE_URL`)
  and the `connect-src` of the Content-Security-Policy in `frontend/nginx.conf` name the same
  WebSocket host (`wss://amber.txcontact.com`). Change one, change the other, or the browser's
  phone seat is refused (D-133, D-167).
- The trusted proxy address (`FORWARDED_ALLOW_IPS`) and the addresses nginx passes on are set per
  environment (render.yaml, infra/docker-compose.yml, deploy/aws/docker-compose.yml); change them
  together (D-064).

### Security settings from the audit of 2026-11-23 (D-160)

Both are off until set, so a deploy changes nothing on its own.

**A separate database role for the app.** The role that owns the tables can change them and can
drop the trigger that keeps `audit_logs` append-only, so the app should not run as it.

1. In the `ccp-api` shell, with `APP_ROLE_PASSWORD` set to a new random password:
   `python -m app.cli grant-app-role ccp_app`. It creates the role (login, no superuser), lets it
   read and write every table, and takes away `UPDATE`, `DELETE` and `TRUNCATE` on `audit_logs`
   and every write on `alembic_version`.
2. On `ccp-api` and `ccp-worker`: set `MIGRATION_DATABASE_URL` to the current `DATABASE_URL` (the
   owner, used only by the pre-deploy migrations), then set `DATABASE_URL` to the same address
   with `ccp_app` and its password, and `APP_DATABASE_ROLE=ccp_app` (each deploy then grants new
   tables to it).
3. Deploy; check `/health/ready` and sign in. To undo, put the owner's address back in
   `DATABASE_URL`.

On AWS the same applies: never run the app as the RDS master user.

**A virus check of uploaded documents (ClamAV).** Scanned consent forms and address proofs are
already refused when they carry more than a page (scripts, attached files, content after the
image). To scan them for viruses as well, run a ClamAV daemon the API can reach (on Render a
private service from the `clamav/clamav` image, at least 2 GB of memory; on AWS one more container
in the compose file) and set on `ccp-api`:

- `CLAMAV_HOST` (the private service's host name) and `CLAMAV_PORT` (3310);
- `CLAMAV_REQUIRED=true` to refuse uploads while the scanner cannot be reached (otherwise they are
  stored and the failure is logged as `virus_scan_failed`);
- `CLAMAV_TIMEOUT_SECONDS` (20).

## 4. Release procedure (Phase 10)

1. CI green on the release commit (lint, types, tests, secret and dependency scans).
2. Build and tag images.
3. Run database migrations as a separate, controlled step (OPS-007).
4. Deploy backend and workers; wait for `/health/ready`.
5. Deploy frontend; service worker update prompt reaches users (PWA-005).
6. Smoke test; watch alerts.

## 5. Operations (to be completed in Phase 10)

Commands (run where the backend's settings are available):

| Command | When | What it does |
|---|---|---|
| (no command) | every minute, by itself | The API looks for things that need a person and emails `ALERT_EMAIL` (set it on `ccp-api`; D-109). What each message means: OPERATIONS_RUNBOOK.md section 4 |
| `python -m app.cli reset-mfa <email>` | when an admin has lost their authenticator and no other Super Admin can reset it | Turns off that account's two-step sign-in and signs it out everywhere; they set it up again at the next sign-in (D-106) |
| `python -m app.cli retention` | by hand (the web processes also run it once an hour when `RETENTION_SWEEP_ENABLED` is on; off by default) | Deletes stored files of closed tasks (approved, rejected, cancelled) older than their project's retention rules, each with an audit entry `asset.deleted_by_retention`; files of open tasks are kept (D-155) |
| `python -m app.cli recover-recordings` | on demand | Sends every recording left half-done by a stopped process to processing again; the web processes also do this at start-up and every `RECOVERY_INTERVAL_SECONDS` (D-055) |
| `python -m app.cli verify-assets [--deep N]` | weekly | Checks every stored file's presence, size and checksum label; with `--deep N` downloads N at random and hashes them again; exit code 1 when anything is wrong (D-056) |
| `python -m app.cli storage-check` | at the first boot, after any storage change | Stores a small file and reads it back, opens its signed link over HTTPS and checks a tampered link is refused, streams a 34 MB file in parts as an export bundle goes, lists and deletes them, under `storage-check/`; each step `ok` or `FAILED`, exit code 1 when one fails (D-165). Locally SeaweedFS does not check signatures, so that one step fails there |
| `python -m app.cli alert-test` | after setting or changing `ALERT_EMAIL` | Sends one test email to every address in `ALERT_EMAIL` the way alerts go; says plainly, with exit code 1, when the setting is empty, email is not set up or an address could not be sent (D-167) |
| `python -m app.cli storage-orphans [--delete]` | monthly | Lists (or deletes) stored files no record points to, older than 24 h; backups are never touched (D-056). Export bundles that can still be downloaded are kept; parts left behind by a saved (READY) recording are listed (D-155) |
| `infra/backup/backup.sh` (`KEEP_DAYS=N` to prune) | daily | Database dump into the private storage under `backups/db/` with its SHA-256 (D-058) |
| `infra/backup/restore.sh <key>` | when needed | Checks the backup, stops backend, worker and exports-worker, restores, starts them again (D-058) |

Scaling (D-059): `WEB_CONCURRENCY` (web processes), `WORKER_CONCURRENCY` (processing slots per
worker container), `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` (connections per web process). Monitoring
(D-057): `SLOW_REQUEST_MS` (1000) and `SLOW_QUERY_MS` (250) turn slow answers into warnings; every
request log line carries `db_queries` and `db_ms`; `/health/ready` checks database, Redis and
storage. Web server: `MEDIA_ORIGINS` names where recordings play from (Wasabi by default, D-061).

Recovery settings: `PROCESSING_PICKUP_SECONDS` (60), `PROCESSING_STALE_MINUTES` (15),
`RECOVERY_INTERVAL_SECONDS` (60; 0 = start-up only).

`RETENTION_SWEEP_ENABLED` (false): true makes the recovery sweep apply the retention rules once
an hour in each web process (one process at a time, at most 500 files a run). Off by default,
because deleting is permanent: nothing is deleted by itself. Before turning it on, check every
live project's retention rules: the first run deletes every file of a closed task past its rule
(D-155).

Celery queues (D-155): `celery` (recording processing, phone-call fetches, consent and
invitation emails) and the queue `EXPORTS_QUEUE` names for export bundles (default `celery`, the
same queue). For a worker of their own, set `EXPORTS_QUEUE=exports` on the API and the workers
and run `celery -A app.worker worker -Q celery` plus a one-slot
`celery -A app.worker worker -Q exports --concurrency=1 -n exports@%h` (stop grace 2 minutes), or
one worker with `-Q celery,exports`. Docker Compose and AWS do this. With `EXPORTS_QUEUE=exports`
and no worker on `exports`, exports stay QUEUED.

The tracker for each requirement is BUILD_STATUS.md; this table is the short view.

| Item | Requirement | Status |
|---|---|---|
| Infrastructure configuration in repository | OPS-002 | Render: `render.yaml`; AWS: `infra/aws/` and `deploy/aws/`, not applied (D-132) |
| Database backups + restore test | OPS-004, SEC-008 | Backup and restore commands built and the restore tested in CI; no dump scheduled on Render (OPERATIONS_RUNBOOK.md 3.1) |
| Object storage lifecycle | OPS-004 | NOT STARTED |
| Health checks, TLS, domain, DNS | OPS-005 | Live on Render: `https://dubdesk.live` with TLS (B-09 resolved), `/health/live` and `/health/ready` |
| Alerting and log retention | OPS-006 | Self-check and alert emails built (D-109); log retention open |
| Rollback procedure | OPS-008 | Written (OPERATIONS_RUNBOOK.md); not rehearsed |
| Disaster recovery runbook | OPS-008 | Written (OPERATIONS_RUNBOOK.md section 3); not rehearsed |
| Incident runbook | OPS-008 | Written (OPERATIONS_RUNBOOK.md section 4); not rehearsed |
| Clean deployment reproduced from this document | OPS-009 | NOT STARTED |
