# The AWS server (D-132)

One EC2 server in Mumbai runs web (nginx), API, worker, exports worker, Redis and Caddy (HTTPS)
with Docker Compose. The database is RDS and the files are in S3. The AWS resources are made by Terraform in
`infra/aws/`. The whole procedure, including the move from Render: `docs/DEPLOYMENT_AWS.md`.

| File | What it is |
|---|---|
| `docker-compose.yml` | the services; only Caddy opens ports (80, 443) |
| `docker-compose.localdb.yml` | a stand-in database instead of RDS: CI and trials only |
| `docker-compose.awslogs.yml` | container logs to CloudWatch (when `AWS_LOG_GROUP` is set) |
| `compose.sh` | `docker compose` with the right files and image tag; use it for every compose command |
| `Caddyfile` | HTTPS when visitors reach the server straight (dubdesk.live): Let's Encrypt; the visitor's address is the connection's own, no proxy trusted (D-191) |
| `Caddyfile.cloudflare` | HTTPS behind Cloudflare (`CADDYFILE` in `.env`): the Origin Certificate; only Cloudflare with this zone's client certificate gets in; the visitor's address from Cloudflare only |
| `env.example` | every setting, with where its value comes from; copy to `.env` on the server |
| `rds-global-bundle.pem` | Amazon RDS's root certificates (AWS's global bundle): the app, migrations and pgtools take only an RDS certificate from them that names `DB_HOST` (D-193) |
| `bootstrap.sh` | one-time server set-up (Terraform's user data runs it; then `sudo ccp-bootstrap`) |
| `deploy.sh` | build, migrate, start; `--if-changed` (timer: only once CI passed on the commit, D-188), `rollback [TAG]`, `status`; the first deploy makes the app role's password |
| `ci_result.py` | whether GitHub's CI passed on a commit (the timer asks it; standard library only) |
| `systemd/` | `ccp-deploy.timer` (every minute), `ccp-backup.timer` (daily), `ccp-verify.timer` (weekly) |
| `cloudwatch-agent.json` | disk and memory figures, and the deploy, backup and file-check log, to CloudWatch |
| `backup.sh` | daily database dump into S3; `list`; `restore <key>` |
| `verify_assets.sh` | weekly check that every stored file is in S3, the right size and unchanged |
| `copy_database.sh` | the move: Render database into RDS, every table compared |
| `copy_files.sh` | the move: Wasabi files into S3, counts and sizes compared |

The API and the workers sign in to the database as the app's own role `ccp_app` (D-160); the RDS
master user is for migrations, backups and the copy only. CI's `aws-stack` job starts this set-up
from `env.example` with the stand-in database (the API and the workers as `ccp_app` there too) and
checks that the site answers over HTTPS (`.github/workflows/ci.yml`).

Everyday commands (as the `ccp` user: `sudo -iu ccp`, then `cd /opt/ccp`):

```sh
deploy/aws/deploy.sh status                 # what runs, which images are kept
deploy/aws/deploy.sh rollback               # back to the previous deploy
deploy/aws/compose.sh logs -f --tail 100 api worker exports-worker
journalctl -u ccp-deploy -n 100             # what the deploy timer did
```
