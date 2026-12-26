# Deployment on AWS (D-132)

For the person who has access to the client's AWS account. It moves the live copy from Render to
one server in the client's AWS account in Mumbai, then covers daily running.

**Status: written, not tried.** Nothing has been created in AWS yet. The Terraform files pass
`terraform validate`; the scripts pass `bash -n`; CI starts the server set-up (with a stand-in
database) on every push. Every step that touches AWS, Render, Cloudflare or GoDaddy is NOT
VERIFIED. Correct this file when you walk through it.

## 1. What runs where

| Part | Where | Looked after by |
|---|---|---|
| Web (nginx: the app, `/api` to the API), API, worker, exports worker, Redis, Caddy (HTTPS) | Docker containers on one EC2 server `ccp-server`: t3.medium (2 CPUs, 4 GB), Ubuntu 24.04 LTS, 40 GB encrypted disk, a fixed public address (Elastic IP) | us: `deploy/aws/` |
| Database | RDS PostgreSQL 16 `ccp-db`: db.t4g.small, 20 GB encrypted (grows to 100 GB), automated backups 7 days, not public, reachable only from the server | AWS: patches, backups, disk |
| Files (recordings, originals, exports, the app's own database dumps) | S3 bucket `ccp-recordings-<account id>`, or the bucket the client made themselves (4.1): private, encrypted, versioning; the server reaches it with its own role, no keys | AWS |
| Logs | CloudWatch Logs: `/ccp/app` (containers), `/ccp/operations` (deploys, backups, the weekly file check); 30 days | AWS |
| Alarms | CloudWatch alarms and RDS's own events, emailed to one address (10.4) | AWS |
| Shell on the server | Session Manager (browser or AWS CLI); no SSH port open | AWS |
| In front of the site | Cloudflare (proxy, hides the server, Origin Certificate) | Cloudflare (free plan) |
| Deploys | A timer on the server checks GitHub every minute and deploys new pushes to `main` once CI has passed on them (D-188) | us: `deploy/aws/deploy.sh` |

Region ap-south-1 (Mumbai), the account's default VPC. The AWS resources are made by Terraform
(`infra/aws/`). The app also emails its own alerts (`ALERT_EMAIL`, D-109); the AWS alarms watch
the machine around it.

## 2. Cost per month (rough)

On-demand prices in Mumbai as remembered from AWS's price list, rounded. Check them in the AWS
Pricing Calculator (https://calculator.aws) before approval.

| Item | Size | About USD |
|---|---|---|
| Server | t3.medium, all month | 33 |
| Server disk | 40 GB gp3 | 4 |
| Public address | Elastic IP (every public IPv4 address is charged) | 4 |
| Database | db.t4g.small, one zone | 27 |
| Database disk | 20 GB gp3 | 3 |
| Database backups | up to the size of the database disk | 0 |
| Files | per 100 GB stored | 2.50 |
| Downloads (recordings played or exported) | first 100 GB a month free, then about 0.11 per GB | 0 at today's use |
| Logs, disk and memory figures, alarms, alarm emails, Session Manager | small | 1 to 2 |
| **Total** | | **about 70, plus 2.50 per 100 GB of files** |

The server runs in "unlimited" CPU mode: if its average CPU stays above 20% for a long time, AWS
adds about 0.05 per CPU-hour above that. Render today: about 37 a month plus Wasabi.

## 3. Before you start

### 3.1 What you need

- The client's AWS account, with MFA on the root user, and an IAM user for yourself (3.2).
- On your computer: Terraform 1.10 or newer, and the AWS CLI v2 signed in to that account
  (`aws sts get-caller-identity` answers). The Session Manager plugin is optional: the EC2 console
  opens a shell in the browser.
- GitHub: admin rights on the repository (to add the server's read-only deploy key).
- Render: access to the dashboard (`ccp-api` > Environment for the settings; `ccp-db` for the copy).
- Wasabi: an access key that can read bucket `callrec57` (for the file copy).
- Cloudflare: an account with `dubdesk.live` in it (3.3).

### 3.2 Permissions for the person who applies Terraform

Simplest: for the set-up day, your IAM user (with MFA) gets `AdministratorAccess`; take it away
afterwards. Narrower, and enough for this set-up and later changes, these AWS managed policies:

- `AmazonEC2FullAccess` (server, address, security groups)
- `AmazonRDSFullAccess` (database, its event emails)
- `AmazonS3FullAccess` (bucket)
- `CloudWatchFullAccessV2` (log groups, alarms, the log filters)
- `AmazonSNSFullAccess` (alarm emails)
- `IAMFullAccess` (the server's role, the admin group; also the RDS service role on first use)
- `AmazonSSMFullAccess` (Session Manager's settings document; the Ubuntu image number)
- `AWSCloudTrail_FullAccess` (the trail, D-194)

For a shell on the server, put your IAM user name in `admin_iam_users` (Terraform adds you to the
group `ccp-admins`). That group opens a shell only after an MFA sign-in (D-194); with the AWS CLI
and an access key, first `aws sts get-session-token --serial-number <MFA device ARN> --token-code
<code>`. For roles or IAM Identity Center, attach the output `admin_session_policy_arn`. Every
shell is recorded in the log group `/ccp/sessions` when it ends; CloudTrail keeps the account's
API calls (infra/aws/README.md, "Who did what").

### 3.3 Cloudflare in front (two days before the move)

Today `dubdesk.live` is at **GoDaddy** and points straight at Render (HANDOVER.md section 4). The
Cloudflare that answers today is Render's own, not an account of ours. To keep Cloudflare in front
on AWS, the domain moves to a Cloudflare account of the client's first:

1. Make a free Cloudflare account; **Add a domain**: `dubdesk.live`, Free plan.
2. Compare the records Cloudflare found with HANDOVER.md section 4: `A @`, `CNAME www`, and the
   Resend records (`TXT resend._domainkey`, `MX send`, `TXT send`, `CNAME rsend`). Add any that are
   missing. Set **every** record to **DNS only** (grey cloud) for now: the site stays on Render.
3. GoDaddy > the domain > Nameservers > Change > enter the two names Cloudflare gives. Wait until
   Cloudflare says **Active** (minutes, at most 48 hours). Then send yourself a password link
   from the live site: email must still arrive.
4. Cloudflare > SSL/TLS > Origin Server > **Create Certificate**: hostnames `dubdesk.live` and
   `*.dubdesk.live`, 15 years. Keep the certificate and the private key (the key is shown only
   once) in the client's password manager. They go onto the server in step 6.
5. Only this zone's Cloudflare may reach the server (Authenticated Origin Pulls, zone level,
   D-191). On your own computer, not the server, make a CA and a client certificate it signs:
   ```sh
   openssl req -x509 -newkey rsa:4096 -nodes -days 3650 -subj /CN=dubdesk-origin-pull-ca \
     -keyout origin-pull-ca.key -out origin-pull-ca.pem
   openssl req -newkey rsa:4096 -nodes -subj /CN=dubdesk-cloudflare -keyout cloudflare.key -out cloudflare.csr
   printf 'basicConstraints=CA:FALSE\n' > client.ext
   openssl x509 -req -days 3650 -in cloudflare.csr -CA origin-pull-ca.pem -CAkey origin-pull-ca.key \
     -CAcreateserial -extfile client.ext -out cloudflare.pem
   ```
   Cloudflare > SSL/TLS > Origin Server > **Authenticated Origin Pulls** > Zone-level > **Upload
   certificate**: `cloudflare.pem` and `cloudflare.key`. Then switch **Zone-level** on. Not the
   global setting: its certificate is the same for every Cloudflare account. Keep all the files in
   the client's password manager; only `origin-pull-ca.pem` goes onto the server (step 6). Ten
   years later, make and upload a new pair and replace `origin-pull-ca.pem`.

Why Cloudflare: the server is reachable only from Cloudflare (the security group lets nothing else
in) and, through step 5, only from this zone's Cloudflare; attacks are absorbed before they reach
it, and the visitor's address comes from Cloudflare's own header, which a visitor cannot fake. The
price: Cloudflare's list of addresses is copied into `infra/aws/variables.tf` and
`deploy/aws/Caddyfile.cloudflare`; if Cloudflare adds ranges (rare), update both.

Without Cloudflare (simpler, no shield): leave the domain at GoDaddy; in `terraform.tfvars` set
`web_ingress_cidrs = ["0.0.0.0/0"]`; in `.env` set `TLS=` an email address (Caddy then gets a
Let's Encrypt certificate itself) and keep `CADDYFILE=Caddyfile` (the visitor's address is the
connection's own; no proxy is trusted, D-191); at the move, point GoDaddy's `A @` at the Elastic IP (lower its
TTL to 600 seconds a day before).

## 4. Create the AWS resources

On your computer, from the repository:

```sh
cd infra/aws
cp terraform.tfvars.example terraform.tfvars   # alarm_email, admin_iam_users
terraform init
terraform plan -out ccp.tfplan                 # read it: about 70 to add (30 are Cloudflare rules)
terraform apply ccp.tfplan                     # about 10 minutes (the database is the slow part)
terraform output
```

Keep `infra/aws/terraform.tfstate` private and backed up: it holds the database password
(infra/aws/README.md, "State"). AWS emails `alarm_email` a confirmation link: click it, or no
alarm arrives.

Right after the apply, two alarms show ALARM because no figures exist yet: `ccp-server-disk-80`
turns OK a few minutes after step 5 starts the CloudWatch agent, and `ccp-backup-missing` the
morning after the first deploy (the first nightly dump).

### 4.1 A recordings bucket the client made themselves (D-171)

When the client has already made the bucket (decided with the client on 2026-12-03), this set-up
uses it and makes none. Before `terraform plan`, in `terraform.tfvars`:

```hcl
existing_bucket = "<the bucket's name, as S3's bucket list shows it>"
```

The name of the bucket, not of an access point (an access point is not needed). Terraform looks
the bucket up, stops if it is in another region, gives the server's role the usual rights in it
(`storage.tf`, `recordings_access`) and puts its name into `terraform output -raw env_lines`.
Nothing about the bucket itself is created or changed, so its settings are the client's to make
once, in the S3 console:

- Permissions > Block public access: all four on.
- Permissions > Object Ownership: Bucket owner enforced (ACLs disabled).
- Properties > Default encryption: on (SSE-S3). Bucket Versioning: enabled.
- Permissions > Bucket policy: HTTPS only (a `Deny` of `s3:*` for everyone when
  `aws:SecureTransport` is `false`, on the bucket and on `<bucket>/*`).
- Management > Lifecycle rules, both for the whole bucket: delete incomplete multipart uploads
  after 7 days; permanently delete noncurrent versions after 30 days (and expired delete markers).
  Without the second rule every deleted or replaced file is kept, and paid for, for ever.

**The app reads these settings back (D-189)** every 15 minutes and shows what is wrong on
**System status** (`BUCKET_SETTINGS_WRONG`, emailed to `ALERT_EMAIL`). For that the server's role
needs read rights on the bucket's settings (never on its files). Without them System status says
`BUCKET_SETTINGS_UNREADABLE`. Add this statement to the role's policy (IAM > Roles > the server's
role > Permissions), with the bucket's name:

```json
{
  "Sid": "BucketSettings",
  "Effect": "Allow",
  "Action": [
    "s3:GetBucketPublicAccessBlock",
    "s3:GetBucketPolicyStatus",
    "s3:GetBucketPolicy",
    "s3:GetEncryptionConfiguration",
    "s3:GetBucketVersioning",
    "s3:GetBucketOwnershipControls",
    "s3:GetLifecycleConfiguration"
  ],
  "Resource": "arn:aws:s3:::<bucket>"
}
```

Then, on the server: `deploy/aws/compose.sh exec -T api python -m app.cli bucket-check` reads
them at once and prints `ok` or each setting to fix (`storage-check` ends with the same step).

While the app still runs outside this AWS account, it reaches the bucket with the access key of
an IAM user that has the same rights (the statements of `recordings_access`): the key goes
into `STORAGE_ACCESS_KEY_ID` and `STORAGE_SECRET_ACCESS_KEY` (section 9). On the AWS server those
two stay empty and the role is used. Either way `python -m app.cli storage-check` proves it.

## 5. First boot and the deploy key

The server sets itself up at first boot (Docker, git, the CloudWatch agent, the `ccp` user and its
deploy key), in about five minutes.

1. EC2 console > Instances > `ccp-server` > **Connect** > Session Manager > Connect (or
   `terraform output -raw shell_command`).
2. `sudo cat /home/ccp/.ssh/deploy_key.pub`
3. GitHub > the repository > Settings > Deploy keys > **Add deploy key**: title `aws-server`, paste
   the key, **Allow write access OFF**.
4. `sudo ccp-bootstrap`. It ends with `bootstrap: done`. The code is now in `/opt/ccp`, and the
   timers are installed: deploy on push, daily backup, weekly check of the stored files (they do
   nothing until the first deploy in step 7).

`sudo cat /var/log/ccp-bootstrap.log` shows what the first boot did.

## 6. Settings and secrets

The secrets live in one file on the server, `/opt/ccp/deploy/aws/.env`, owner `ccp`, mode 600. Only
root and `ccp` can read it, and `ccp` can run Docker, which is as good as root: so in effect it is
a root-only file. Not AWS Parameter Store: with one server and one operator that adds an IAM rule
and a script to fetch them, and the values end up in the containers' settings anyway. Keep a copy
of `DATA_ENCRYPTION_KEY` and `SECRET_KEY` in the client's password manager: without them stored
phone numbers cannot be read, and the file goes if the server is ever replaced.

```sh
sudo -iu ccp
cd /opt/ccp/deploy/aws
cp env.example .env && chmod 600 .env
nano .env
```

Fill it in; every line says where its value comes from:

- From `terraform output -raw env_lines` (on your computer): `DB_HOST`, `STORAGE_BUCKET`,
  `STORAGE_ENDPOINT_URL`, `STORAGE_REGION`, `AWS_LOG_GROUP`, `AWS_REGION`.
  `POSTGRES_PASSWORD` = `terraform output -raw db_password` (the RDS master user `ccp`).
- Leave `APP_DATABASE_ROLE=ccp_app` and the empty `APP_ROLE_PASSWORD` as they are. The API and
  the workers sign in to RDS as `ccp_app`, never as the master user (D-160, DEPLOYMENT.md): it
  reads and writes rows, cannot change tables, and can only add to the audit log. The first deploy
  writes a random `APP_ROLE_PASSWORD` into `.env` and creates the role; every deploy grants it the
  new tables. The master password is used only by migrations, backups and the database copy, and
  is kept out of the running containers.
- Leave `REDIS_PASSWORD` empty: the first deploy writes a random one into `.env` (D-192). Redis
  asks for it, and only api and the workers can reach Redis (its own internal network, `queue`).
- `DB_HOST` must be the RDS endpoint's name exactly as Terraform gives it, never an IP address:
  the app, migrations and backups check that RDS's certificate names it and comes from Amazon
  RDS's own roots (`deploy/aws/rds-global-bundle.pem`, D-193). Every deploy keeps `.env` at mode
  600.
- From Render (`ccp-api` > Environment): `SECRET_KEY`, `DATA_ENCRYPTION_KEY` (both must be the
  same as on Render), `SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_FROM`, the four
  `TXCONTACT_*` logins.
- `ALERT_EMAIL`: who gets the app's own alerts (D-109). It must not stay empty, and Render's may be
  unset (it was on 2026-11-14): put the operator's address now, the client's named people at
  handover. Step 7 proves it.
- `TLS=/certs/origin.pem /certs/origin.key` and `CADDYFILE=Caddyfile.cloudflare`, then paste the
  Origin Certificate from 3.3 step 4 and the CA from step 5: `nano certs/origin.pem` (the
  certificate), `nano certs/origin.key` (the private key), `nano certs/origin-pull-ca.pem`,
  `chmod 600 certs/*`. Caddy then answers only Cloudflare: checks on the server go to the web
  container (section 7).
- Leave `ADMIN_EMAIL` and `ADMIN_PASSWORD` empty: the copied database already has the Super Admin.
- `STORAGE_ACCESS_KEY_ID` and `STORAGE_SECRET_ACCESS_KEY` stay empty (the server's role), unless
  you use the fallback in section 9.

## 7. First deploy (a trial on the empty database)

As `ccp`, in `/opt/ccp`:

```sh
deploy/aws/deploy.sh
```

The first build takes 5 to 10 minutes. On the way it says `deploy: made a password for the app's
database role ccp_app` and `prepare-deploy: app database role ccp_app created`, and it ends with
`deploy: <commit> is live`. Then:

```sh
curl -sk --resolve dubdesk.live:443:127.0.0.1 https://dubdesk.live/api/v1/version
curl -sk --resolve dubdesk.live:443:127.0.0.1 https://dubdesk.live/health/ready
```

The second must say `"status":"ready"` (database, Redis and file storage all answer). With
`CADDYFILE=Caddyfile.cloudflare` Caddy refuses these (no client certificate, D-191); ask the web
container instead: `deploy/aws/compose.sh exec -T web wget -qO- http://127.0.0.1:8080/health/ready`
(the same in 8.5). Then check
who the app signs in to the database as:

```sh
deploy/aws/compose.sh run --rm -T pgtools psql -X -c "SELECT usename, count(*) FROM pg_stat_activity WHERE datname = current_database() GROUP BY 1"
```

Expected: `ccp_app` with several connections (the API and the workers) and `ccp` with one (this
check itself; RDS's own `rdsadmin` may show too). Then a round trip through the S3 bucket, the
way the app uses it, through the server's role (D-165):

```sh
deploy/aws/compose.sh exec -T api python -m app.cli storage-check
```

Every step must say `ok`: reach the bucket, store a file and read it back, open a signed link
(and see a tampered one refused), stream a file in parts as an export bundle goes, list, delete.
A `FAILED` names the step; an `AccessDenied` means the role's policy (infra/aws/storage.tf).

Then prove that both alert routes reach a person (section 10.4):

```sh
deploy/aws/compose.sh exec -T api python -m app.cli alert-test        # an email to ALERT_EMAIL
echo "$(date -u +%FT%TZ) drill: FAILED (alarm test)" >> /var/log/ccp/operations.log
```

The first sends one alert email through the app's own mail (Resend): it must arrive. The second
must bring the `ccp-deploy-or-backup-failed` alarm email from AWS within 5 minutes (the alarm
goes back to OK by itself).

Nobody can sign in yet: the database is empty until the move. From now on the timer deploys every
push to `main` by itself (section 10.1).

## 8. The move from Render

Plan a window of one to two hours (the database copy is minutes; the last file copy depends on
how much came in since 8.1). Tell the users: no recording, calls or changes during the window.

### 8.1 The day before: the bulk of the files

As `ccp`, in `/opt/ccp`, with the Wasabi key (typed, not shown, not stored):

```sh
read -rs SRC_ACCESS_KEY_ID; read -rs SRC_SECRET_ACCESS_KEY
export SRC_ACCESS_KEY_ID SRC_SECRET_ACCESS_KEY
deploy/aws/copy_files.sh
```

It copies `callrec57/staging/` into the new bucket under the same keys (with each file's type and
the app's SHA-256 label) and ends with `copy: counts, sizes and checks match`. Running it again
copies only what is new.

### 8.2 Start of the window: stop Render

1. On the AWS server: `sudo systemctl stop ccp-deploy.timer` (no automatic deploy in the window).
2. Render dashboard: **Suspend** `ccp-web` (the site goes offline), then `ccp-worker` and
   `ccp-api` (nothing writes to the database any more). Work left half-done (a recording in
   processing, a call recording not fetched yet, an export) is picked up again on AWS by the
   app's own recovery sweep.
3. Render > `ccp-db` > its inbound IP rules (Access Control / Networking): **add** the Elastic IP
   as `<ip>/32`, nothing wider. This is the only way in: Render's database refuses all outside
   connections (`ipAllowList: []` in `render.yaml`), and Render's own services have no `pg_dump`.
   The copy runs over TLS. Do not sync the Render Blueprint in the window (it would empty the list
   again).
4. Copy `ccp-db` > Connect > **External Database URL**.

### 8.3 Copy the database

As `ccp`, in `/opt/ccp`:

```sh
read -rs RENDER_DB_URL; export RENDER_DB_URL     # paste the External Database URL
deploy/aws/copy_database.sh                      # type COPY when asked
```

It stops the app on AWS, empties the RDS database, copies Render's with `pg_dump | pg_restore`
(over TLS), then compares every table on both sides: the number of rows and a checksum of all its
rows. It must say `copy: all N tables match (rows and checksums)`. If not: run it again; the
copy replaces everything each time. Last it runs the migrate step, which gives `ccp_app` its
rights on the copied tables, and ends with `copy: done`.

### 8.4 Copy the last files

Same as 8.1 (the keys are still set in this shell): `deploy/aws/copy_files.sh`. Must end with
`copy: counts, sizes and checks match`. For a byte-by-byte comparison as well (downloads every
file from both sides; slow): `deploy/aws/copy_files.sh check --download`.

### 8.5 Start on AWS; check before the switch

```sh
deploy/aws/deploy.sh                                             # migrations, then the app starts
curl -sk --resolve dubdesk.live:443:127.0.0.1 https://dubdesk.live/health/ready   # "ready"
deploy/aws/compose.sh exec -T api python -m app.cli verify-assets --deep 20
unset RENDER_DB_URL SRC_ACCESS_KEY_ID SRC_SECRET_ACCESS_KEY
```

`verify-assets` checks that every file the database knows is in the bucket with the right size and
SHA-256 label, and downloads 20 to hash them again. Exit code 0 means all good.

### 8.6 Switch the address

Cloudflare > `dubdesk.live`:

1. DNS: `A dubdesk.live` -> the Elastic IP, **Proxied** (orange cloud). `www`: `CNAME www ->
   dubdesk.live`, Proxied (the server sends `www` to the bare address, as Render did).
2. SSL/TLS > Overview: **Full (strict)**. SSL/TLS > Edge Certificates: **Always Use HTTPS** on.

The change works within a minute or two.

### 8.7 Checks

1. `https://dubdesk.live/` opens; `https://dubdesk.live/api/v1/version` answers.
2. Sign in as Super Admin (password, then the authenticator code).
3. **System status**: Ready; database, Redis and file storage answer; **Needs attention**: nothing
   new. In particular neither `SECRET_KEY_CHANGED` nor `ENCRYPTION_KEY_WRONG`: either one means a
   key in `.env` is not the one copied from Render (section 6, D-169); put it right before anyone
   adds a participant.
4. Open a project and a task; **play an old recording** (copied from Wasabi). In the browser's
   developer tools the audio comes from `ccp-recordings-...s3.ap-south-1.amazonaws.com`.
5. Make a 10-second face-to-face test recording: it is processed and plays.
6. **Export**: a project's Export tab, audio of one task: the ZIP downloads and opens.
7. **Phone calls** page opens and shows phone calls as set up (TxContact logins work). One test
   call, if the client agrees (no real call has been made yet).
8. **Email arrives**: Forgot password (or Send password link) to your own account; it comes from
   `no-reply@dubdesk.live`.
9. **Audit log**: your sign-in shows your own public address (not a 172.x or Cloudflare address).
10. CloudWatch: log group `/ccp/app` has the streams `api`, `worker`, `web`, `caddy`; every alarm
    is OK (`ccp-backup-missing` only after the first nightly dump on AWS).
11. `sudo systemctl start ccp-deploy.timer` (automatic deploys again). After the next push to
    `main`: `journalctl -u ccp-deploy -n 50` shows it deployed.

### 8.8 Close Render's door

Render > `ccp-db` > inbound IP rules: **remove** the Elastic IP (as soon as 8.3 has passed).

### 8.9 One week with Render as the fallback

Leave the Render services suspended and the Render database and the Wasabi files as they are.
Going back (only if AWS fails badly): Cloudflare `A dubdesk.live` back to Render's address (DNS
only, grey cloud), resume the three Render services. Anything written on AWS after the switch is
not on Render: copy it back (the same tools the other way; no script is written for that) or
accept losing it.

### 8.10 Shut Render down

After a week without problems:

1. Render > `ccp-db`: take a last backup (export) and keep it with the client.
2. Delete `ccp-web`, `ccp-api`, `ccp-worker`, `ccp-redis`, `ccp-db` (and the Blueprint).
3. Wasabi: keep `callrec57` a few weeks more as an extra copy (Wasabi charges every stored file
   for at least 90 days anyway), then delete it. Delete the Wasabi key used for the copy.
4. Update DEPLOYMENT.md, OPERATIONS_RUNBOOK.md and HANDOVER.md: AWS is the live copy.

## 9. S3 through the server's role (done)

Queues (D-155): `worker` takes Celery's default queue `celery` (recordings, phone-call
recordings, emails). `exports-worker` takes `exports` (env.example sets `EXPORTS_QUEUE=exports`,
which sends export bundles there), one bundle at a time, with 2 minutes to finish on a restart.

The API and the workers use the role (so do Docker's log driver and copy_files.sh's rclone
container). `ccp-imds-guard.service`, which bootstrap.sh enables, runs after Docker and again
with it. It drops traffic from web (172.30.58.10) and caddy (172.30.58.20) to 169.254.169.254;
keep these addresses in step with deploy/aws/docker-compose.yml. Check with `sudo iptables -S
DOCKER-USER`: it shows two DROP rules. On a server set up before this change, run `sudo
ccp-bootstrap` again.

What the role may do (D-190, `infra/aws/main.tf` and `storage.tf`), and no more: the recordings
bucket; Session Manager (no Run Command, no Parameter Store); figures only under the namespace
`CCP`; log lines only in `/ccp/app` and `/ccp/operations`. No AWS managed policy: never attach
`AmazonSSMManagedInstanceCore` or `CloudWatchAgentServerPolicy`, because api and the workers reach
the role too. A server built by hand gets the same: copy the `session_manager` and
`logs_and_figures` statements into its role, with the account number and region in the log group
ARNs. An `AccessDenied` in `/opt/aws/amazon-cloudwatch-agent/logs/amazon-cloudwatch-agent.log`
names a right the agent lacks.

The app reaches S3 with the server's own IAM role when `STORAGE_ACCESS_KEY_ID` and
`STORAGE_SECRET_ACCESS_KEY` are both empty (`Settings.storage_keys`, test
`test_storage_keys_are_both_or_neither`). Leave them empty on AWS. `storage_user_fallback` stays
`false`; it is only for a host without the role.

## 10. Daily running

As `ccp` (`sudo -iu ccp`, then `cd /opt/ccp`) unless it says `sudo`.

### 10.1 Deploys

The repository is private (D-218), so the server needs two things from GitHub, both read-only:

- a deploy key (`~ccp/.ssh`, "Allow write access" off) to fetch the code;
- a token to read CI's result: GitHub > Settings > Developer settings > Fine-grained tokens, for
  this repository only, **Actions: Read-only** and nothing else. It goes in
  `deploy/aws/.state/github-token` (user `ccp`, mode 600). When it expires, deploys stop (the site
  keeps running) and the log says `check deploy/aws/.state/github-token`.

Every push to `main` goes live by itself once CI has passed on it (D-188): `ccp-deploy.timer`
asks GitHub every minute (read-only deploy key) whether `main` moved; a new commit waits until
every CI run of it has passed (`deploy/aws/ci_result.py` asks GitHub at most every
3 minutes, with the token below, so about 25 to 30 minutes after the push). Until then, or when CI failed, the running
version stays and `deploy: <commit> not deployed: CI ...` is logged once; a failed run that is
re-run and passes is deployed. Then `deploy/aws/deploy.sh` moves to exactly that commit, builds new images
while the old containers keep serving (5 to 10 minutes), checks that Caddy can load its file and
certificates (`caddy-check`, D-191; if not, `deploy: FAILED: Caddy cannot load ...` and nothing
changes), runs the migrations, then swaps the containers. Caddy itself starts again only when
its file (`CADDYFILE`) or `certs/` changed: a second or two without HTTPS. The API is away for a few seconds during the swap (Cloudflare shows its error page;
the recorder keeps retrying each audio part until it is stored). A push that changes no image (documents only) restarts
nothing. A failed deploy leaves (or puts back) the running version, writes `deploy: FAILED` and
emails the alarm.

- What happened: `journalctl -u ccp-deploy -n 100`; the short history: `/var/log/ccp/operations.log`.
- Now, by hand, without waiting for CI: `deploy/aws/deploy.sh` (also after changing `.env`).
- What runs, and what waits for CI: `deploy/aws/deploy.sh status`.
- Pause automatic deploys: `sudo systemctl stop ccp-deploy.timer` (`start` to resume).

### 10.2 Rollback

```sh
deploy/aws/deploy.sh rollback          # the previous deploy's images
deploy/aws/deploy.sh rollback <tag>    # any kept one: deploy/aws/deploy.sh status lists them
```

The last three builds are kept. Migrations are not undone (OPERATIONS_RUNBOOK.md 2.1). The timer
deploys again at the next push, so a revert pushed to `main` is the lasting fix.

### 10.3 Logs

- CloudWatch > Log groups > `/ccp/app` > stream `api`, `worker`, `exports-worker`, `web`,
  `caddy`, `redis` (30 days). Logs Insights searches them.
- On the server: `deploy/aws/compose.sh logs -f --tail 100 api worker exports-worker`.

### 10.4 Alarms

Emailed by AWS to `alarm_email` (infra/aws/monitoring.tf), each when it starts and again when it
ends (the FAILED alarm only when it starts):

| Alarm | What it means | What to do |
|---|---|---|
| `ccp-server-status-check` | The server failed an EC2 status check for 3 minutes | EC2 console > `ccp-server` > Status and alarms. Instance check failed: Reboot. System check failed: Stop, then Start (new hardware; the disk and the Elastic IP stay). Everything starts again by itself |
| `ccp-server-cpu-high` | CPU above 85% for 15 minutes | `docker stats --no-stream` shows which container. A build that hangs: `journalctl -u ccp-deploy -n 100`. Busy for days: a larger `instance_type` (Terraform) |
| `ccp-server-memory-90` | Memory more than 90% used for 10 minutes | `docker stats --no-stream`. Redis growing means the queue is not emptied: `deploy/aws/compose.sh ps`, then `deploy/aws/compose.sh restart worker exports-worker`. Stays high: a larger `instance_type` |
| `ccp-server-disk-80` | Disk more than 80% full, **or no disk figures for 5 minutes**: the CloudWatch agent stopped, and with it the memory figures and the operations log (so the two alarms below go quiet too) | `df -h /`, `docker system df`, `docker builder prune -f` (old images and build cache also go after each deploy). Agent: `sudo systemctl status amazon-cloudwatch-agent`, then `sudo systemctl restart amazon-cloudwatch-agent` |
| `ccp-db-free-storage-low` | Database disk under 2 GB free | It grows by itself up to 100 GB (`db_max_storage_gb`); near that, raise it in `terraform.tfvars` and apply |
| `ccp-deploy-or-backup-failed` | A `FAILED` line in `/var/log/ccp/operations.log`: a deploy, the daily backup, or the weekly file check (10.5) | `tail -n 20 /var/log/ccp/operations.log` says which. Deploy: `journalctl -u ccp-deploy -n 100` (the running version was kept or put back). Backup: `journalctl -u ccp-backup -n 50`, then `sudo systemctl start ccp-backup`. File check: `journalctl -u ccp-verify` lists the files; OPERATIONS_RUNBOOK.md 3.2 (S3 keeps a deleted or overwritten file 30 days, 10.5) |
| `ccp-backup-missing` | No `backup: ... stored` line for 26 hours: the timer did not run, the dump was stopped by its 2-hour limit, or the CloudWatch agent stopped | `systemctl list-timers ccp-backup`, `journalctl -u ccp-backup -n 50`, then `sudo systemctl start ccp-backup` and wait for `stored` (a dump by hand with `deploy/aws/backup.sh` writes no line to the operations log, so it does not end the alarm) |
| RDS events (not an alarm) | RDS's own notices about `ccp-db`: restarted or stopped, failed, storage low, maintenance | Maintenance: nothing to do. Failure: RDS console > `ccp-db` > Logs & events, and `/health/ready`; restore (10.5) only if the database does not come back |

The app's own alerts (storage or Redis unreachable, recordings stuck or failed, calls waiting,
exports failed; D-109) go to `ALERT_EMAIL` through the app's own mail (Resend), not through AWS.
`ALERT_EMAIL` must be set (`env.example` leaves it empty): prove it with
`deploy/aws/compose.sh exec -T api python -m app.cli alert-test` after the first deploy and after
any change to the mail settings. Both routes reach one person today. At handover change both to
the client's named people: `ALERT_EMAIL` in `.env` (then `deploy/aws/deploy.sh`) and
`alarm_email` in `terraform.tfvars` (then `terraform apply`; the new address clicks AWS's link).

**On the live server as it was built by hand (D-204)** there is no CloudWatch agent and no
Terraform, so none of the AWS alarms above exist. Two things take their place:

- `ccp-alerts.timer` (every 5 minutes, `deploy/aws/alerts.sh`) emails each new line of
  `/var/log/ccp/operations.log` that says `FAILED` (a deploy, the daily backup, the weekly file
  check, the monthly restore test) or that a push was `not deployed: CI failed`, once, to
  `ALERT_EMAIL` through the app (`python -m app.cli alert-send`). Subject: "The server reported
  a problem". A send that fails is tried again 5 minutes later (`journalctl -u ccp-alerts`). Its
  first run starts at the end of the log.
- `.github/workflows/uptime.yml`: GitHub asks `https://dubdesk.live/health/live` once an hour
  (three tries a minute apart). A run without a 200 fails, and GitHub emails the failed run to
  whoever last changed its schedule line. It catches what the server cannot report itself (the
  server, Docker or the network down). Check the email arrives: Actions > Uptime > Run workflow
  with "drill".

### 10.5 Backups and restore

- **RDS automated backups**: every day, kept 7 days; restore to any minute in that time (RDS
  console > `ccp-db` > Actions > Restore to point in time). That makes a **new** database: put its
  address in `DB_HOST` in `.env`, then `deploy/aws/deploy.sh`.
- **The app's own dumps** (`ccp-backup.timer`, daily at 02:00 India time): `pg_dump` of RDS,
  stored by the app in the bucket under `staging/backups/db/` with its SHA-256, 30 days kept. A
  second copy that outlives the RDS instance. List: `deploy/aws/backup.sh list`. Restore:
  `deploy/aws/backup.sh restore backups/db/ccp-<time>.dump` (checks the checksum, stops the app,
  replaces the database, migrates, starts the app). Every stored dump writes `backup: ... stored`
  to the operations log; 26 hours without one raise `ccp-backup-missing` (10.4).
- **Weekly file check** (`ccp-verify.timer`, Mondays 04:00 India time): `verify-assets` checks
  that every file the database knows is in the bucket with the right size and SHA-256 label, and
  downloads 5 to hash them again. A problem writes `verify-assets: FAILED` (the alarm in 10.4);
  `journalctl -u ccp-verify` lists the files. By hand: `deploy/aws/verify_assets.sh`.
- **Monthly restore test** (`ccp-restore-check.timer`, the 1st at 21:30 UTC, an hour after that
  night's backup; D-204): `deploy/aws/restore_check.sh` downloads the newest dump (checked against
  its SHA-256), restores it into a throwaway PostgreSQL container with no network (as the image's
  `postgres` user, without Linux powers), checks that its migration is one of the code's and that
  it has users, then deletes the container with its volume, which holds the restored copy, and
  the file; a container left by a run that was killed goes at the next start (D-207).
  The live database is not opened. A pass is emailed to `ALERT_EMAIL` with the counts; a failure
  writes `restore-check: FAILED`, which `ccp-alerts` emails. By hand: `deploy/aws/restore_check.sh`.
  It proves the dumps restore; `backup.sh restore` (replacing the live database) is still untried.
- **Files**: S3 keeps a deleted or overwritten file for 30 days (versioning); bring one back in
  the S3 console (Show versions). After a restore of the database, recordings stored after the
  backup have files but no rows: `python -m app.cli storage-orphans` lists them.

### 10.6 Updates and reboots

Ubuntu installs security updates by itself but does not reboot. Once a month, in a quiet hour,
if `/var/run/reboot-required` exists: `sudo reboot`. Everything starts again by itself (a minute
or two). RDS takes its minor updates in the Sunday window (02:30 India time). The app's images
are rebuilt with every deploy, from base images pinned by digest, moved by hand (D-194,
D-203). npm and Python packages move every Tuesday night by themselves (D-205): the deploy
that follows is an ordinary one, after CI passed. The CloudWatch agent is pinned in `deploy/aws/bootstrap.sh`
(`CWAGENT_VERSION`, `CWAGENT_SHA256`): to move it, download the new version and its `.sig`, check
the signature with AWS's key (fingerprint `CWAGENT_SIGNER`), put the version and the file's SHA-256
there, then on the server `sudo apt-get remove -y amazon-cloudwatch-agent && sudo ccp-bootstrap`.

### 10.7 Secrets

All in `/opt/ccp/deploy/aws/.env` (section 6). To change one: edit `.env`, then
`deploy/aws/deploy.sh` (only the containers whose settings changed restart). The master password
(`POSTGRES_PASSWORD`): change it in RDS (Modify) and in `.env` together. The app role's password
(`APP_ROLE_PASSWORD`, letters and digits): put a new one in `.env`, run
`deploy/aws/compose.sh run --rm -T migrate` (it sets the new password in the database), then
`deploy/aws/deploy.sh`.

The way back to the master user, only if the app cannot work as `ccp_app`: empty both
`APP_DATABASE_ROLE` and `APP_ROLE_PASSWORD` in `.env`, then `deploy/aws/deploy.sh`. Every deploy
then writes `the app runs as the database master user` to the operations log.

## 11. Making it cheaper later

- A one-year Savings Plan for the server and a reserved instance for the database: about 30 to 40%
  less on both, once the size has proved right.
- Graviton (`t4g.medium` server): about 20% less than t3.medium; the images then build for ARM
  (not tried).
- A smaller server (`t3.small`, 2 GB) if memory stays low (CloudWatch: `CCP` > `mem_used_percent`).
- The database in a container on the server instead of RDS (as in D-096): about 30 less, but the
  backups, patches and disk are then ours to watch.
- Old recordings to S3 Standard-IA by a lifecycle rule, once the client's retention rules are
  settled (cheaper to keep, costs more to read).

## 12. What is not tested

Everything in AWS: Terraform has never been applied; the first boot, the timers (deploy, backup,
weekly file check), the CloudWatch agent's figures (the disk and memory alarms depend on them),
the backup-missing alarm and its log filter, RDS's event emails, container logs to CloudWatch,
the app's role created by the RDS master user, the database copy from Render, the file copy from
Wasabi, the Origin Certificate behind Cloudflare, `backup.sh restore` over the live database,
`alert-test` through the real mail. (A dump restoring is tested: monthly on the server and in CI,
D-204.)
What is tested: the configuration's syntax (`terraform validate`), the scripts' syntax, and on
every push CI builds and starts this set-up with a stand-in database behind HTTPS, with the API
and the workers signed in as `ccp_app`.
