# Conversation Collection Platform

Web application for collecting two-person conversation recordings with participant consent, an
automatic audio quality check and human QC.

Status: **Phase 1 live** at **https://dubdesk.live**: face-to-face recording in the browser,
participants and consent by email, tasks, automatic audio check, QC decisions, downloads with the
consent record and a details file, project exports (audio, metadata, both, progress report),
dashboards per role, audit log, install as an app. Phone calls through TxContact are built but no
real call has been made yet; transcription is not built. See
[docs/BUILD_STATUS.md](docs/BUILD_STATUS.md) for the module-by-module state, and
[Documentation](#documentation) below for every document.

## Layout

```
backend/      FastAPI application, Alembic migrations, pytest tests
frontend/     React + TypeScript (Vite), Vitest and Playwright tests, browser journeys
infra/        Docker Compose for local services, backup scripts, AWS Terraform (infra/aws/)
deploy/aws/   the AWS server's own files (D-132)
deploy/render/  the database copy for a move to another Render account (D-169)
render.yaml   the live copy on Render
tools/        repository checks used by CI
docs/         documentation (below)
```

## Prerequisites

Python 3.12, [uv](https://docs.astral.sh/uv/) 0.13.9, Node.js 22, Docker with Compose v2, make.

## First-time setup

```bash
cp .env.example .env          # then replace every change-me value
make install                  # backend (uv, frozen lockfile) + frontend (npm ci)
make deps-up                  # PostgreSQL, Redis, local S3 storage in Docker
make migrate                  # apply database migrations
make seed-dev                 # optional: one demo account per role (password = DEMO_PASSWORD)
```

`make key` prints a value for `DATA_ENCRYPTION_KEY`. Development email (invitations, password
resets) is written as files to `EMAIL_FILE_DIR` instead of being sent.

## Run

```bash
make backend                  # API on http://127.0.0.1:8000  (health: /health/ready)
make worker                   # background jobs (recordings, emails, exports); needed while REDIS_URL is set
make frontend                 # UI on http://localhost:5173 (proxies /api and /health to the API)
```

Or the whole stack in containers: `make up` (UI on http://127.0.0.1:8080), `make down` to stop.

## Checks

```bash
make check                    # repo rules + backend (format, lint, types, tests) + frontend (format, lint, types, tests, build)
make e2e                      # browser test (PW_CHANNEL=chrome uses an installed Chrome)
make journeys                 # user journeys against a running backend (frontend/journeys/README.md)
```

Backend database tests need `TEST_DATABASE_URL` pointing at a database whose name ends in `_test`
(`.env.example` has one; `make deps-up` creates it). Without it they are skipped locally and reported
as skipped; CI sets `REQUIRE_DB_TESTS=1`, which turns a missing test database into a failure.

## Secrets

Never commit `.env`, credential files or keys. `.env.example` holds names and safe example values only.

## Documentation

Everything is in [`docs/`](docs/). The documents cite decisions as D-numbers and open questions as
B-numbers; both are in DECISIONS.md (last group).

### Using the portal (staff and the client)

| Document | For |
|---|---|
| [USER_GUIDE.md](docs/USER_GUIDE.md) | How each role uses the portal, screen by screen, in plain language |
| [TESTING_GUIDE.md](docs/TESTING_GUIDE.md) | A step-by-step test of the live site, with what you should see after each step |

### Running the live system

| Document | For |
|---|---|
| [HANDOVER.md](docs/HANDOVER.md) | What is live: hosting, domain, email, storage, where secrets are kept, accounts, costs, open items, handover steps |
| [DEPLOYMENT.md](docs/DEPLOYMENT.md) | Environments, the Render set-up and its settings, moving it to another Render account, operations commands, background queues |
| [DEPLOYMENT_AWS.md](docs/DEPLOYMENT_AWS.md) | Moving the live copy to the client's AWS account and running it there (written, not done yet) |
| [OPERATIONS_RUNBOOK.md](docs/OPERATIONS_RUNBOOK.md) | Rollback, disaster recovery, and what to do when an alert or incident comes |

The AWS files have their own notes: [deploy/aws/README.md](deploy/aws/README.md) (the server) and
[infra/aws/README.md](infra/aws/README.md) (Terraform).

### Developing

| Document | For |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the system is built: modules, repository layout, permission matrix, telephony, storage, jobs |
| [TECH_STACK.md](docs/TECH_STACK.md) | Pinned versions of every package and image (CI checks them against the lockfiles) |
| [DATABASE.md](docs/DATABASE.md) | Tables, columns and what each migration changed |
| [API_CONTRACT.md](docs/API_CONTRACT.md) | Every API endpoint: who may call it, what it answers, its errors |
| [AUDIO_SPECIFICATION.md](docs/AUDIO_SPECIFICATION.md) | Audio formats, conversion and the automatic quality check |
| [TEST_PLAN.md](docs/TEST_PLAN.md) | Test layers, audio fixtures, gate checklists and the test catalogue |
| [TELEPHONY_PROVIDER_EVALUATION.md](docs/TELEPHONY_PROVIDER_EVALUATION.md) | Phone providers compared, and why TxContact |
| [integrations/](docs/integrations/README.md) | What each provider's own documentation says: [TxContact](docs/integrations/txcontact/API_NOTES.md) (in use), [Exotel](docs/integrations/exotel/API_NOTES.md) (replaced), [Kathbath](docs/integrations/kathbath/RESEARCH.md) (collection practice) |

How to run the browser journeys: [frontend/journeys/README.md](frontend/journeys/README.md).

### Design and accessibility

| Document | For |
|---|---|
| [DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) | Colours, type, spacing, focus, icons and parts, with the contrast each colour reaches |
| [UI_UX_AUDIT.md](docs/UI_UX_AUDIT.md) | Problems found on the screens, by page, and what was changed |
| [ACCESSIBILITY_AUDIT.md](docs/ACCESSIBILITY_AUDIT.md) | The WCAG 2.2 AA check: how to run it, results by criterion, what was not checked |
| [VISUAL_QA.md](docs/VISUAL_QA.md) | The browser checks at each screen width and what they showed |

### Requirements and progress

| Document | For |
|---|---|
| [REQUIREMENTS.md](docs/REQUIREMENTS.md) | Every requirement, with its source |
| [BUILD_STATUS.md](docs/BUILD_STATUS.md) | What is built and tested, per module and per requirement, with evidence in `docs/evidence/` |
| [REQUIREMENTS_CHECKLIST.md](docs/REQUIREMENTS_CHECKLIST.md) | Each requirement's state in plain words (generated from BUILD_STATUS.md; do not edit by hand) |
| [REQUIREMENT_TRACEABILITY.md](docs/REQUIREMENT_TRACEABILITY.md) | Where each requirement was planned to be built and tested (the Phase 0 map) |
| [RUNBOOK_SOURCE.md](docs/RUNBOOK_SOURCE.md) | The build runbook the work follows, copied verbatim |

### Security and decisions

| Document | For |
|---|---|
| [SECURITY.md](docs/SECURITY.md) | Security design, every security review and its fixes, open questions |
| [SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md) | Each audit with scanners, newest first: what ran, what it found ([fixes](docs/SECURITY_REMEDIATION.md), [tools](docs/SECURITY_TOOLS.md)) |
| [DECISIONS.md](docs/DECISIONS.md) | Every decision (D-numbers), open questions (B-numbers) and the provider documentation log |
