# Operations runbook

For the person who runs the live copy. Three parts: taking a bad release back (rollback), getting
the service back after a loss (disaster recovery), and what to do when something is wrong
(incidents). Requirement OPS-008; alerts are OPS-006 (DECISIONS D-109).

**Not rehearsed.** Nobody has walked through these steps on the live copy yet (TM-OPS-04). Steps
marked NOT VERIFIED describe how the hosting provider says it works, or what the code does, without
having been tried there. Rehearse sections 2 and 3 once on a quiet day and correct this file.

## 1. What runs where

The live copy is on Render (Blueprint `ccp-staging`, Singapore), address `https://dubdesk.live`.
See DEPLOYMENT.md section 3 for the settings.

| Part | Render service | What it does |
|---|---|---|
| Web server | `ccp-web` (public) | Serves the application, passes `/api` to the API |
| API | `ccp-api` (private) | The application; also looks after stalled work every minute and checks itself |
| Worker | `ccp-worker` | Turns uploads into delivery files, fetches call recordings, makes export bundles |
| Queue | `ccp-redis` | Work queue and sign-in limits |
| Database | `ccp-db` (PostgreSQL 16) | Everything except the audio files |
| Files | Wasabi bucket (outside Render) | Recordings, originals, export bundles, backups |

Where to look first:

- **System status** page in the application (Super Admin): the parts, and **Needs attention**.
- Render dashboard: each service's **Logs** and **Events** (deploys).
- Commands run in the **Shell** of `ccp-api` (Render dashboard > `ccp-api` > Shell):
  `python -m app.cli <command>`. The list is in DEPLOYMENT.md section 5.

## 2. Rollback: taking a bad release back

Every push to `main` deploys by itself once every CI check on it has passed (D-187); a commit whose
CI fails is not deployed. Before a deploy goes live, `python -m app.cli prepare-deploy` runs the
database migrations.

**Preferred: go forward with a revert.** It keeps the history and automatic deploys as they are.

1. Find the bad commit: `git log --oneline -5`.
2. `git revert <commit>` (several: oldest last), push to `main`.
3. Watch CI and the three Render services deploy. Then do the checks in 2.3.

**Faster: Render's own rollback** (NOT VERIFIED on this account).

1. Render dashboard > `ccp-api` > Events > the last good deploy > **Rollback**. Do the same for
   `ccp-worker` and `ccp-web`, to the same commit.
2. Render may switch automatic deploys off after a rollback: check each service's settings and
   switch them on again once a fixed commit is on `main`.

### 2.1 The database after a rollback

Migrations are not undone by a rollback. Nearly every release only **adds** tables and columns, so
older code runs with a newer database and normally the database is left alone. A few early
migrations renamed or dropped (0005 renamed a column, 0008 dropped a table): before relying on
this, read the migrations between the two commits in `backend/app/db/migrations/versions/`.

Only when older code cannot run with the newer database: take a backup first (section 3.1), then
in the `ccp-api` shell `python -m alembic downgrade <revision>` to the revision the older code
expects (each file in `backend/app/db/migrations/versions/` names its `down_revision`). A
downgrade that drops a table loses what was in it.

### 2.2 Settings changed in `render.yaml`

Those apply only after Render dashboard > Blueprints > `ccp-staging` > **Manual sync**. To take
one back, revert the file and sync again.

### 2.3 Checks after any rollback or release

1. `https://dubdesk.live/` opens; `https://dubdesk.live/api/v1/version` answers.
2. Sign in as Super Admin (password, then the authenticator code).
3. **System status**: Ready; **Needs attention**: nothing new.
4. Open a project, a task, and play one recording.
5. Dashboard and Phone calls pages open.

## 3. Disaster recovery

### 3.1 The database is lost or damaged

What exists today:

- **Render's own recovery for `ccp-db`**: NOT VERIFIED. Which backups the current plan keeps, and
  for how long, has not been checked. **Check it now, before it is needed**: Render dashboard >
  `ccp-db` > Recovery. Write the answer here.
- **The platform's own dumps** (`backups/db/` in the file storage): made by
  `infra/backup/backup.sh`, which is written for the Docker Compose set-up (the AWS copy runs it
  daily). **On Render no dump is scheduled** (OPS-004 open). Until one is, Render's recovery is
  the only backup of the live database.

To restore on Render (NOT VERIFIED): Render dashboard > `ccp-db` > Recovery > restore to a point
in time. Render makes a new database: point `ccp-api` and `ccp-worker` at it (the Blueprint's
`fromDatabase` does this when the name is kept), then run the checks in 2.3.

To restore on the Docker Compose set-up: `infra/backup/restore.sh <key>` (it checks the dump's
checksum, stops the backend and both workers, restores, starts them again). List dumps with
`python -m app.cli backup-list`.

After any restore: recordings stored after the backup was taken have files but no rows.
`python -m app.cli storage-orphans` lists them. Tell the project admins which tasks must be
checked.

### 3.2 Files are lost (the Wasabi bucket)

Recordings exist only in the bucket. **There is no second copy** (B-14 open: a second bucket with
its own keys is not set up). A deleted or lost file cannot be brought back.

- Find out what is missing: `python -m app.cli verify-assets` (every file's presence, size and
  checksum; `--deep N` downloads N and hashes them).
- A single file deleted by mistake: ask Wasabi support at once whether the bucket has versioning
  or a recovery window (NOT VERIFIED).
- The database keeps every recording's details, so the list of what was lost is exact.

### 3.3 The encryption key is lost (`DATA_ENCRYPTION_KEY`)

Phone numbers, email addresses of participants, two-step secrets and phone seat passwords (D-130)
are encrypted with it. Without it they cannot be read; nothing else is affected. A copy is kept
where DEPLOYMENT.md section 3 says. If it is truly lost: set a new key, ask every admin to set up
two-step sign-in again (`reset-mfa`), re-enter participants' contact details and save each
moderator's seat password again.

To change the key on purpose: put the new key **first** in `DATA_ENCRYPTION_KEY` (comma, then
the old one), deploy, run `python -m app.cli rotate-keys`, then remove the old one.

### 3.4 Render is down, or the account is lost

1. A new Render account (or the AWS set-up: `deploy/aws/README.md`).
2. New Blueprint from this repository's `render.yaml`; enter the values marked `sync: false`
   (DEPLOYMENT.md section 3): the **same** `SECRET_KEY` and `DATA_ENCRYPTION_KEY`, and the same
   Wasabi keys and bucket. Without the old `SECRET_KEY`, a phone number already registered is no
   longer recognised (D-169); **System status** then says `SECRET_KEY_CHANGED`.
3. Restore the database (3.1) before the first sign-in.
4. Point the domain at the new `ccp-web` (GoDaddy: the `A` and `CNAME` records in DEPLOYMENT.md).
5. Checks in 2.3.

A planned move to another Render account, with the old one still there to copy from, is in
DEPLOYMENT.md, "Moving the hosted copy to another Render account" (D-169).

### 3.5 An admin cannot sign in

- Forgot the password: **Forgot your password?** on the sign-in page, or another Super Admin clicks
  **Send password link** on the user's page.
- Lost the authenticator: another Super Admin clicks **Reset two-step sign-in** on the user's
  page. The last Super Admin: `python -m app.cli reset-mfa <email>` in the `ccp-api` shell.
- No Super Admin left: set `ADMIN_EMAIL` and `ADMIN_PASSWORD` on `ccp-api`, then
  `python -m app.cli create-admin --reset-password`. It also signs that account out
  everywhere and voids its unused password links (it prints `password reset; N session(s)
  ended`). After a suspected takeover, also run `python -m app.cli reset-mfa <email>`:
  otherwise an authenticator the intruder added stays (D-155).
- Two-step sign-in itself is broken for everyone: set `REQUIRE_ADMIN_MFA=false` on `ccp-api`
  (it restarts), fix, and set it back to `true`. While it is off, System status and the alert
  emails say `ADMIN_TWO_STEP_OFF` (D-166).

## 4. Incidents: what to do when something is wrong

The platform looks at itself every minute. What it finds is on **System status > Needs
attention**, with the time of its last look, and it emails the addresses in `ALERT_EMAIL` (set on
`ccp-api`; unset: no email): once when something new is wrong, again when there is more of
something already told (at most once an hour, D-167), again every 24 hours while anything is
still wrong, and once when all is clear.

To prove the emails arrive (after setting or changing `ALERT_EMAIL`, after an email-service
change, after the move to AWS): `python -m app.cli alert-test` in the `ccp-api` Shell sends one
"Test alert" to every address the way alerts go, and says plainly when `ALERT_EMAIL` is empty.

If the last look on System status is old (the part **self-check** says "Stopped: no look for over
5 minutes", and `/health/ready` answers 503 with `"self_check": "stale"`), nothing is watching the
platform and no phone-call recording is being fetched: read the `ccp-api` logs for
`recovery_step_failed` (it names the step) or `operation_check_failed`, then restart `ccp-api`.

| What it says | Likely cause | What to do |
|---|---|---|
| File storage does not answer (`STORAGE_UNREACHABLE`) | Wasabi is down, or the keys were changed | Check Wasabi's status page and the keys on `ccp-api`. Nothing can be recorded, played or exported until it answers again |
| The work queue (Redis) does not answer (`REDIS_UNREACHABLE`) | `ccp-redis` is down or full | Render dashboard > `ccp-redis`. Uploads wait and are processed when it is back (the API sends them again every minute) |
| N recordings could not be processed in the last 24 hours (`RECORDINGS_FAILED`) | A damaged upload, or the worker ran out of memory or disk | The recorder page says **Processing failed**. The moderator records the conversation again (there is no button to process the same upload again). Many at once: look at the `ccp-worker` logs. It clears by itself 24 hours after the last failure; a new failure is emailed within the hour |
| N recordings have waited for processing (`RECORDINGS_STUCK`) | The worker is not running | Render dashboard > `ccp-worker`: is it live? Restart it. `python -m app.cli recover-recordings` sends everything waiting again |
| The recordings of N closed phone calls have been due to be fetched for over 15 minutes (`CALLS_WAITING`) | The worker is not running (or not taking work), so nothing fetches call recordings. 15 minutes is `PROCESSING_STALE_MINUTES` | Render dashboard > `ccp-worker`: is it live? Restart it. The API sends the calls again every minute; the alert clears once they are fetched |
| N phone calls wait for a person (`CALLS_NEED_PERSON`) | The provider listed several calls or none, or the file could not be fetched | **Phone calls** page > Show: Needs a person. Open the task: pick the right call, or **Look for the recording again** |
| N exports asked for over 60 minutes ago are not ready yet (`EXPORTS_WAITING`) | No worker takes exports (stopped, or `EXPORTS_QUEUE` names a queue no worker serves), or an export keeps stopping part-way. 60 minutes is `EXPORT_STALE_MINUTES` | Project > Export: is it still waiting, or being made? Render: is `ccp-worker` live (it also makes exports)? A very large export may just be slow; the alert clears when it is ready |
| N exports failed (`EXPORTS_FAILED`) | A stored file did not match its checksum, or storage was down | Project > Export: the reason is under the export's name. A checksum mismatch means a stored file is damaged: `python -m app.cli verify-assets` |
| N phone numbers belong to people in other projects (`DUPLICATE_PROBING`) | Someone added (or tried to add) many participants whose phone numbers are already in projects they cannot see: possibly testing numbers (D-160) | Audit log, action `participant.duplicate_refused`: it names who. Each person is stopped after 20 a day (429 `DUPLICATE_LIMIT`). If it is real work, a Super Admin links those people to the project |
| Nobody is emailed when something goes wrong (`ALERT_EMAIL_UNSET`) | `ALERT_EMAIL` is empty on the live site, so every alert here shows only on this page | Set `ALERT_EMAIL` to the people who run the platform (comma-separated; on AWS in `deploy/aws/.env`, then `deploy/aws/deploy.sh`), then `python -m app.cli alert-test`; the alert clears at the next check (D-193) |
| Two-step sign-in for admins is switched off (`ADMIN_TWO_STEP_OFF`) | `REQUIRE_ADMIN_MFA=false` on the live site: the emergency switch of section 3 | Fix what needed it, then set `REQUIRE_ADMIN_MFA=true` on `ccp-api`; the alert clears at the next check |
| `SECRET_KEY` is not the one this data was made with (`SECRET_KEY_CHANGED`) | The copy was moved to another server or restored, and `SECRET_KEY` was generated anew instead of carried over (D-169) | Set the earlier `SECRET_KEY` on `ccp-api` (the worker copies it) and deploy. Until then a phone number already registered is accepted a second time; participants added meanwhile carry fingerprints of the wrong key, so look through them for duplicates afterwards |
| Stored phone numbers cannot be read (`ENCRYPTION_KEY_WRONG`) | `DATA_ENCRYPTION_KEY` is not the key the data was stored with (a move or a restore, D-169) | Set the key the data came with (section 3.3). Do not save contact details until it is right |
| The recordings bucket is not set as it must be (`BUCKET_SETTINGS_WRONG`, AWS only) | A setting of the S3 bucket was changed, or never made (it is made by hand in the S3 console, D-171): public access, HTTPS-only policy, encryption, versioning, ACLs or lifecycle rules | The message names each setting. Fix it in the S3 console as docs/DEPLOYMENT_AWS.md 4.1 says; anything about public access first: files may be readable by anyone. `deploy/aws/compose.sh exec -T api python -m app.cli bucket-check` then says `ok`; the alert clears within 15 minutes (D-189) |
| The server cannot read the recordings bucket's settings (`BUCKET_SETTINGS_UNREADABLE`, AWS only) | The server's IAM role lacks the read rights on the bucket's settings, so nothing checks them | Add the `BucketSettings` statement of docs/DEPLOYMENT_AWS.md 4.1 to the role's policy (the AWS account's owner does this); then `bucket-check` as above (D-189) |

Other situations:

| What you see | What to do |
|---|---|
| The site does not open | Render dashboard: are `ccp-web` and `ccp-api` live? Read their logs. A deploy in progress takes a few minutes. If a deploy broke it: section 2 |
| Nobody can sign in | **System status** cannot be reached either: look at the `ccp-api` logs for the database. If the database is down: Render dashboard > `ccp-db` |
| "Too many failed sign-in attempts" for one person | Wait 15 minutes. For everyone at once from one office: the limit is per address too; it clears by itself |
| Emails do not arrive | Resend dashboard (the sending service): is the key valid, is the domain still verified? The API logs say `email` errors. Password links can be sent again from the user's page |
| Phone calls cannot be placed | The task page shows what TxContact answered. An empty answer means the dialer login is refused: check `TXCONTACT_DIALER_USERNAME` / `PASSWORD`. See docs/integrations/txcontact/API_NOTES.md |
| Closed calls end with "No recording was found" although TxContact has the recording | Compare the start time TxContact shows for the call with the time it was made. TxContact's times ran 5 h 30 min ahead on 2026-11-17 (D-131): `TXCONTACT_CLOCK_AHEAD_MINUTES` must be that gap in minutes (`330`) on the API and the worker. After fixing it, click **Look for the recording again** on the call |
| The site is slow | `ccp-api` logs: lines `slow_request` and `slow_query` name the request and its time. More web processes: `WEB_CONCURRENCY` |

### 4.1 A security incident (an account misused, data seen by the wrong person)

1. **Stop it:** the user's page > **Disable account**, and **Sign out everywhere**. For a
   suspected stolen admin session also **Reset two-step sign-in**.
2. **See what happened:** **Audit log**, filtered by that person and by day. Every sign-in,
   download link, export and change is there with the address it came from.
3. **Close the door:** if a secret may be known (a password in a chat, a key in an email), change
   it at its source (TxContact, Wasabi, Resend) and on `ccp-api`. The TxContact dialer password
   that arrived by email on 2026-11-13 should be changed in any case.
4. **Tell:** the project's owner and, where participants' personal data is concerned, whoever is
   responsible for them under the project's consent text. Write down what was seen, when, and
   what was done.

### 4.2 After any incident

Add a line to DECISIONS.md (what happened, what was changed) and correct this runbook where it
was wrong or missing.
