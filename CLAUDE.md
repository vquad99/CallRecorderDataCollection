# Working in this repository (for AI coding agents and people)

Conversation Collection Platform: FastAPI + SQLAlchemy + PostgreSQL backend (`backend/app`),
React 19 + TypeScript frontend (`frontend/src`), nginx and Caddy in front, files in S3. The live
site (dubdesk.live) runs on one AWS server built by hand (`deploy/aws`); `infra/aws` (Terraform)
is not applied there. Start with `docs/ARCHITECTURE.md`, `docs/SECURITY.md` and
`docs/DECISIONS.md`.

## Checks

- Everything CI runs: `make check` (repo rules, backend ruff + mypy + pytest, frontend eslint +
  tsc + prettier + vitest + build). Backend tests need PostgreSQL (`TEST_DATABASE_URL`).
- Browser journeys: `frontend/journeys` (Playwright); see `docs/TESTING_GUIDE.md`.
- Security scans: the `security-scan` skill in `.claude/skills/` and `docs/SECURITY_TOOLS.md`.
  CI also runs them weekly (`.github/workflows/security-scan.yml`, report only).

## Secure coding rules

1. **Access.** Every route takes the caller (`CurrentPrincipal`) and checks rights in the
   service through the existing helpers (`can_in_project`, `participants.get_in_project`,
   `get_manageable`, `documents.access`). An object outside the caller's projects answers 404.
   A new route gets a row in `backend/tests/test_security_access.py`.
2. **Say only what the caller may see.** Error messages and extra fields must not name tasks,
   people or projects the caller cannot open (D-202: no other moderator's task code).
3. **SQL.** SQLAlchemy expressions and bound parameters only. `text()` only for fixed SQL with
   no outside value in it.
4. **Uploads.** Only through `participants/documents.py`: type from the first bytes,
   `filecheck.check_document`, size limits in the API and in `frontend/nginx.conf`.
5. **Browser.** No `dangerouslySetInnerHTML` or `innerHTML`. The CSP allows only this site's
   scripts: no inline scripts, no new outside origin without changing `frontend/nginx.conf` and
   `docs/SECURITY.md`. Writes go through `frontend/src/api/client.ts` (CSRF header), never a raw
   `fetch`.
6. **Secrets.** None in code, tests or docs: tests make their own per run, the server reads them
   from its `.env`. Logs leave out secrets (`secret_values`) and query strings (one-time tokens).
7. **Personal data.** Emails and phone numbers are stored encrypted (the `*_enc` columns); add no
   plain copy. Retention deletes files: never switch `RETENTION_SWEEP_ENABLED` on without the
   owner's written OK.
8. **Dependencies.** No new package without the owner's OK. Lock files stay committed. Every
   Tuesday `updates.yml` moves npm and Python packages within their major version, 7 days after
   release, and pushes to `main` only if every CI check passed (D-205); newer majors, images and
   actions move by hand, also 7 days after release. Dependabot opens no pull requests (D-203).
9. **CI and images.** Actions pinned to a commit with its `# vX.Y.Z` comment,
   `persist-credentials: false`, least `permissions`; images pinned by digest; downloaded tools
   checked by SHA-256 (`backend/tests/test_pinned_build_inputs.py` enforces this). Containers run
   without root where they can and with `cap_drop: [ALL]`.
10. **Production.** Never scan, load-test or attack dubdesk.live: test locally or in CI. The only
    automated request to it is the uptime check (`uptime.yml`: one GET of /health/live, 4 an hour). A
    database migration ships only after a verified backup on the server. Never change or delete
    live data without the owner's explicit OK.

## Every change

- A test that fails without the change.
- `docs/DECISIONS.md` gets a row (next number: the last row + 1); `docs/API_CONTRACT.md` for API
  changes; `docs/USER_GUIDE.md` for anything a user sees, then `node scripts/sync-guide.mjs` in
  `frontend/`; the practice backend (`frontend/src/features/practice`) when an answer changes.
- Commits go to `main`; the server deploys a commit only after every CI run of its push passed
  (D-188).
