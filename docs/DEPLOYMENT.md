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

- `SECRET_KEY` (32 characters or more): the fingerprints that find a phone number already
  registered are made with it. A first install makes its own
  (`python -c "import secrets; print(secrets.token_urlsafe(48))"`); a copy that takes over
  existing data (another account, a restore) is given the **same** value as before (D-169). Keep a
  copy next to the encryption key.
- `DATA_ENCRYPTION_KEY`: the line in `render_data_encryption_key` (where the secret files are kept:
  HANDOVER.md section 5; keep a copy: without it stored phone numbers and emails cannot be read).
- `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY`: Wasabi keys.
- `ADMIN_EMAIL`, `ADMIN_PASSWORD` (12+ characters): the first Super Admin.
- `PUBLIC_APP_URL`: `https://dubdesk.live` (links in emails are built from it).
- Email (B-13), Resend's SMTP service from `dubdesk.live` (domain verified in Resend on 2026-11-10,
  records at GoDaddy): `SMTP_HOST=smtp.resend.com`, `SMTP_USERNAME=resend`,
  `SMTP_PASSWORD=<Resend API key>`, `EMAIL_FROM=Conversation Collection <no-reply@dubdesk.live>`.

To apply a change to `render.yaml`: Render dashboard > Blueprints > `ccp-staging` > Manual sync.
Code changes deploy by themselves on every push to `main`, once every CI check on that commit has
passed (`autoDeployTrigger: checksPass`, D-187). A commit whose CI fails is never deployed; fix it
and push again.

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

### Moving the hosted copy to another Render account (D-169)

**Status: prepared and rehearsed on a local PostgreSQL 16, not used.** On 2026-12-03 the owner
decided to move straight from Render to AWS instead (D-170, DEPLOYMENT_AWS.md), so no second
Render account is made. The procedure stays for a lost account (OPERATIONS_RUNBOOK.md 3.4) or a
later change of account.

Render cannot move services or a database from one account (workspace) to another; its own answer
is to create them again in the other one (render.com/docs/faq, read 2026-12-03). So a move is: the
same Blueprint in the new account, the database copied across, then the address switched. The files
do not move: both accounts use the same Wasabi bucket and the same `staging/` prefix. People keep
their passwords and two-step sign-in, because every row comes across.

**The two keys must be the same.** Copy `SECRET_KEY` and `DATA_ENCRYPTION_KEY` from the old
`ccp-api` > Environment. With another `DATA_ENCRYPTION_KEY`, stored phone numbers and email
addresses cannot be read. With another `SECRET_KEY` nothing fails, which is worse: the fingerprints
that find a phone number already registered stop matching, so the same person could be added
twice. The Blueprint therefore asks for `SECRET_KEY` instead of generating it, and the self-check
reports `SECRET_KEY_CHANGED` or `ENCRYPTION_KEY_WRONG` on **System status** when a copy's keys do
not fit its data.

Before the day (the live site keeps running):

1. New account: a payment method, and GitHub connected with access to this repository (Account
   Settings > Git Deployment Credentials). Without it a push does not deploy.
2. New > Blueprint > this repository, branch `main`. Render lists the five resources and asks for
   every value marked `sync: false`. Enter each from the old account's `ccp-api` > Environment (the
   list is above; `PUBLIC_APP_URL` stays `https://dubdesk.live`). Then compare the two Environment
   pages line by line: a value added by hand later (`ALERT_EMAIL`, for one) is not in the
   Blueprint and must be added by hand again.
3. Wait until all five are live and `https://<the new ccp-web>.onrender.com/health/live` answers
   (`/health/ready` is closed to the internet, so it says 403 from outside).
   Do not sign in there and do not create anything: its database is replaced on the day. Left
   alone it touches no stored file (the app only removes a file that one of its own database rows
   names).
4. The computer that will copy the database needs Python 3 and PostgreSQL 16's client tools
   (`pg_dump`, `pg_restore`, `psql`), and you need its public address (the copy goes through it,
   over TLS, and nothing is written to its disk).
5. Old account > `ccp-db` > Recovery: see that point-in-time recovery is offered. It is the way
   back if the old database is harmed.
6. A rehearsal with the real database and no downtime (recommended: it proves the copy works on
   Render itself and tells how long it takes). New account: **Suspend** `ccp-api` and
   `ccp-worker` and **leave them suspended until the window**. Then steps 4 to 6 of the window
   with `python deploy/render/copy_database.py --busy-ok` (the old site is still running). The
   comparison may name a few tables that changed meanwhile (sign-ins, sessions); that is expected.
   **Never let the new `ccp-api` or `ccp-worker` run on copied data while the old site is live:**
   two copies would work on the same files and fetch the same phone-call recordings. For the same
   reason, push nothing to `main` between the rehearsal and the window (whether a push starts a
   suspended service is not in Render's documentation), or keep the two close together.

The window (the site is offline; allow an hour):

1. Both accounts show the same commit as the last deploy.
2. Old account: **Suspend** `ccp-web` (the site goes offline), then `ccp-worker` and `ccp-api`.
   Work left half-done (a recording in processing, a call recording not fetched yet, an export) is
   picked up in the new account by the app's own recovery sweep.
3. New account: **Suspend** `ccp-api` and `ccp-worker`, so nothing uses the database while it is
   replaced.
4. On both `ccp-db`: Networking (Access Control) > add the computer's address as `<ip>/32`, nothing
   wider. Copy each one's **External Database URL** (Connect).
5. On that computer, in the repository:

   ```sh
   python deploy/render/copy_database.py
   ```

   It asks for the old address, then the new one (neither is shown), prints one line about each
   (tables, users, projects), and waits for the word `COPY`. After a rehearsal the new database
   holds the rehearsal's copy: add `--replace` (the word is then `REPLACE`). Check that FROM is
   the old database and TO the new one. It must end with
   `copy: all N tables match (rows and checksums)`. It
   refuses a target that already has projects (swapped addresses), two databases at different
   migrations, and a side the app is still connected to. If the copy fails, the new database is
   unchanged (one transaction) and the way back is step 2 undone: resume the old services.
   `python deploy/render/copy_database.py compare` compares again without copying.
6. Take the address off both allow lists again.
7. New account: **Resume** `ccp-api` and `ccp-worker`, then `ccp-api` > Manual Deploy > Deploy
   latest commit (its migrate step runs on the copied data). Before touching the address, sign in
   at `https://<the new ccp-web>.onrender.com` with your usual password and code: **System
   status** must say Ready, with nothing under **Needs attention**.
8. The address: old `ccp-web` > Settings > Custom Domains: delete `dubdesk.live` and
   `www.dubdesk.live`. New `ccp-web`: add both. At GoDaddy change `CNAME www` to the new
   `ccp-web-....onrender.com`; `A @ 216.24.57.1` is Render's address for every account (check it
   against what Render shows). Wait until Render says the domain is verified and its certificate
   issued.
9. Checks: OPERATIONS_RUNBOOK.md 2.3, and on **System status** nothing under **Needs attention**
   (in particular neither `SECRET_KEY_CHANGED` nor `ENCRYPTION_KEY_WRONG`). In the new `ccp-api` >
   Shell: `python -m app.cli verify-assets --deep 20` (every file the database knows is in the
   bucket) and, when `ALERT_EMAIL` is set, `python -m app.cli alert-test`.

Afterwards:

- The way back is only clean until people work on the new copy: resume the old services and put
  the address back. After that, going back means copying the other way (the same tool with the
  addresses swapped and `--replace`).
- Keep the old account suspended for a few days, then delete its services, the database last:
  Render keeps no backup of a deleted database. Whether a suspended service or database is still
  charged is not in Render's documentation: look at the old account's billing page.
- What does not come across: queued work and sign-in counters in Redis (the sweep sends waiting
  work again), Render's logs and metrics, and the old database's recovery history (the new one's
  starts on the day).
- Write the new `CNAME` target into this file and HANDOVER.md.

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
| `python -m app.cli storage-check` | at the first boot, after any storage change | Stores a small file and reads it back, opens its signed link over HTTPS and checks a tampered link is refused, streams a 34 MB file in parts as an export bundle goes, lists and deletes them, under `storage-check/`; each step `ok` or `FAILED`, exit code 1 when one fails (D-165). Locally SeaweedFS does not check signatures, so that one step fails there. On AWS S3 it ends with `bucket-check`'s step |
| `python -m app.cli bucket-check` | on AWS, after the bucket's settings or the server's role change | Only reads the bucket's settings: Block public access (all four), not public by its policy, HTTPS-only policy, default encryption, versioning, ACLs off, lifecycle rules (unfinished uploads, old versions); prints `ok` or each one to fix, or that the role may not read it; exit code 1 unless all are right. Nothing is stored. Not for Wasabi or SeaweedFS ("not checked") (D-189) |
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
