# Security remediation

What was changed for each finding of `docs/SECURITY_AUDIT.md`, how it was verified, and what is
still open.

## 2026-12-15 (D-207): the weekly updates and the restore test

Found by an independent review of D-203 to D-205 during the audit of 2026-12-15. No database
schema, live data, sign-in flow or page changed.

| ID | Severity | Finding | Change | Test (fails on the old code) |
|---|---|---|---|---|
| F-11 | Medium | Package code run during the weekly `checks` could, with the run's token, replace the `weekly-updates` artifact; the push job applied it and ran a Python tool from the repository, so a planted module or git hook could reach the deploy key that pushes to `main` | `prepare` gives the patch's SHA-256 as a job output; the push job checks it before `git apply`, refuses any other changed, new or ignored file, and runs Python with `-I` (`.github/workflows/updates.yml`) | `test_pinned_build_inputs.py::test_the_weekly_push_applies_only_the_patch_prepare_made` |
| F-12 | Medium | npm took the newest release, of any age, of a package that a moved one newly needs: the 7-day rule held only for packages named in `package.json` | `npm install --package-lock-only --before=<cutoff>` (`tools/weekly_updates.py`) | `test_weekly_updates.py::test_npm_takes_the_packages_a_move_newly_needs_by_the_same_date` |
| F-13 | Medium | The monthly restore test removed its container but not the volume the postgres image declares: a whole restored copy of the live data stayed on the server's disk after each run, past every deletion and the dumps' 30 days; a run killed outright also left the container | `docker rm -fv`; leftover `ccp-restore-check-*` containers are removed at the start (`deploy/aws/restore_check.sh`); CI checks that no volume is left (`ci.yml`, AWS stack job) | `test_aws_alerts_and_restore.py` (rm -fv; `test_a_throwaway_database_left_by_a_killed_run_goes_first`) |
| F-14 | Low | The throwaway database ran as root with Docker's default Linux powers (CLAUDE.md rule 9) | `--user postgres --cap-drop ALL --security-opt no-new-privileges --pids-limit 256` | `test_aws_alerts_and_restore.py::test_the_restore_test_restores_the_newest_dump_apart_and_reports` |

Verification: the four tests above and the rest of `test_weekly_updates.py`,
`test_pinned_build_inputs.py` and `test_aws_alerts_and_restore.py` pass locally (44); the new ones
fail on the old code (8 failures). The restore as the `postgres` user, and that no volume is left,
are proven by CI's AWS stack job, which runs the real script with Docker. The workflow change runs
first at the weekly run; a run that fails pushes nothing and GitHub emails the owner.

Rollback: revert the commit and push. Nothing to undo on the server.

Owner check, once: the restore test removes its volume from now on. If it was run by hand on the
server before D-207, its volume may still hold a copy of the data: `docker volume ls -qf
dangling=true` lists volumes no container uses; remove the restore test's with `docker volume rm
<name>` (it holds a `PG_VERSION` file; do not remove volumes you do not know).

## 2026-12-11 (D-202)

The owner approved the fixes on 2026-12-11. No database schema, live data or sign-in flow changed.

## Fixed

| ID | Change | Files | Test (fails on the old code) |
|---|---|---|---|
| F-1 | A moderator gets only their own tasks' codes in `consent_form_held_by_qc`; other tasks are counted in the new `consent_form_held_by_other_tasks` and shown as "another task with this person" | `backend/app/modules/participants/documents.py`, `router.py`; `frontend/src/features/participants/Documents.tsx`, `api/work.ts` | `test_participant_documents.py::test_a_moderator_is_told_of_another_moderators_task_with_qc_without_its_code`; `documents.test.tsx` "names another moderator's task with QC without its code" |
| F-2 | The web image runs nginx as the `nginx` user (`USER nginx`, its folders owned by it, pid file in `/tmp`, no `user` line); compose drops `cap_add` | `frontend/Dockerfile`, `deploy/aws/docker-compose.yml` | `test_security_review_7.py::test_web_and_caddy_hold_only_the_powers_they_use`; CI step "nginx in the web container runs as the nginx user, not root" (AWS stack job) |
| F-3 | Practice passes on only `GET`/`HEAD` of `/assets/`, `/guide/`, `/practice/`, without cookies; every other request to the site is refused | `frontend/src/features/practice/install.ts` | `practice.test.tsx` "refuses other sites and opens no live connection" |
| F-4 | The practice bar shows on the sign-in page | `frontend/src/layouts/AppShell.tsx` | `practice.test.tsx` "shows the practice bar on the sign-in page too" |
| F-5 | The two old test values are listed in `.gitleaksignore` with the reason; all history is scanned weekly | `.gitleaksignore`, `.github/workflows/security-scan.yml` | gitleaks over all history: 0 findings after the change |
| F-6 | Dependabot `cooldown: default-days: 7` on every ecosystem; CI `concurrency` (pull requests cancel older runs; each push to `main` keeps its run) | `.github/dependabot.yml`, `.github/workflows/ci.yml` | zizmor: 0 findings (was 7) |

Also added (no finding):

- `.github/workflows/security-scan.yml`: weekly and on demand, report only, never on a push (so
  never in a deploy's way, D-188). Every tool pinned and checked by SHA-256 or image digest.
  `test_pinned_build_inputs.py` now checks every workflow's actions and that this one never runs
  on a push.
- `CLAUDE.md` and `.claude/skills/security-scan/`: the project's secure coding rules and the
  scan procedure for AI coding agents (`docs/AGENT_SKILLS.md`).
- User Guide: the practice bar on the sign-in page; the "another task" wording.

## Verification

- Backend: `ruff`, `mypy`, and `pytest` for the changed areas (`test_participant_documents.py`,
  `test_security_review_7.py`, `test_pinned_build_inputs.py`) passed locally.
- Frontend: `tsc`, `eslint`, `prettier`, the full `vitest` suite and the build with its bundle
  limit passed locally.
- Workflows: zizmor reports no findings.
- CI on the pushed commit must pass in full before the server deploys it (D-188).
- The web image change (F-2) cannot be built on the audit machine (no Docker). CI builds it and
  starts the full AWS stack behind HTTPS before the server deploys anything; the new CI step
  fails if nginx runs as root.

## Rollback

All changes are code and configuration in one commit: revert it and push. Nothing to undo in
the database or on the server; the server keeps earlier images (`deploy/aws/deploy.sh rollback`).

## Still open

| Item | Risk | Owner | Next step |
|---|---|---|---|
| Live header/CORS/cookie scan not run | Low (headers are set and tested in config) | Owner | Allow the local nginx run, or add vibe-check's `check.py` against the CI stack |
| Restore never rehearsed on the AWS server | Medium (operational) | Owner / engineer | Restore a nightly dump into a scratch database and time it (`docs/PRODUCTION_READINESS.md`) |
| `docs/OPERATIONS_RUNBOOK.md` still describes Render | Low | Engineer | Point it at `docs/DEPLOYMENT_AWS.md` 10 for the AWS server |
| M2: bucket read rights (client) | Low | Client's AWS person | Add the 7 read rights (`docs/DEPLOYMENT_AWS.md` 4.1) |
| M3: API and workers share the server's role | Low | Engineer | Separate roles when Terraform is applied |
| L11: retention off | Data kept longer than planned | Owner | Check the Retention tabs, then decide |
| F-8: client named in the public repo | Info | Owner | Decide whether to use neutral names |
| F-9: Terraform hardening | Info | Engineer | Review before `terraform apply` |
| Superpowers plugin | — | Owner | Two `/plugin` commands (`docs/AGENT_SKILLS.md`) |
