# Handover and operations

Everything needed to run, change and hand over the live system. Last updated 2026-12-01.
For how people use the app see [USER_GUIDE.md](USER_GUIDE.md); for testing see
[TESTING_GUIDE.md](TESTING_GUIDE.md); for the full engineering record see the other files in
`docs/` (list at the end).

## 1. What is live

| Item | Value |
|---|---|
| Address | https://dubdesk.live (www.dubdesk.live redirects to it) |
| Release | Phase 1: face-to-face recording, consent, automatic audio check, human QC, dashboards. Phone calls through TxContact are built but no real call has been made yet |
| Mode | One hosted copy for testing and real work, `APP_ENV=production` (D-081) |
| Code | GitHub `vquad99/CallRecorderDataCollection`, branch `main` |
| Owner's local copy | Mac `quads`: `~/Desktop/conversation-collection-platform` |

## 2. Hosting (Render, Singapore)

Render account: dubdesk workspace. Blueprint **`ccp-staging`** (manual sync) built from
`render.yaml`.

Moving to AWS (D-132): one server in the client's account in Mumbai, procedure in
`DEPLOYMENT_AWS.md`. Written, not done yet; until the move, Render is the live copy.

| Service | Type | What it does |
|---|---|---|
| `ccp-web` | Web service (public) | nginx: serves the app and forwards `/api` to the API. Custom domains attached here. |
| `ccp-api` | Private service | The FastAPI application. Runs `python -m app.cli prepare-deploy` before each deploy (migrations, first Super Admin). |
| `ccp-worker` | Background worker | Celery: turns uploads into delivery files and runs the automatic audio check. Settings copied from `ccp-api`. |
| `ccp-redis` | Key Value (Valkey 8, private) | Work queue and shared sign-in limits. `noeviction`. |
| `ccp-db` | PostgreSQL 16 (private) | All data. |

The same Render account also holds `dubdesk`, `dubdesk-transcriber` and a `dubdesk` database
(Oregon). They are **not** part of this system.

**How code goes live.** Push to `main` → GitHub Actions CI runs every check → only when all of them
pass, Render deploys by itself (`autoDeployTrigger: checksPass`, D-187; about 25 minutes after the
push) (`ccp-web` when `frontend/**` changed, `ccp-api` and `ccp-worker` when `backend/**` changed).
A commit whose CI fails is never deployed.
Database migrations run in the pre-deploy step. A change to `render.yaml` itself needs
**Render → Blueprints → ccp-staging → Manual sync**.

**Logs.** Render dashboard → service → Logs. With a Render API key:
`GET https://api.render.com/v1/logs?ownerId=<workspace>&resource=<service id>`.

**One-off commands** (for example creating accounts outside the UI) run as Render one-off jobs on
`ccp-api`: `POST /v1/services/<ccp-api id>/jobs` with a `startCommand`. Render runs the command
without a shell (arguments split on spaces).

## 3. Settings on `ccp-api`

Values marked secret are entered in the Render dashboard (Environment), never in `render.yaml`.
Render asks for `sync: false` values only when a Blueprint is first created and ignores them on
later syncs.

| Key | Value / where it comes from |
|---|---|
| `APP_ENV` | `production` |
| `PUBLIC_APP_URL` | `https://dubdesk.live` (links in emails use it) |
| `DATABASE_URL`, `REDIS_URL` | Linked by Render from `ccp-db` / `ccp-redis` |
| `SECRET_KEY` (secret) | Entered once (D-169). Phone-number fingerprints are made with it: a copy that takes over this data (another account, a restore) needs the **same** value, or numbers already registered stop being recognised. Keep a copy with the encryption key. |
| `DATA_ENCRYPTION_KEY` (secret) | Fernet key that encrypts participant phone numbers and emails. **Losing it makes them unreadable.** |
| `STORAGE_*` | Wasabi: endpoint `https://s3.ap-southeast-1.wasabisys.com`, bucket `callrec57`, prefix `staging/`, keys (secret) |
| `EMAIL_BACKEND`, `SMTP_*`, `EMAIL_FROM` | `smtp`, `smtp.resend.com`, port 587, user `resend`, password = Resend API key (secret), `Conversation Collection <no-reply@dubdesk.live>` |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` (secret) | First Super Admin, created once by `prepare-deploy` |
| `ALLOW_DEMO_SEED` | `false` (demo accounts are never created in production) |
| `TXCONTACT_DIALER_USERNAME`, `TXCONTACT_DIALER_PASSWORD` (secret) | TxContact dialer login (D-101). Empty: phone calls show "Not configured". The worker copies them from `ccp-api`. |
| `TXCONTACT_RECORD_USER`, `TXCONTACT_RECORD_PASSWORD` (secret) | TxContact recording-service login (may differ from the dialer's) |
| `TXCONTACT_BASE_URL`, `TXCONTACT_CAMPAIGN_REF`, `TXCONTACT_ATTACH_CAMPAIGN_REF` | `https://amber.txcontact.com`, `dc-new-call` (rings A), `dc-attach-call` (rings B into the call, D-111) |
| `TXCONTACT_CLOCK_AHEAD_MINUTES` | `330`: how many minutes TxContact's recording times run ahead of the real time (D-131). The platform moves every TxContact time back by this much and searches TxContact's own dates. Default 0; from -1440 to 1440. Set the same on the API and the worker |
| `TELEPHONY_FETCH_MINUTES`, `TELEPHONY_FIRST_LOOK_SECONDS`, `TELEPHONY_MAX_CALLS_PER_TASK_PER_HOUR` | Optional; defaults 60, 30 and 6. Closed calls are fetched by the recovery sweep: `RECOVERY_INTERVAL_SECONDS` must not be 0 |

The application refuses to start in production without real email, Redis, an https address and
storage keys (`backend/app/core/config.py`).

## 4. Domain, email and storage

**Domain `dubdesk.live`** (GoDaddy, registered 2026-11-10). DNS records:

| Type | Name | Value | For |
|---|---|---|---|
| A | @ | 216.24.57.1 | Render (website) |
| CNAME | www | ccp-web-5mws.onrender.com | Render (www redirect) |
| TXT | resend._domainkey | `p=MIGf…` (DKIM key from Resend) | Email signing |
| MX | send | feedback-smtp.ap-northeast-1.amazonses.com (priority 10) | Email bounces |
| TXT | send | `v=spf1 include:amazonses.com ~all` | Email sender check |
| CNAME | rsend | send.forge.rmta.net | Resend |

**Email**: Resend, domain `dubdesk.live` verified 2026-11-10 (region ap-northeast-1). The app sends
invitations, password resets and consent links only. Resend's dashboard shows every email sent.

**Files**: Wasabi bucket `callrec57`, region ap-southeast-1, everything under the `staging/` prefix
(kept when this copy became the only one, because every stored file lives there). The browser
uploads through the API; the bucket needs no CORS rules.

## 5. Secrets: where they are

Kept on the owner's Mac (`quads`) in `~/.config/ccp/` (folder mode 700, files mode 600). Never in
the repository.

| File | What it is |
|---|---|
| `render_data_encryption_key` | `DATA_ENCRYPTION_KEY` (keep a second copy in a password manager) |
| `wasabi_credentials.csv` | Wasabi access key and secret |
| `resend_api_key` | Resend API key (also the SMTP password) |
| `render_api_key` | Render API key (read logs, run one-off jobs) |
| `test_accounts.txt` | Passwords of the four test accounts |

**Rotate before or at handover**: the Resend, Render and Wasabi keys were shared in chat during
setup. After rotating the Resend key, update `SMTP_PASSWORD` on `ccp-api`; after rotating Wasabi
keys, update `STORAGE_ACCESS_KEY_ID` / `STORAGE_SECRET_ACCESS_KEY`.

**Rotating `DATA_ENCRYPTION_KEY`** (do this at handover, so no earlier holder of the key can read
phone numbers or emails in a database copy): make a new key with
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`, set
`DATA_ENCRYPTION_KEY` on `ccp-api` to `NEW_KEY,OLD_KEY` (new first), let it deploy, run the one-off
job `python -m app.cli rotate-keys`, then set `DATA_ENCRYPTION_KEY` to `NEW_KEY` alone (D-088).

**First admin**: every deploy creates the `ADMIN_EMAIL` account only while no active Super Admin
exists, so renaming or removing that account later is safe. `ADMIN_PASSWORD` can be cleared after
the first deploy.

## 6. Accounts on the live system

| Account | Role | Notes |
|---|---|---|
| The owner's Gmail address | Super Admin | Owner; created by `prepare-deploy` |
| Test Project Admin account | Project Admin | Test account; disabled 2026-12-09 |
| Test Moderator account | Moderator | Test account; disabled 2026-12-09 |
| Test QC Executive account | QC Executive | Test account; disabled 2026-12-09 |
| Test Client Viewer account | Client Viewer | Test account; disabled 2026-12-09 |

The sign-in addresses are kept with the passwords in the private handover notes, not in this
public repository (security audit 2026-11-23, D-160).

The four test accounts and project `TEST` ("Test project", face-to-face, Active) were created on
2026-11-10 by a one-off job on `ccp-api` (the audit log shows "Platform / anonymous" as who, with
the note "test account"). Their passwords were set as hashes; the plain passwords are only in the owner's
`test_accounts.txt`. `@dubdesk.live` has no mailbox, so these accounts cannot reset their own
password. The owner disabled all four under **Users** on 2026-12-09 (security audit 2026-12-08,
L10: they signed in with a password only); **Enable** them there to test again.

Real users are added by the Super Admin under **Users** and set their own password from the
invitation email.

## 7. Health checks

- **System status** page (Super Admin): database, redis and storage reachable.
- `https://dubdesk.live/api/v1/version` returns the version and `"environment":"production"`.
- Render shows each service as Deployed / Available.
- The worker's log shows `celery@… ready` after each deploy.

## 8. Running costs (monthly, provider prices read 2026-11-11)

| Item | Cost |
|---|---|
| Render: 3 starter services (web, API, worker) | USD 21 |
| Render: Key Value starter | USD 10 |
| Render: Postgres basic-256mb | USD 6 + USD 0.30 per GB |
| Wasabi storage | Per Wasabi's bill |
| Resend | Free tier at current volume |
| GoDaddy domain | Yearly, per GoDaddy's bill |

## 9. Open items

| Item | Status |
|---|---|
| Phone-call recording | Built through TxContact (D-101, D-111, D-133) and tested against a stand-in; no real call made yet. Make one test call before real work (TESTING_GUIDE.md, phone-call test) |
| Exports | Project **Export** tab: audio, metadata, both (ZIP with manifest) or progress report (CSV) (D-094); participant minutes CSV, payable = half of approved (D-095) |
| Backups to a separate bucket | Open (B-14): needs a second Wasabi bucket with its own keys |
| Two-step sign-in compulsory for admins | Done: required for Super Admin and Project Admin (D-106, B-15 resolved) |
| Consent rules and real consent wording | Rules decided: consent comes from the participant's own form, counts at once and cannot be withdrawn, and nothing is recorded until both agreed (D-119, D-127, D-129). The real consent wording per project is still open (B-16) |
| File retention deletion | Ready, off by default (D-155): with `RETENTION_SWEEP_ENABLED=true` the web processes apply the retention rules once an hour, to files of closed tasks only. **To turn it on**: the owner checks the live projects' Retention tabs (or `SELECT p.code, r.asset_kind, r.retain_days FROM project_retention_rules r JOIN projects p ON p.id = r.project_id`), then sets `RETENTION_SWEEP_ENABLED=true` on `ccp-api`. The first sweep deletes every file of a closed task past its rule. |
| Exports queue | Export bundles go to the queue `EXPORTS_QUEUE` names, Celery's default queue unless it is set (DEPLOYMENT.md). Render's `ccp-worker` takes `-Q celery,exports` (render.yaml), so either works; Docker Compose and AWS set `EXPORTS_QUEUE=exports` and run `exports-worker` (D-155) |
| Install as an app (PWA) | Built (D-110): **My account → Install the application**. Not yet tried by a person on a computer or a phone |
| Transcription | Not started |

## 10. Handing the code and system over

1. Transfer the GitHub repository (or add the new owner as admin).
2. Transfer or re-create the Render workspace, the GoDaddy domain, the Resend account and the
   Wasabi bucket; or point them at the new owner's accounts.
3. Rotate every key in section 5 and update the matching Render settings.
4. Hand over `DATA_ENCRYPTION_KEY` securely together with the database.
5. Disable the test accounts.
6. The new team starts from `README.md` (local setup and checks) and this file.

### Keeping the Guide and Practice current

The in-app **Guide** (D-197) and **Practice** (D-198) show the platform as it is, so a change
people see is not done until both follow it:

1. Change `docs/USER_GUIDE.md`, then run `npm run guide:sync` in `frontend/` (a test fails
   while the in-app copy differs). A new `##` heading also gets its roles in
   `frontend/src/features/guide/sections.ts` (a test fails until it has them).
2. A new or changed server rule, message or screen that Practice uses: change the practice
   answers (`frontend/src/features/practice/backend.ts`) and sample data (`world.ts`) to match;
   `backend.test.ts` and the `practice.spec.ts` journey show what still works.
3. A screen shown in the guide's pictures changed: run `npm run guide:screenshots` (it needs no
   backend), look at the pictures in `frontend/public/guide/`, and commit them.

## Other documents

| File | What it holds |
|---|---|
| `REQUIREMENTS.md`, `REQUIREMENT_TRACEABILITY.md`, `REQUIREMENTS_CHECKLIST.md` | Every requirement, where it is built and tested |
| `ARCHITECTURE.md`, `TECH_STACK.md` | How the system is built; pinned versions |
| `DATABASE.md`, `API_CONTRACT.md` | Tables and API endpoints |
| `AUDIO_SPECIFICATION.md` | Audio formats and quality rules |
| `SECURITY.md`, `SECURITY_AUDIT.md`, `SECURITY_REMEDIATION.md`, `SECURITY_TOOLS.md` | Security design and reviews; each audit with scanners, its fixes and its tools |
| `DESIGN_SYSTEM.md`, `UI_UX_AUDIT.md`, `ACCESSIBILITY_AUDIT.md`, `VISUAL_QA.md` | The screens' design rules; their UI, accessibility (WCAG 2.2 AA) and browser checks |
| `TEST_PLAN.md`, `evidence/` | Tests and their results |
| `DEPLOYMENT.md` | Environments and deployment details |
| `DEPLOYMENT_AWS.md` | The move to AWS and daily running there (D-132) |
| `OPERATIONS_RUNBOOK.md` | Rollback, disaster recovery and what to do when something is wrong |
| `DECISIONS.md` | Every decision and open question (B-items) |
| `BUILD_STATUS.md` | What is built, per module |
| `TELEPHONY_PROVIDER_EVALUATION.md`, `integrations/` | Phone provider research; what each provider's documentation says (TxContact chosen, D-101) |
| `RUNBOOK_SOURCE.md` | The build runbook the work follows, copied verbatim |
