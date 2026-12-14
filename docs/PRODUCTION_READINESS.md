# Production readiness, 2026-12-11

The live site (dubdesk.live) against each production check: what is in place, how it was
verified, and what is missing. "Verified" means checked on 2026-12-11 or by a test that runs in
CI; "not verified" means described in the repository but not checked against the live server
from here. The live server was not scanned (rule: no tests against production).

**The live set-up:** one EC2 server built by hand (`deploy/aws`): Caddy (HTTPS) → nginx (`web`)
→ FastAPI (`api`), two workers, Redis and PostgreSQL in Docker; files in the client's S3 bucket.
`infra/aws` (Terraform: RDS, CloudWatch alarms, CloudTrail) is **not** applied to it.

| Check | State | Evidence | Gap |
|---|---|---|---|
| Production settings refused if unsafe | Ready | `backend/app/core/config.py` `_production_rules`: no example `SECRET_KEY`, HTTPS-only CORS and app URL, API docs off, Redis and SMTP required, secure cookies, no DEBUG logs, storage and TxContact over TLS; `test_config.py` | — |
| Secrets | Ready | Server `.env` (mode 600, D-193); no secrets in the repository or its history (gitleaks, 2026-12-11) | — |
| Database access | Ready | PostgreSQL only on the containers' internal network; the API and workers sign in as `ccp_app` (not the owner role); CI checks this in the AWS stack | — |
| Tenant (project) isolation | Ready | Every service filters by the caller's projects; `test_security_access.py` calls every route as every role on own and foreign projects | Application level, no PostgreSQL row-level security (by design) |
| Error handling | Ready | One error shape without stack traces; 404 for foreign ids; `test_security_api.py` | — |
| Logging | Ready | JSON logs, secrets redacted, no query strings (one-time tokens) in nginx logs | — |
| Monitoring and alerts | Ready (D-204) | The app's self-checks email `ALERT_EMAIL` (System status page); `ccp-alerts` emails every FAILED line of the server's jobs and every push CI stopped; GitHub's uptime check asks `/health/live` 4 times an hour and emails a failed run. CloudWatch alarms exist only with Terraform (not applied) | No disk or memory alarm on the hand-built server |
| Backups | Ready | Nightly `pg_dump` to S3 with SHA-256 (`ccp-backup.timer`, `deploy/aws/backup.sh`); a dump taken and listed on 2026-12-10 before migration 0051 | — |
| Restore | Tested monthly (D-204) | `ccp-restore-check` restores the newest dump into a throwaway database with no network every month and emails the result; CI does the same on every push. `deploy/aws/backup.sh restore <dump>` (over the live database) checks the checksum, stops the app, restores, migrates, starts | `backup.sh restore` itself is untried |
| File recovery | Not verified | Recordings and documents live in the client's bucket; whether it keeps deleted or overwritten files (versioning) is the client's setting. The app checks it every 15 minutes once it may read the bucket's settings (D-189) | The client adds 7 read rights (M2); then the System status page shows the real settings |
| Dependencies | Ready | Lock files; pip-audit and npm audit on every push; OSV weekly; packages moved weekly within their major, 7 days after release, only when every CI check passed (D-205); majors, images, actions by hand | — |
| Deployment security | Ready | The server deploys a commit only after every CI run of its push passed (D-188); actions pinned by commit, images by digest, tools by SHA-256 (D-194); the web container runs without root (D-202) | — |
| Rollback | Ready | `deploy/aws/deploy.sh rollback [TAG]` starts an earlier deploy's images; migrations have downgrades; a verified backup before every migration | Database rollback after a migration means `backup.sh restore` (untried; dumps restore, D-204) |
| Security headers | Ready by configuration | `frontend/nginx.conf`: CSP (`script-src 'self'`, `frame-ancestors 'none'`), HSTS, nosniff, Referrer-Policy, Permissions-Policy; config tests and the CI stack | No live scan of the headers (not allowed against production; a local run was blocked) |
| Production vs development | Ready | `APP_ENV` decides; development-only features (API docs, demo seed, file email) are refused in production by the settings checks | — |
| Runbooks | Partly | `docs/DEPLOYMENT_AWS.md` 10 (deploys, rollback, logs, alarms, backups) | `docs/OPERATIONS_RUNBOOK.md` still describes Render |
| Data retention | Off | `RETENTION_SWEEP_ENABLED` is off on live (L11) | Owner decides after checking the Retention tabs |

## Before the next release with a database migration

1. Take a backup on the server and check it is listed (`sudo systemctl start ccp-backup.service`,
   then `deploy/aws/backup.sh list`).
2. Push; wait for all CI jobs; watch `journalctl -u ccp-deploy`; check `/health/live` once.

## Recommended next steps (in order)

1. Add a disk alarm to the hand-built server (the failure emails and uptime check are in place,
   D-204).
2. Have the client add the bucket read rights (M2) and check the System status page clears.
3. Update `docs/OPERATIONS_RUNBOOK.md` for the AWS server.
5. Run a header and DAST scan against the CI stack (not the live site).
