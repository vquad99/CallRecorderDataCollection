# Security audits

Newest first. What was changed for each finding: `docs/SECURITY_REMEDIATION.md`. The tools and
how to run them: `docs/SECURITY_TOOLS.md`. Production checks: `docs/PRODUCTION_READINESS.md`.

## 2026-12-15: follow-up audit (D-207, D-208)

**Code audited:** the changes since the audit of 2026-12-11 below (D-203 to D-206, `main` from
79ca9ea to 7d56578), by hand, and the whole repository again with the scanners, D-208's
unpushed files included. Asked for by the owner with the UI and accessibility audit (D-208).

### Result

No Critical or High finding. A review of the weekly updates and the monthly restore test (D-203
to D-205) found three Medium and one Low finding; all four were fixed in D-207 (pushed; CI run
49483834059 passed). D-206 adds no API route, and its messages name only the participants the
caller chose (CLAUDE.md rule 2). The UI changes of D-208 touch styles, one hook and tests only.

| ID | Severity | Finding | Status |
|---|---|---|---|
| F-11 | Medium | Package code run in the weekly `checks` could replace the patch the push job applies, and reach the key that pushes to `main` | Fixed, D-207 |
| F-12 | Medium | npm took the newest release, of any age, of a package a moved one newly needs | Fixed, D-207 |
| F-13 | Medium | The monthly restore test left a restored copy of the live data in a Docker volume | Fixed, D-207 |
| F-14 | Low | The restore test's database ran as root with Docker's default powers | Fixed, D-207 |

### Scans run

| Tool | What it checked | Result |
|---|---|---|
| gitleaks 8.30.1 | Every commit (176), and the files as they are now | No leak. The folder scan's 134 hits are all in `backend/.venv`, the installed packages, which git ignores |
| vibe-security-checker | Pattern scan of the working tree | 206 hits (40 critical, 159 high, 7 medium), all false alarms seen before: import paths taken for injection, test passwords and addresses, the blocklist in `passwords.py`, XML namespaces, SHA-1 in a test's WebSocket handshake, the service worker's `fetch`, CI's random admin password |
| vibe-security-checker `check_dependencies` | The packages in both lock files | No finding |
| npm audit | `frontend/package-lock.json` | 0 vulnerabilities |
| pip-audit | `backend/uv.lock` | No known vulnerability |
| Weekly CI scan (run 49377065690, 2026-12-14, 69649c3) | gitleaks, OSV-Scanner, Trivy, Semgrep, zizmor | 45 open alerts: the known and accepted ones (Terraform in `infra/aws`, F-9; Semgrep `avoid-sqlalchemy-text` on fixed SQL and `request-host-used`; Dockerfile HEALTHCHECK, DS-0026) and three new ones, none exploitable: zizmor `self-repository` (a style hint for `uses: ./.github/workflows/ci.yml`), Semgrep `uv-missing-dependency-cooldown` (uv's `exclude-newer` is set as a date that the weekly job moves, D-205), Semgrep `unsafe-add-mask-workflow-command` (CI masks its random per-run values before any use) |
| vibe-check `check.py` (live scan) | A local copy only: the production build under `vite preview`, and the API | 13 pass, 3 fail, 2 warn, 2 info. Pass: no `.env`, `.git` or listing served, no source maps, CORS refuses other origins, error pages say nothing inside, no API docs. Fail and warn: CSP, clickjacking, `nosniff`, Referrer-Policy: `vite preview` does not send nginx's headers. The live site's nginx sets them on every answer (`frontend/nginx.conf`: server level, `always`, no `add_header` in any `location` to drop them; CSP with `frame-ancestors 'none'`). CI runs that nginx and checks `nosniff` and the CSP on a built file (`ci.yml`, compose job); `test_security_review.py` checks HSTS; the API's own answers carry `nosniff` and `frame-ancestors 'none'` (`test_security_api.py`). The live site itself was not scanned (CLAUDE.md rule 10) |
| Independent review | D-203 to D-205 | F-11 to F-14 |
| Review by hand | D-206 | No finding |

### vibe-check's 17 areas

| Area | State | Evidence |
|---|---|---|
| 1. Secrets exposure | Sound | gitleaks over all history; the live scan served no `.env` or `.git`; secrets only in the server's `.env` |
| 2. Database access | Sound | The browser never reaches the database; every query runs in a service that checks the caller's projects |
| 3. Auth middleware | Sound | Every route takes `CurrentPrincipal`; `test_security_access.py`; D-206 adds no route |
| 4. Access control | Sound | Rights checked in the services; an object outside the caller's projects answers 404 (CLAUDE.md rule 1); D-206's messages name only the participants the caller chose |
| 5. Frontend secrets | Sound | No key in the build; no public source maps (live scan) |
| 6. SSRF | Sound | Outside calls go only to configured addresses; a recording only from `TXCONTACT_BASE_URL`, by a checked file name, redirects refused (`SECURITY.md` 5) |
| 7. CSRF | Sound | Every write sends the `X-CSRF-Token` header, which must equal the `csrf_token` cookie (`frontend/src/api/client.ts`); the session cookie is SameSite=Strict (`SECURITY.md` 1) |
| 8. Security headers | Sound by configuration | nginx sets them (above); the local scan cannot see them |
| 9. CORS | Sound | Other origins refused (live scan, page, assets and API) |
| 10. Rate limiting | Sound | nginx limits per address (`frontend/nginx.conf`); API limits per session, or per address when signed out; sign-in throttling (`SECURITY.md` 1 and 6) |
| 11. SQL injection | Sound | SQLAlchemy expressions and bound parameters; `text()` only for fixed SQL |
| 12. XSS | Sound | No raw HTML anywhere (CLAUDE.md rule 5); the guide's own Markdown reader keeps tags as text; CSP allows only this site's scripts |
| 13. Payment webhooks | Not applicable | No card payments; no incoming webhooks (`SECURITY.md` 5, D-101) |
| 14. File uploads | Sound | Only through `participants/documents.py`: type from the first bytes, content checks, size limits |
| 15. Error handling | Sound | Error pages say nothing inside (live scan); logs leave out secrets and query strings |
| 16. Password hashing | Sound | Argon2id with a salt per password (`SECURITY.md` 1); unchanged since 2026-12-11 |
| 17. Dependencies | Sound | npm audit, pip-audit, OSV-Scanner: nothing known; updates wait 7 days (D-205), indirect npm packages too since D-207 |

### Still open

- Everything under "Still open (not code)" of 2026-12-11 below.
- The owner, once: a restore test run by hand before D-207 may have left a volume with a copy of
  the data (`docs/SECURITY_REMEDIATION.md`, 2026-12-15).
- A live scan of the headers on the real site needs the owner's OK and a plan that does not load
  it (CLAUDE.md rule 10).

## 2026-12-11

**Code audited:** `main` at 32a7893 (D-201), plus the fixes made from this audit (D-202).
**Earlier audits:** `docs/SECURITY.md` sections 9 to 9k (the last full one, 2026-12-08, found no
Critical or High; every code item was fixed in D-187 to D-194). This audit builds on them: it
re-ran every automated scanner over the whole repository and its history, and reviewed by hand
the code changed since 2026-12-08 (D-195 to D-201).
**Fixes:** `docs/SECURITY_REMEDIATION.md`. **Tools:** `docs/SECURITY_TOOLS.md`.
**Production checks:** `docs/PRODUCTION_READINESS.md`.

### Result

No Critical, High or Medium finding. Three Low findings and one Info item were fixed (D-202),
each with a test. The remaining items are accepted by the owner, depend on the client, or concern
`infra/aws`, which the live server does not use.

| ID | Severity | Finding | Status |
|---|---|---|---|
| F-1 | Low | A moderator could see the code of another moderator's task that is with QC | Fixed, D-202 |
| F-2 | Low | The web container's nginx started as root | Fixed, D-202 |
| F-3 | Low | Practice mode let same-site requests outside the API through, with the user's session | Fixed, D-202 |
| F-4 | Info | The sign-in page in Practice mode had no practice bar | Fixed, D-202 |
| F-5 | Info | Two old test values in git history were not in `.gitleaksignore`; CI scans only new commits | Fixed: ignored with reasons; weekly full-history scan |
| F-6 | Info | Dependabot took releases on day one; CI had no concurrency limit | Fixed, D-202 |
| F-7 | Info | The user guide file is readable without signing in | Accepted by the owner, 2026-12-11 |
| F-8 | Info | The public repository names the client and its phone-system tenant | Owner's decision |
| F-9 | Info | `infra/aws` Terraform hardening notes | Open, for when Terraform is applied |
| F-10 | Info | PDF page counts are not checked; an address proof counts in every project | By design (D-196, D-200) |

### What the platform is (repository assessment)

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, Redis (queues, rate
  limits), worker processes for recordings and exports. Code in `backend/app/modules/*`.
- **Frontend:** React 19, TypeScript (strict), Vite, served by nginx with a strict CSP. Practice
  mode runs a fake backend inside the browser (D-198).
- **Sign-in:** email and password, server sessions in cookies (HttpOnly, Secure, SameSite),
  CSRF double-submit plus `Sec-Fetch-Site`, two-step sign-in (TOTP) required for admins,
  lockouts and rate limits (`docs/SECURITY.md` 1).
- **Access:** roles (Super Admin, Project Admin, Moderator, QC Executive, SQC, Client Viewer)
  scoped per project; every service checks the caller's projects; foreign ids answer 404.
  Isolation is in the application, not PostgreSQL row-level security (by design, `SECURITY.md`
  2). `backend/tests/test_security_access.py` calls every route as every role.
- **Data:** emails and phone numbers encrypted (Fernet, `DATA_ENCRYPTION_KEY`); recordings and
  documents in S3 through short-lived signed links; uploads checked by content (PDF, JPEG, PNG),
  size and optionally ClamAV.
- **Outside services:** TxContact (phone calls), SMTP (email), AWS S3.
- **Hosting:** one EC2 server built by hand: Caddy (HTTPS) → nginx (`web`) → FastAPI (`api`),
  workers, Redis and PostgreSQL in Docker (`deploy/aws`). Nightly database dump to S3. The
  Terraform in `infra/aws` describes a fuller set-up and is not applied.
- **Delivery:** GitHub Actions (`ci.yml`: repo rules, gitleaks, lint, types, tests, pip-audit,
  npm audit, Playwright journeys, container start-up, the AWS stack behind HTTPS). The server
  deploys a commit only after every CI run of its push passed (D-188). Dependabot weekly.
- **Agent instructions:** none in the repository before this audit; now `CLAUDE.md` and the
  `security-scan` skill (`docs/AGENT_SKILLS.md`).

### Scans run (all on 2026-12-11, on an exact copy of 32a7893 unless noted)

| Tool | What it checked | Result |
|---|---|---|
| gitleaks 8.30.1 | Every commit of every branch (191) | 2 hits, both old test values (F-5); none real |
| OSV-Scanner 2.7.1 | `backend/uv.lock` (87 packages), `frontend/package-lock.json` (387) | No known vulnerability |
| Trivy 0.77.0 | Packages, Dockerfiles, compose, Terraform | No vulnerable package; F-2; Terraform notes (F-9) |
| Semgrep 1.189.0 (373 rules) | Python, TypeScript/React, OWASP Top 10, Dockerfiles, workflows, secrets | 29 hits; none real in app code (false alarms listed in `.claude/skills/security-scan`) |
| zizmor 1.33.1 | `.github/` | No injection or permission issue; F-6 (fixed: 0 findings now) |
| Checkov 3.4.14 | Terraform, Dockerfiles, GitHub Actions | Actions 200/200 pass; F-2; Terraform notes (F-9) |
| vibe-security-checker (9623c95) | Pattern scan, dependency check, git history | 205 + 75 hits, all false alarms (import paths, test values) |
| Independent code review | D-195 to D-201 (uploads, Practice, Guide renderer, settings) | F-1, F-3, F-4, F-7, F-10 |
| CI (run 48489522062 on 32a7893) | gitleaks on the push, pip-audit, npm audit (moderate), all tests | Passed |

**Not run:** a live scan of security headers, CORS and cookies (vibe-check `check.py`). It must
never target dubdesk.live; a local copy behind nginx was blocked by this machine's permission
check, so it was not run. The nginx configuration that sets the headers is covered by tests
(`backend/tests/test_caddy_front.py` and the CI stack). Also not done: DAST (OWASP ZAP), a manual
penetration test, a restore rehearsal.

### Findings

#### F-1 (Low): another moderator's task code with QC — fixed
- **Where:** `backend/app/modules/participants/documents.py`, `listing()` and `_in_qc()` (added
  by D-201).
- **What:** the Documents window says which task holds a signed consent form at QC. For a
  moderator who could otherwise upload, it listed every task with the person at Audio QC,
  including other moderators' tasks, which moderators cannot open.
- **Impact:** a moderator learns another task's code and that it is with QC. A code opens
  nothing (routes take ids; task lists are limited to the caller's own), but it breaks the rule
  that answers name only what the caller may see.
- **Evidence:** moderator `mod2` with an assigned task and person A; `mod`'s task with A at
  Audio QC; `mod2`'s documents answer listed `mod`'s task code.
- **Fix:** a moderator gets only the codes of tasks they moderate; the others are counted
  (`consent_form_held_by_other_tasks`) and shown as "another task with this person". Test:
  `test_a_moderator_is_told_of_another_moderators_task_with_qc_without_its_code`.

#### F-2 (Low): web container's nginx as root — fixed
- **Where:** `frontend/Dockerfile` (no `USER`), `deploy/aws/docker-compose.yml` (`cap_add`).
- **What:** nginx's main process ran as root, with three Linux powers kept to hand its workers
  to the `nginx` user. The container faces the internet (behind Caddy).
- **Impact:** a flaw in nginx would run with root's rights inside the container (limited by
  `cap_drop`, `no-new-privileges` and the container's isolation).
- **Fix:** the image runs as `nginx` from the start; compose keeps no powers. Tests:
  `test_web_and_caddy_hold_only_the_powers_they_use`; a CI step checks the uid of the running
  nginx in the AWS stack.

#### F-3 (Low, latent): Practice let same-site requests through — fixed
- **Where:** `frontend/src/features/practice/install.ts`.
- **What:** Practice answers `/api` and `/health` itself and refuses other sites, but passed any
  other request to this site to the network with the user's cookies.
- **Impact:** none today (every API call starts with `/api`). If the API were ever given a path
  prefix on the same site, Practice would reach the real API with the real session.
- **Fix:** only `GET`/`HEAD` of the page's own files (`/assets/`, `/guide/`, `/practice/`) pass,
  without cookies; everything else is refused. Test in `practice.test.tsx`.

#### F-4 (Info): no practice bar on the sign-in page — fixed
Nothing typed there was sent (the fake backend answered), but the page looked real. The bar now
shows there too. Test in `practice.test.tsx`.

#### F-5 (Info): old test values in git history
`gitleaks git` over all history found a Fernet key in `backend/tests/test_render_blueprint.py`
(commit 88c0e4f, a test of the Render settings) and the browser journeys' user password in
`frontend/journeys/support.ts` (70d5aa7). Both are test-only, gone from the current code, and
appear in no other file. CI's gitleaks checks only each push's new commits, so it never saw them.
Added to `.gitleaksignore` with the reason; the weekly workflow now scans all history.

#### F-6 (Info): update and CI settings — fixed
Dependabot now waits 7 days after a release (hijacked releases, like Trivy's in March 2026, are
usually pulled within days). CI has a concurrency group: a pull request's new push replaces its
running checks; pushes to `main` each keep their run, as the deploy needs. Since D-203 Dependabot
opens no pull requests (one branch, `main`); versions move by hand.

#### F-7 (Info): the user guide is public — accepted
`/guide/user-guide.md` and its pictures load without signing in; the Guide page needs a sign-in
and filters by role only on screen. The text holds no secrets, but shows admin steps and lockout
limits. The repository is public, so the same text is on GitHub. Accepted by the owner.

#### F-8 (Info): the client is named in the public repository
The client's name and its TxContact tenant appear in configuration defaults, examples, docs and
tests (26 places). No secret; it shows who the client is. The owner decides whether to replace
them with neutral names.

#### F-9 (Info): `infra/aws` Terraform notes
Trivy and Checkov list: CloudTrail and log groups without customer-managed KMS keys, no access
logging or versioning on the audit bucket, an unencrypted alarm topic, RDS without IAM
authentication or query logging, egress to any address on ports 22, 80, 443 and 587 (D-194
already limited it to those). None applies to the live server today; review them before
`terraform apply`.

#### F-10 (Info): by design
A PDF's page count is not checked (QC checks the form, D-196). An address proof belongs to the
person, so one uploaded where one page was enough also counts in a project that asks for two
(D-200).

### Coverage by area

Mapped to OWASP ASVS 5.0 chapters (a guide for coverage, not a certified ASVS assessment) and
the OWASP Web Security Testing Guide (WSTG) categories.

| Area | ASVS / WSTG | State | Evidence |
|---|---|---|---|
| Authentication, sessions | V6, V7 / ATHN, SESS | Sound | `SECURITY.md` 1, 9g; `test_security_auth.py` |
| Authorization, privilege, IDOR | V8 / ATHZ | Sound after F-1 | `test_security_access.py`; review |
| SQL and other injection | V1, V2 / INPV | Sound | Semgrep; bound parameters only |
| XSS, CSRF, SSRF | V3, V4 / CLNT, INPV | Sound | CSP; no raw HTML; CSRF on every write; outside calls go only to fixed configured addresses |
| API security, rate limits | V4 / APIT, BUSL | Sound | nginx and API limits (`SECURITY.md` 6) |
| Database and tenant isolation | V8, V13 | Sound (application level) | project filter in every service; app role |
| Files and storage | V5 / BUSL-09 | Sound | content checks, signed links; M2 open (below) |
| Secrets | V13 / CONF | Sound | gitleaks history; `.env` only; log redaction |
| Dependencies | V15 | Sound | OSV, pip-audit, npm audit; versions moved by hand (D-203) |
| Containers and infrastructure | V13 / CONF | Sound after F-2 | Trivy, Checkov; F-9 for Terraform |
| GitHub Actions | V15 | Sound | zizmor 0 findings; pinned actions |
| CORS, headers | V3, V13 / CONF | Sound by configuration | nginx config tests; live scan not run |
| Logging, sensitive data | V14, V16 / ERRH | Sound | no query strings in logs; secrets redacted |
| Payments, webhooks | — | Not applicable | no payments; no inbound webhooks (`SECURITY.md` 5) |
| Backup and recovery | — | Partly verified | nightly dump verified; restore not rehearsed (since D-204: a dump is restored monthly into a throwaway database) |

### Still open (not code)

- **M2 (2026-12-08):** the client must add 7 read rights on its bucket to the server's role, so
  the app can check the bucket's settings (`docs/DEPLOYMENT_AWS.md` 4.1).
- **M3 rest:** the API and the workers share the server's AWS role.
- **L11:** retention is off on the live site; switching it on deletes files and needs the
  owner's OK.
- **Live header scan, DAST, restore rehearsal:** see `docs/PRODUCTION_READINESS.md`.
