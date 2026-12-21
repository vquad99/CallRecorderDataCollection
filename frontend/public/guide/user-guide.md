# User guide

Conversation Collection records two-person conversations, face to face in the web browser or over
a phone call (section 7a). It keeps each participant's consent, checks the sound quality on its own, and lets a person approve
or reject every recording.

Website: **https://dubdesk.live**. Use a current Google Chrome or Microsoft Edge on a computer.

Words in **bold** are the exact labels you see on screen. In a table, a row's actions are small
icons: point at one to see its name (for example the pencil is **Edit**).

Dates and times are in India time, written the Indian way, for example 17 Nov 2026, 1:57 pm IST.

---

## 1. Who does what

| Role | What they do | Menu they see |
|---|---|---|
| Super Admin | Everything: users, projects, settings | Dashboard, Projects, Tasks, Phone calls, Participants, Camera and mic, Users, Settings, Payments, Audit log, System status, Guide, Practice |
| Project Admin | Runs projects they belong to: participants, tasks, who records, who checks, downloads, payments | Dashboard, Projects, Tasks, Phone calls, Participants, Camera and mic, Payments, Audit log, Guide, Practice |
| Moderator | Adds their own participants, makes tasks from them, and records conversations on their tasks | Dashboard, Projects, Tasks, Phone calls, Participants, Camera and mic, Guide, Practice |
| QC Executive | Listens to recordings and approves or rejects them | Dashboard, Projects, Tasks, Camera and mic, Guide, Practice |
| SQC | Checks a random share of the recordings QC passed, and approves or rejects them | Dashboard, Projects, Tasks, Camera and mic, Guide, Practice |
| Client Viewer | Sees the progress of their projects | Dashboard, Projects, Camera and mic, Guide, Practice |
| Participant | The person being recorded; has no login, uses a private link | (their own private page, with the camera and microphone check) |

People only see projects they have been added to. The Super Admin sees every project.

A project has its own menu beside the side menu (Progress, Team, Participants, Tasks, Audio rules,
Rules, Languages, Retention, Export; on a phone, a row of buttons at the top) for the Super Admin
and Project Admin only. Everyone else sees the project's **Overview**: a short summary (name,
description, recording type, daily target, and whether it accepts new work).

Each page is its title with its buttons, one row of filters, then its parts, each in a white
panel with its title on a bar at the top and its table, chart or fields under it. Where this guide
says a **card** (for example the **Device details** card), it means one of these panels.

---

## 2. Signing in

**First time.** The Super Admin adds you. You get an email from **no-reply@dubdesk.live** with the
subject **"You have been invited to Conversation Collection"**. Click the link (it works for 72
hours), type a password twice (12 to 128 characters, not your email) and click **Set password**.
A password that is easy to guess is refused with the reason: fewer than 5 different characters, a
run such as abcdefgh or 12345678, or a common word or your own name with numbers added
("Password2026!"). A short sentence of your own works well.
Then sign in at https://dubdesk.live with your email and password.

**Typing mistakes.** An empty box, or an email without @, is pointed out under the box before
anything is sent: **Enter your email address.**, **Enter your password.**, **Enter your full
email address, for example name@example.org.** A wrong password says **Invalid email or
password**.

**Forgot your password.** On the sign-in page click **Forgot your password?**, type your email,
click **Send reset link**. The emailed link works for 30 minutes. At most 3 links per hour.
Only the newest link works: asking again ends the links sent before.
A link that has expired or was used already says **This link is invalid or has expired**; click
**Request a new link** on that page.

**Signed out by itself.** After 3 hours without use, and after 12 hours in any case. An open recording or phone call keeps you signed in.
Two minutes before, a strip says **You will be signed out in under 2 minutes.** Click **Stay
signed in** to carry on. If the session has already ended, the sign-in page opens and says
**Your session has expired**.

**The server is away for a moment** (an update, a lost connection): instead of the sign-in page
you see **Cannot reach the server. You are still signed in. Try again in a moment.** The page
tries again by itself every 5 seconds; **Try again** asks at once.

**Locked out.** After 5 wrong passwords in 15 minutes the account waits 15 minutes. You see
**"Too many failed sign-in attempts. Try again later."** If strangers try your account from many
places, you can still sign in from a place you used in the last 30 days.

**Two-step sign-in.** With it, signing in needs your password and a 6-digit code from an
authenticator app on your phone (Google Authenticator, Microsoft Authenticator or another one).

- **Super Admin and Project Admin must have it.** The first time you sign in, the only page you
  get is **Set up two-step sign-in**. Type your password and click **Turn on two-step sign-in**.
  In the authenticator app choose to add an account and **scan the code** on the page. (No
  camera? Click **Cannot scan? Type the key instead**: type the key shown, or **Copy key**; on a
  phone, **Open in an authenticator app on this device** adds it for you.) Type the 6-digit code
  the app shows and click **Confirm**. The application opens. Until it is set up the page has no
  menu.
- **Everyone else may turn it on**: click your name at the top right, then **My account →
  Two-step sign-in**, and do the same.
- **New phone:** on **My account**, turn it off with your password and a current code, then set
  it up again with the new phone.
- Type the code with or without the space the app shows.
- Turning it on signs you out on your other devices.
- If someone enters your password with a wrong code, you get an email. If it was not you, change
  your password (**Forgot your password?**). After 10 wrong codes in 15 minutes the account
  waits 15 minutes, even with the right code.
- **Lost phone:** ask a Super Admin. On your user page they click **Reset two-step sign-in**. You
  are signed out everywhere; sign in with your password and set it up again. (For the last Super
  Admin, the person who runs the server uses `python -m app.cli reset-mfa <email>`.)

**My account** also has **Change password** and **Signed-in devices**: each device is shown like
"Edge on Windows · 127.0.0.1"; **Sign out** signs out another device. **Signed-in devices** lists
only devices that are still signed in.

**Phone seat** (moderators who make phone calls): **My account** shows your **Seat number** and
your **Seat password**, hidden. Click **Show** to see the password, **Hide** to cover it again.
You do not need them to make calls: the portal signs your phone line in by itself (section
7a). You need them only if your admin asks you to use TxContact's Chirp app. Each time you
click **Show**, it is written in the audit log.
No seat, or no password yet? Ask your Super Admin.

**Install the application.** On **My account**, **Install the application** puts Conversation
Collection among your applications: it then opens in its own window from the desktop or the
phone's home screen. Click **Install** when the button is there; otherwise the card says how to do
it in your browser (Chrome or Edge on a computer, Chrome on Android, Safari on iPhone). It still
needs a connection: nothing is kept on the device. Without a connection you see **You are
offline**; click **Try again** when it is back.

**A new version.** When the application has been updated while your page was open, a bar at the
bottom says **A new version of the application is ready**. Click **Reload** when you are not in
the middle of a recording, or **Later**.

**Sign out**: the **Sign out** button at the top right. It signs you out in every tab of the
browser. If the server cannot be reached you stay signed in, and a strip says **You are still
signed in: the server could not be reached. Try Sign out again.**

**Page names.** Each page names itself in the browser tab, for example **Audit log ·
Conversation Collection**. A project's pages add its code (**Progress · HINDI · Conversation
Collection**), so several open tabs can be told apart.

**On a phone**, **Menu** opens the side menu over the page. Tap beside it, press Escape or choose
a page to close it.

**Wide tables.** On a narrow screen a wide table, or a wide example in this guide, scrolls
sideways inside its frame: swipe it. With a keyboard, press Tab until the frame is outlined in
blue, then use the left and right arrow keys.

**Printing.** Any page prints without the menus, and long tables print all their rows. The
**Progress** page prints as a report (section 4).

### Check your camera and microphone

**Camera and mic** in the side menu (every role) shows, for the **Microphone** and the **Camera**,
whether this browser lets the site use it:

- **Allowed**: it may be used.
- **Blocked**: it may not. The page says how to allow it: click the lock or settings icon at the
  left of the web address, set it to **Allow**, then reload the page. On a phone, also check the
  phone's own settings for the browser.
- **Not asked yet**: the browser asks at the first test; choose **Allow**.
- **Not known yet**: this browser does not say; the test finds out.

The words change at once when someone allows or blocks it in the browser's settings.

**Test microphone** turns it on: speak, and the bar moves when it hears you. **Test camera** shows
its picture. **Stop test** turns it off. If access is taken away or the device is unplugged during
a test, the test stops and says so. When a test cannot start, the page says why: blocked, none
found on this device, or in use by another app. Nothing is recorded or sent.

### Guide and Practice

**Help** in the side menu (every role) has two pages.

**Guide** is this guide inside the platform, with only the parts for your role. If you may read
more than one role's guide, click a role's name at the top: admins read every role's guide;
moderators, QC Executives and SQCs also the participant's, to help participants. **Find in
guide** keeps only the parts with every word you type. **Contents** lists the parts: click one to
go to it. On the Moderator, QC Executive, SQC and Participant guides, **Try it in Practice** opens
Practice for that role. The pictures in this guide were taken in Practice, with sample data.

**Practice** lets you try a role's real screens on a sample project (**Practice project (sample
data)**), and nothing is saved. Admins may practise as **Moderator**, **QC Executive**, **SQC** or
**Participant**; everyone else as their own role and as **Participant**. Click **Practise as
Moderator** (or another role).

- A bar at the top says **Practice as Moderator: sample data, nothing is saved or sent.** It is
  on every page, the sign-in page too. The buttons work as in real work, on sample people, tasks
  and recordings. No real data is read or
  changed, no phone rings and no email goes out.
- Phone calls are pretend: after **Start call**, click **A answered – call B** and **B answered –
  start recording** yourself. **Listen** plays a sample recording, not your own voice.
- A few actions, such as downloads and emailing a link, say **This is not available in practice.
  Nothing was sent.**
- Practice is on in that browser tab only. Reloading the page starts it again from the start.
  **Exit practice** (in the bar, or at the top right where **Sign out** usually is) brings back
  your real work.

---

## 3. How a recording moves through the platform

```mermaid
flowchart LR
  A[Draft] -->|Moderator chosen| B[Assigned] -->|Start session| C[In progress]
  C -->|Recording saved| D[Recorded] -->|Send to QC| E[Audio QC]
  E -->|Pass| F["SQC check (only if picked)"] -->|Approve| G[Approved]
```

| Step | Task status | Who | What happens |
|---|---|---|---|
| 1 | Draft | Project Admin | Creates the task with two participants |
| 2 | Assigned | Project Admin | Chooses the Moderator (status changes by itself) |
| 3 | In progress | Moderator | Starts the task |
| 4 | Recorded | Moderator | The recording is saved and checked automatically; the Moderator listens, then clicks **Send to QC** (or **Record again**) |
| 5 | Audio QC | QC Executive | Answers the QC checklist, then Pass, Reject, or Send back for consent |
| 6 | SQC check | SQC | Only for the recordings picked at random after a pass. Listens and gives the final word: **Approve** or **Reject** with a reason. Not the QC Executive who passed it, nor anyone who recorded it |
| 7 | Approved | - | Done; the recording can be downloaded with its consent form |

**Pass** at step 5 makes the task **Approved** at once, unless it is picked at random for the SQC
check (step 6). The project's **Rules** set the share that is picked (**Recordings checked by SQC
(%)**, 10 by default; 0: none). Tasks that waited in **Admin review** before the SQC check came
now wait for the SQC.

In a project whose **Consent** is **Upload**, QC also checks each person's signed consent form.
When the recording is fine but a form is not, QC sends the task back: it shows **Consent form to
fix** until the moderator uploads a new form and sends the same recording back to **Audio QC**
(nothing is recorded again).

A task can also be put **On hold** or **Cancelled** by the Project Admin, with a reason.
**Approved**, **Rejected** and **Cancelled** are final. There is no "send back to record again":
to record a rejected conversation again, create a new task.

---

## 4. Super Admin

### Users

**Users → Add user**: type **Email** and **Name**, tick one or more **Roles**, click **Add and send
invitation**. The person gets the invitation email and sets their own password. You never see or
set it. A name of spaces alone is not accepted.

**Users → Import CSV** adds many people. The file's first line must be exactly:

```
email,display_name,roles
```

Roles are written as codes: `SUPER_ADMIN`, `PROJECT_ADMIN`, `MODERATOR`, `QC_EXECUTIVE`,
`CLIENT_VIEWER`, `SQC` (the page lists them too). Separate several roles with a semicolon. **Download
sample CSV** gives a file to fill in. Click **Choose a CSV file**, then **Preview**, check the
problems column, then click **Import N valid rows**. Up to 1000 rows.

Click a name to open the user. There you can change the name, email or roles (**Save changes**),
**Disable account** / **Enable account**, **Send password link** (a new invitation, or a reset link
if the password is already set), and **Sign out everywhere** (it says how many sessions it signed
out). Users are never deleted, only disabled. Taking the **Moderator** role away gives the
participants they added or were given back to the project's admins. The **Users** list keeps its
search, filters and page when you open a person and go back.

**Phone calls → Phone seat** (moderators only): on the moderator's user page, under **Phone
calls**, type the seat number TxContact gave for them (for example `80003`) in **Seat number**,
and the seat's password from TxContact in **Seat password**. Click **Save phone seat**. Their
phone calls go through that seat. While they are signed in, the portal signs their phone
line in with the seat number and password by itself: they do not need the Chirp app.
One seat per person; leave **Seat number** empty for moderators who do not make phone calls
(this also removes the password). The **Users** list shows each seat in the **Phone seat** column.

- The password is saved in secret form. To change it, type the new one and save. Leave **Seat
  password** empty to keep the saved password.
- To see the saved password, click **Show** next to **Saved password**. Each time is written in
  the audit log. The moderator can also see it on their own **My account** page.

**Tasks and Activity**: lower on a user's page you see their work, the latest first, 25 at a time
(**Next** for more).

- **Tasks**: every task they created, held as moderator or QC executive (now or before), or moved
  on (for example an SQC decision). **Their part** says which, for example "Moderator (now) ·
  Changed the status". Click a task code to open the task.
- **Activity**: what they did on the platform: sign-ins, tasks, recordings, calls, participants
  and checks. Click **Task** to open the task an entry is about.
- **Export Excel** / **Export CSV** on each card's title bar save all of it as a file, not only
  the page shown: their tasks with all their details and their part, or every entry of their
  activity.

The number of active accounts is limited by **Settings → Staff accounts**.

**View as** (Super Admin only): on **Users**, click **View as** on a person's row to see the
platform exactly as that person does: their menu, their projects, their tasks. A yellow strip says
who you are viewing as. Nothing can be changed while viewing; every button that would save
something is refused. Click **Stop viewing** to return to your own view. Starting and stopping are in the
audit log under your own name.

To see a participant's own page, open the project's **Participants** page and click the eye
(**Their page**) on the row (Super Admin only). It is the page the participant sees, without the
consent buttons.

### Projects

**Projects → New project** (only the Super Admin can create projects):

- The **project code** is given by the platform: `PRJ0001`, `PRJ0002`, and so on. You do not type it.
- **Name** (one line), **Description**.
- **Recording type**: choose **Face-to-face** or **Phone call**. A project records one type; for
  the other, make another project (the client's mix of face-to-face and phone is two projects).
  **Create project** waits until one is chosen. Phone calls are new: read section 11 first.
  It cannot change once the project is made: the **Overview** then shows it as text.
- **Face-to-face target** or **Phone call target (hours per day)**, for the chosen type: the daily
  goal shown on dashboards.
- **Who may see participant phone numbers**.
- **How participants give consent**: **Online** or **Upload** (see **Consent** under **Rules**
  below). **Create project** waits until one is chosen, and it cannot change once the project is
  made: for the other way, make another project.
- **Consent form text**: what participants read and agree to. A sample text is already filled in;
  change it to fit the project. Change **Consent policy version** whenever you change the text.

The project's other rules (speaker ages and details, pairing, approval) are not on this form:
a new project starts with the usual ones, and you change them under its **Rules** (below).

A project made before one type per project may still allow both. It keeps working as it is, and
**New task** still asks which type. Its **Overview** says "This project allows both types. Choose
one: from now on a project records one type.", and **Save project** waits until you choose one;
the other type's daily target goes to 0. Tasks already made keep their type. The project list
shows each project's **Recording type**.

After **Create project** you return to the project list. A new project starts as **Draft**: click
its code to open it and, on **Overview → Status**, click **Make active**. Only **Active**
projects accept new tasks and recordings, and only they appear in **New task**.

The **Status** card has a button for each next step: **Make active**, **Pause**, **Mark as
completed**, **Archive**, and **Reopen** for a completed or archived project. Each asks you to
confirm; archiving or reopening also needs a reason.

An archived project is read only: its **Overview**, **Rules**, **Audio rules**, **Languages** and
**Retention** say **Read only. Reopen the project to change it.** Its team can still be changed.

Archived projects are not in the project list. To see them, click the small archive icon beside
**New project** (its name, **Archived projects**, shows when you point at it). That opens
**Archived projects**, with a search; open one to reopen it, or click **Back to projects**.

The project list keeps its search, status and page in the address: open a project and use the
browser's Back button to come back to the same list. When nothing matches, the list says **No
projects match** and offers **Clear filters**.

The project's menu:

- **Overview**: the project settings and its status.
- **Progress**: what was collected against the project's targets (below, **Progress**).
- **Rules**: what the project asks of its speakers, how consent is given, who gives the final
  approval, what QC checks, what the moderator fills and reads, long pauses and the targets
  (below). Everyone in the project can read them; only admins change them.
- **Team**: add people with **Add people**. A person's roles come from their account, so give a
  person the right role under Users first. **Remove** asks first. You cannot remove someone whose
  tasks here still need them: a moderator with a task not yet sent to QC (assigned, in progress,
  recorded, on hold, or a consent form to fix), or a QC Executive with a recording still to
  check. The window names the tasks: reassign them first, or let them reach QC.
  **Adds participants**: tick a moderator to let them add participants of their own in this
  project. **Creates tasks**: tick a moderator to let them make tasks from their own people.
  Nobody is ticked at the start, so no moderator adds people or makes tasks until you allow
  them. Unticking stops new additions or tasks; their people and tasks stay theirs. A tick is
  saved at once and shows **Yes** straight away; if it cannot be saved, it goes back and the
  page says why.
- **Participants**: the project's participants (section 5).
- **Tasks**: every task of this project, with the same search, status and recording type filters
  as the Tasks page. **New task** here starts with this project already chosen.
- **Audio rules**: the sound format and limits the automatic check uses. Defaults: face-to-face
  16 000 Hz, 16-bit, mono; phone calls 16 000 Hz, 16-bit, stereo (TxContact records calls in
  stereo). Both allow at most 25 % silence and no clipping (**Maximum clipping (%)** 0): a
  recording that is too loud in places fails the check and cannot be sent to QC. Empty the box
  only if the client accepts some clipping. A phone recording with one channel fails the check
  with "A track is missing".
- **Languages**: the languages allowed for participants, chosen from a list (for example Hindi,
  Tamil, English (India)). For a language the list does not have, choose **Other (type the
  code)** at the end of the list and type its code in **Language code** (for example `sw` for
  Swahili, `fil` for Filipino or `en-US`). **Add language** waits until the code is well
  formed. When a project has languages, every participant must match one.
- **Retention**: **Days to keep files**, for the four kinds the platform keeps per
  recording: **Browser original captures** and **Face-to-face 16 kHz WAV** (face to face),
  **Phone system mixed recordings** and **Phone call 16 kHz WAV** (phone calls). Once an hour the
  platform deletes, for good, a file older than its kind's days (counted from when it was
  stored), but only when its task is closed (approved, rejected or cancelled): a file of a task
  still open is kept whatever the rule says. Each deletion is in the audit log. Leave a box empty
  to keep that kind of file. Each box shows a faded example under it (for example `365` for one
  year).

### Rules (project admins)

Each client's rules are the project's own: open the project, click **Rules** and then the section
under it (Speakers, Consent, Approval, QC checklist, Device details, Reminders for moderators,
Audio and progress, Targets, Export format), change what you need and click **Save rules** at the
top of the section. Each section is saved on its own. A new project starts with the values below,
and older projects have them too. Every change is saved in the audit log with the project.

**Save rules** saves only that section. The other sections and the Overview stay as they are
saved now, even when someone changed them in another tab after you opened the page. If someone
saved the same section after you opened it, nothing is saved and the page says **Someone else
saved this project after you opened it. Reload the page to see their changes, then save again.**
Leaving a section (or the Overview, Audio rules or Retention) with changes not saved yet asks
**Leave without saving?**: **Stay** keeps them, **Leave** drops them. Closing or reloading the
browser tab asks too.

- **Speakers**
  - **Youngest speaker age** and **Oldest speaker age** (20 and 60 at the start; any of 1 to
    120, the youngest not above the oldest). Checked when someone is added to the project, when
    their age is changed in it, and when a task is made. Someone already in the project keeps
    their age; if it is outside, they cannot be put on a task here.
  - **Conversations per speaker (at most)**: how many tasks one person may be on in this project.
    Empty (no limit) at the start. Cancelled and rejected tasks do not count.
  - **Speaking time per speaker (minutes, at most)**: 30 at the start. Each conversation counts
    half its recording's length for each of its two speakers: someone who talked 10, 20 and 30
    minutes with three others has 30 minutes. Someone who has it gets no new task, and a task of
    theirs made before is not recorded (**Start recording** and **Start call** say so: cancel the
    task, or pair someone else). Cancelled and rejected tasks do not count. Leave it empty for no
    limit. The number of speakers the project needs (for example 260) is **Speakers** under
    **Targets**.
  - **Each pair of speakers only once**: ticked at the start. Two people who already share a task
    cannot be put on another one together. Untick it to allow it.
  - **Speaker 1 has the lower speaker ID**: ticked at the start. A new task needs **Participant A**
    (Speaker 1) to have the lower speaker ID: for 102 and 105, Speaker 1 is 102 and Speaker 2 is
    105. **New task** says to swap them if not (section 6). Untick it to allow either order. Tasks
    made before stay as they are.
  - **Take a task back after (hours)**: a task given to a moderator and not recorded after this
    many hours becomes unassigned again by itself, so it can be given to someone else. A new
    project starts at 48. Leave it empty for never (a project made before this rule is empty
    until you set it). A recording or a call under way is never interrupted, and nothing is
    taken back while the project is paused. After **Resume** (or **Record again**) the hours count
    from that moment.
  - **Speaker details needed before a task**: a box for each speaker detail, grouped as on the
    participant form. All are ticked at the start. **Add participant** asks for the ticked ones
    (marked *), and a task is made only for people who have them; the others may stay empty.
  - **Bank details or UPI ID needed for each participant**: ticked at the start. **Add
    participant** (and **Add many**) then needs the bank account or a UPI ID for each person, to
    pay them. Someone added before gives them at their next **Edit**. Untick it when this project
    pays people another way.
  - **People a moderator adds need an admin's approval**: ticked at the start for a new project
    (projects made before keep their choice). Keep it ticked so a
    moderator cannot start recording with people you have not checked: each person a moderator
    adds shows **Waiting for approval** until a Super Admin or Project Admin clicks **Approve**
    (the tick icon) on their row, on the **Participants** page or the project's **Participants**
    tab. **Waiting for approval only** beside the search lists just them. No task is made with
    them until then. People added before the tick, and people an admin adds, never wait.
    Unticking it lets everyone waiting go on tasks.
- **Consent**: how participants give consent, chosen on **New project** and shown here; it
  cannot change (for the other way, make another project). One of two:
  - **Online (participant agrees on their personal page)**: the platform emails each person the
    consent form when they join, and they agree online (section 5, **Consent**). Every project
    made before this option is Online.
  - **Signed paper form (photographed at the session)**: nothing is emailed. The person signs a
    paper consent form; when the session starts, the moderator takes a photo of it and of their
    address proof on the task page (section 7, step 3). The photographed form is their consent.
    **Pages in the signed consent form** (2 at the start; 1 to 10): the camera asks for a photo
    of each page, and the pages are saved as one PDF. Choose **1** for a one-page form: the camera
    takes one photo. Forms already saved stay
    as they are. Click **Save rules** after a change.
  A project made before this was fixed may have been switched from Upload to Online: its uploaded
  forms stay on file but no longer count, and those people agree online.
  In both kinds of project, **Pages in the address proof** and **Pages needed** (2 and 1 at the
  start: an ID card's front and back, the back optional): the camera asks for a photo of each
  page in turn. After the pages needed, the moderator may click **Skip page 2 and send** when the
  paper has no more. One photo is saved as it is; several are saved as one PDF. **Pages needed**
  is never more than **Pages in the address proof**. Address proofs already saved stay as they
  are. Click **Save rules** after a change.
- **Approval**: **Recordings checked by SQC (%)**, 0 to 100 (10 for every project at first).
  After QC passes a recording, this share of them, picked at random, waits for an SQC to approve
  or reject it; the others are **Approved** at once. 0: a QC pass approves every recording.
  Tasks already waiting stay. Add at least one SQC to the project's **Team**, or picked tasks
  wait with nobody to check them.
  **QC takes at least the recording's length**: ticked at the start. The QC Executive can
  **Pass**, **Reject** or **Send back for consent** only after the recording's length has passed
  since they first opened the task: a 10-minute recording, 10 minutes (section 8). Untick it to
  let QC decide at once.
- **QC checklist**: the questions the QC Executive answers **Yes** or **No** for every
  recording (section 8). It starts with the default 28 questions (the first client's): 13 about
  the conversation (for example "The conversation is between exactly two speakers"), where **No**
  fails the recording, and 15 about each speaker (for example "Is speech intelligible?"), which
  are only noted. Each question is a block with:
  - **Question**: the words QC reads (at most 200 characters).
  - **Applies to**: **Conversation** (answered once) or **Each speaker** (answered for both).
  - **Fails when the answer is**: **No**, **Yes** or **Never** (an observation: the answer is only
    noted).
  - **Required (answered before Pass)**.
  - The arrows move it up or down; the bin removes it.
  To add one, type its **Key** (lowercase letters, digits and _, like `speech_intelligible`; it
  names the answer in the delivery and cannot be changed later) and the **New question**, then
  click **Add question** (it starts as a conversation question that fails on No; change it in its
  block). **Reset to the default list** puts the 28 questions back. At most 60 questions. The
  list is saved with **Save rules**; answers already given keep the questions as they read then.
- **Device details**: what the moderator fills for each speaker of every conversation before
  **Send to QC** (sections 7 and 7a). Under **Asked for each speaker**, a box for **Device make**,
  **Device model**, **Bluetooth earphones used (Yes / No)**, **Wired earphones used (Yes / No)**
  and **Loudspeaker on (Yes / No)**. All five are ticked at the start. A recording goes to QC only
  when the ticked ones are filled for both people; untick them all to ask none. The call type
  (Telephonic or Face-to-face) comes from the task.
- **Reminders for moderators**: the short note the moderator reads on the recorder before
  **Start recording** and on the call card before **Start call**.
  - **Ask each speaker to start with their speaker ID** (ticked at the start), and **What each
    speaker says**:
    - **Only the speaker ID, digit by digit** (at the start, the client's rule): no name or other
      personal details; the ID is said digit by digit in English, as the client's files name it
      (**Speaker IDs** under Export): speaker 102 says "one zero two", speaker 12 (ID 012) says
      "zero one two". The note shows, for each of the two, "Asha Naik, speaker ID 012: “zero one
      two”" (the name only for people who may see it, to tell who is who).
    - **First name and speaker ID**: the note shows "I am <first name> and speaker ID P000123".
  - **Talk about**, **Avoid**, **Face-to-face tips**, **Phone call tips**: one entry per line (at
    most 20 lines, 200 characters each). They start with the default text: talk about daily
    activities, education, agriculture, food and cooking, travel, shopping, health and fitness in
    general, weather, work and hobbies; avoid politics, religion, obscene talk, hate or killing,
    other sensitive topics and personal information; face-to-face: a quiet place, both stay in
    one place, the recording device between the two speakers no more than 2.5 feet from each
    mouth; phone: a quiet place, the handset near the mouth with the loudspeaker off, no
    ringtones or notification sounds.
  - **Reset to the default text** puts that text back.
- **Audio and progress**:
  - **Long pause (seconds)** (3 at the start; 1 to 30): a silence inside the conversation longer
    than this is a long pause. The automatic check counts them (**Long pauses**, section 8).
  - **Long pauses need a listen** (not ticked at the start): when ticked, a recording with a long
    pause is marked **Listen and decide**; otherwise the pauses are only shown.
  - **Completed minutes count**: **Effective speech (the time someone speaks)** (at the start) or
    **Full length of the recordings**: what the **Progress** page and the dashboard count as
    completed for approved conversations. Payments always count the full length.
  The longest recording allowed stays on the **Audio rules** page.
- **Targets**: what the **Progress** page compares the project with. An empty box is no target.
  - **Hours completed** (empty at the start; above 0, at most two decimals), counted as
    **Completed minutes count** says;
    **Speakers** (500) and **Conversations** (600).
  - **Age bands (percent of speakers)**: a line per band with **From age**, **To age** and
    **Percent**; the default bands at the start: 20-30 40%, 30-40 30%, 40-50 20%, 50-60
    10%. A band takes the ages from its first age up to, but not including, its last; the band
    that ends highest also takes its last age (a speaker of 30 is in 30-40, one of 60 in 50-60).
    The percents must add up to 100. **Add age band**, the bin to remove one, **Reset to the
    default age bands**.
  - **Gender (percent of speakers)**: **Male (%)** and **Female (%)**, 50 and 50 at the start;
    both empty for no gender target.
  - **Face-to-face and phone (percent of approved conversations)**: shown only for a project made
    before one type per project that still records both; 50 and 50 at the start.
  - **Districts (by native district)**: a line per district with its **State**. None at the start;
    **Use the Konkani-region districts** fills in North Goa and South Goa (Goa), Uttara
    Kannada, Udupi and Dakshina Kannada (Karnataka), Sindhudurg, Ratnagiri and Raigad
    (Maharashtra). Each listed district is expected to give an equal share of the speakers
    (12.5% each for 8). **Add district** adds one; the bin removes one.
  The line under a wrong list says what is wrong (for example "The percents add up to 90, not
  100."), and **Save rules** waits until it is right.
- **Export format**: how the project's exports are laid out and named (see **Export a project**).
  - **Layout of an export**: **Speaker-pair format** (at the start, for every project)
    or **The platform's own layout** (a folder per kind of recording with each recording's details
    file and consent record, as before).
  - **Speaker IDs**: **Number (P000123 is 123)** (at the start; at least 3 digits, so P000007 is
    007) or **Participant code (P000123)**.
  - **Conversation IDs**: **CON + number (CON045)** (at the start; T000045 is CON045) or **Task
    code (T000045)**.
  - **Audio file name**: made of `{a}` and `{b}` (the two speakers' IDs), `{a_pin}` and
    `{b_pin}` (their native PIN codes) and `{conversation}` (the conversation ID), with letters,
    digits, `_` and `-` between them. It starts as
    `{a}_{b}_{a_pin}_{b_pin}_{conversation}`. It must hold `{conversation}`, so every name is
    unique. The line under it shows an example, such as "e.g. 001_002_570001_576101_CON001.wav".
  - **Reset to the default format** puts all four back.
  Exports already prepared keep the layout they were made in.

Tasks made before a change stay as they are.

### Progress (project admins)

Open the project and click **Progress** (right after **Overview**). Only the people who run the
project see it.

**Download or print.** At the top, **Figures as of …** says when the figures were read; reload the
page for newer ones. **Download Excel** saves a workbook with a sheet for each table: About, Key
figures, Speakers by age and gender, Speakers by district, Conversations to make, Capacity,
Balance, Conversations by status and Completed. **Download CSV** saves the same figures as one
table, for other tools. **Print or save as PDF** opens the browser's print: the page prints as a
report, with no menus or buttons, every row, the definitions included, and the project and the
time on top. Choose **Save as PDF** as the printer to keep a file. Each download is recorded in
the audit log. The Export page's **Progress report** is a different file, with one row per task.

The page is plain tables under headings, from the top:

- One line of figures: **Completed** (the approved conversations' effective speech, or their full
  length, as the project's **Completed minutes count** says, against **Hours completed**),
  **Approved conversations** (against the target), **Speakers** (people with at least one
  approved conversation, against the target), **Registered** (people in the project, and how many
  reached the **Conversations per speaker** limit or the **Speaking time per speaker** limit) and
  **Effective speech** (how much of the
  recorded audio is speech).
- **Still needed**: what kind of participants to recruit, and how many conversations to make, to
  reach the targets. A sentence first, for example "To reach the targets: 495 more speakers and
  595 more conversations. Even if every one of the 6 registered speakers records 2 conversations,
  594 more speakers are needed for the 595 conversations still to make." Then:
  - **Speakers by age band and gender**: a row per age band (and **Other ages**, **Not given**
    when anyone is in them), columns **Male**, **Female** and **Total**, and a **Total** row. Each
    cell shows in bold the speakers **still needed** (green 0 when none), and under it the
    **target**, those **done** (with an approved conversation) and those **registered** (in the
    project, no approved conversation yet: they still have to record). Point at a cell to read it
    in words.
  - **Speakers by native district**: a row per listed district with its **Target**, **Done**,
    **Registered** and **Still needed**, then other districts and a **Total**. With no districts
    listed it says so.
  - **Conversations**: the **Target**, **Approved**, **Open tasks** (not started, in progress,
    waiting for QC or approval) and **Still to make** (by type too in a project that records
    both).
- **Balance against the targets**: one table with a section each for **Age bands**,
  **Gender**, **Face-to-face and phone** (only in a project that records both) and **Districts**.
  For each group: under **Actual** the count, the percent and a bar with a tick at the target;
  under **Target** the target percent and the **Variance**: actual minus target, "+4%" above
  (green), "−6%" below (red). Age, gender and districts are shares of the speakers with an
  approved conversation, each counted once, with their details as they are now (district: native
  district); people without that detail are under **Not given**. Face-to-face and phone are shares
  of the approved conversations. The first 10 districts are shown; **Show all** shows the rest.
- **Conversations by status**: a table of the tasks by stage (approved; waiting for QC or
  approval; in progress; not started; rejected; cancelled) with each count and share.
- **Completed**: for approved conversations and for those recorded but not yet approved, how many,
  their full length and their effective speech; and how many approved ones are not measured yet.
- **How these are counted** (click to open) at the foot gives these definitions.

**How "Still needed" is worked out.** A group's target is the **Speakers** target shared out by
the age band's percent times the gender's percent (500 speakers, 20-30 at 40 % and male at 50 %:
100), or a district's equal share, in whole people that add up to the target exactly: each group
first gets the whole part of its share, and the people left over go to the groups with the
largest fractions (the first in order on a tie; 500 over 8 districts is 63 for the first four and
62 for the others). **Still needed** is the target less those done and those registered, never
below 0. A total adds up its groups: extra people in one group do not fill another, and people
without an age or gender fill none. **Conversations still to make** is the target less the
approved conversations and the open tasks. The line under **Still needed** says whether the
registered people can give the conversations still to make: each conversation takes two people,
each person gives at most the project's **Conversations per speaker** and, when the project says
so, each pair talks only once. If they cannot, it says how many more speakers are needed.
**Registered** counts how many registered people reached the limit.

The project's **Participants** page says the same in one line for the people who recruit:
"Still needed: 495 speakers to recruit for the target of 500. Which ages, genders and districts:
see Progress." The line is read again each time someone is added, edited or deleted on that page.

**Effective speech** is the time someone speaks: the recording without its silences (quieter than
−50 dBFS on every channel; on a phone call, speech on either side counts once). Gaps under 0.3 s
between words count as speech, and a click under 0.1 s on its own does not. It is measured by
level, so a loud background noise counts as speech; QC listens for noise. Recordings made before
this measurement are measured in the background shortly after the update; until then they count
as no effective speech and the page says how many.

### Settings, System status, Audit log

- **Settings**: one section, **Capacity targets**, with **Save targets** on its title bar. **Staff accounts**, under **Account limit**
  (marked **Enforced**), refuses new or re-enabled accounts above the number. The figures under
  **Planning figures** are for reference only; nothing is limited by them. **Participants per
  conversation** is fixed at 2 and shown only. A value outside its bounds is refused on the page,
  and the message names the field.
- **System status**: shows whether the database, the work queue (redis) and file storage are
  reachable. Click **Check again** to refresh.
  **Needs attention** lists what the platform found wrong at its last look (it looks every
  minute): failed recordings, phone calls waiting for a person, failed exports, storage or the
  work queue not answering. When an alert address is set on the server, the same goes out
  by email.
- **Audit log**: every change, who made it and when, in words (for example **Tasks: Status
  changed**), with its key under it (**task.status_changed**: the value the **Action** box
  takes). Read only. Narrow it with **Area** (including Payments, Call lists and Audio files),
  **About** and **Action**. **Before and after** lists only what changed, one line per field:
  **Status: DRAFT → ASSIGNED**. An entry with one side only shows its fields under **Details**.

---

## 5. Project Admin: participants

**Give a participant to a moderator.** On a participant's row (the Participants page or the
project's **Participants** tab) click **Moderator** (the person icon), choose one of the project's
moderators and click **Save**. That moderator then sees the person as their own and, if you
ticked them under **Creates tasks** on the **Team** tab, makes tasks with them. **None (the
admins')** takes the person back. The row shows **Moderator:** and the name. Tasks already made
keep their moderators.

**Participants → Add participant** (opens a window; choose the project first):

- **Name or label** (required).
- **Country code** (choose from the list; India +91 is first) and **Phone number** (optional),
  on one row: type the number without the country code. India (+91): exactly 10 digits. Other
  countries: the form says how many digits it takes (for example 6 to 13 for +65 Singapore). For
  a country not in the list choose **Other (type the country code too)** and type the whole
  number starting with its country code; pasting a number that starts with + picks its country
  code. Nothing you type is cut off: a wrong length is said under the box. A number saved
  earlier (for example by **Add many**) stays as it is when you change other details.
- **Email address** (required): the consent form is sent there. It cannot be removed; someone
  added before emails were required gets one the next time they are edited.
- **Language** (required; choose from the list of 47, which has all 22 scheduled languages of
  India. When the project has languages, only those are listed).
- **Dialect**, **Internal notes** (optional).
- **Speaker details** (the ones the project needs are marked * and required for someone new;
  a task can only be made for people who have them. Which ones, and the ages, are set on the
  project's **Rules**; at the start, all of them and 20 to 60):
  - **Age** (the project's speaker ages, shown under the box) and **Gender** (**Male** or
    **Female**).
  - Where they live now: **Current state**, **Current district**, **Current PIN code**.
  - Where they were born: **Native state**, **Native district**, **Native PIN code**.
  - **Native language** (type it, for example Konkani).
  - **Education** (**Primary School**, **Secondary School**, **Higher Secondary**, **Diploma**,
    **Bachelor's Degree**, **Master's Degree**, **PhD** or **Other**) and **Medium of education**
    (**English** or **Non-English**).
  - Where the recording takes place: **Recording state**, **Recording district**, **Recording PIN
    code**.

  States are chosen from the list of Indian states and union territories. A PIN code has 6
  digits and does not start with 0. **Add participant** stays grey until every needed detail is
  filled in; a wrong age or PIN code is named under its box. A line beside the button says what
  it waits for (**Still to fill: Email address, Age, ...**) or **Correct the fields marked in
  red.**
- **Payment details**, to pay the person: **Account holder name**, **Account number** and **IFSC
  code** (all three together), and/or a **UPI ID** (like `name@okaxis`). The account number has 9
  to 18 digits; the IFSC code has 11 characters, like `SBIN0001234`. When the project's **Rules**
  say so (at the start they do), the bank details or a UPI ID is needed: the line beside the
  button says **Still to fill: Bank details or UPI ID**. They are stored encrypted and never
  written in the **Audit log**. The project's admins and the moderator who added the person see
  them in full (in **View**, under **Payment details**); another moderator with a task with them
  sees only the account's last 4 digits and the UPI ID's bank.
- **Documents** (PDF, JPEG or PNG, at most 10 MB each):
  - **Signed consent form (scan, optional)**: only in a project whose **Consent** is a signed
    paper form: one PDF with every page, or a photo of each page (choose them together; they are
    joined into one PDF). Without it, the moderator photographs the form when the session starts.
  - **Address proof (optional now, needed before delivery)**: in every project. It belongs to the
    person, so it is the same in all their projects. One PDF, or a photo of each page (for
    example a card's front and back: choose them together; they are joined into one PDF).

  A wrong type or a file over 10 MB is named under its box. The files are uploaded right after
  the person is added: the message then says, for example, **P000123 added. Signed consent form
  uploaded.** If an upload fails, the person is still added and their **Documents** window opens
  with what went wrong; upload the file again there.

Each participant gets a code such as `P000123`. The speaker details belong to the person: they are
the same in every project they are in.

Someone already in the project with the same name and email is not added again (**Already in
this project as P000123**). A family sharing one address, with different names, can be added.

To change someone's details, click **Edit** on their row. A window **Edit P000123** opens; change
the details and click **Save changes**. Someone added before speaker details existed can be saved
without them; the window says what the project still needs (**Missing: Age, Gender, ...**).
Their row shows **Details missing** until every detail the project needs is in. An age saved
before that is outside the project's speaker ages is kept; the window says they cannot be put on
a task here.

Who sees the speaker details: Super Admins, Project Admins and the moderator of an open task with
the person, like the name. QC Executives, SQCs and Client Viewers do not.

**Add existing participant** (on a project's **Participants** page): adds someone who is already
in another of your projects, instead of creating them again. Search by code or name, then click
**Add**. They keep their code, details and consent history. Only people who speak one of the
project's languages, and whose age is within its speaker ages, are listed. To add many at once,
tick the boxes (or **Select all shown**) and click **Add (N)** on the section's title bar (N is how
many are ticked); how many people are on offer shows beside the search box.

**Native district**: the district the participant was born in (it was called **District**
before). The dashboard can be filtered by it.

**Export Excel** / **Export CSV** (project admins, after choosing the project) save the project's
participants with their details: code, name, language, dialect, age, gender, where they live,
were born and record, native language, education, moderator, when they were added and approved,
consent, address proof, tasks, conversations recorded and minutes. Phone numbers, emails and bank
details are never in this file.

**Add many**: paste or choose a file whose first line is

```
name,phone,email,language,dialect,district,age,gender,current_state,current_district,current_pincode,native_state,native_pincode,native_language,education,education_medium,recording_state,recording_district,recording_pincode,account_holder,account_number,ifsc,upi_id
```

`district` is the native district. The last four columns are the payment details; where the
project needs them, a row without the bank details or a UPI ID fails. Every row needs an email. The speaker details may be left out
or empty, but such a row says **speaker details missing**: add them with **Edit** before making a
task with that person. Write `gender` as `male` or `female`; `education` as `primary`,
`secondary`, `higher_secondary`, `diploma`, `bachelors`, `masters`, `phd` or `other`;
`education_medium` as `english` or `non_english`; states in full (for example `Goa`); PIN codes
as 6 digits. A wrong value, or an age outside the project's speaker ages, fails its row with the
same words as the form. **Check rows** also finds what **Add participant** would refuse: a phone
number someone already has, someone already in the project, and a person repeated in the file.
Click **Check rows**, then **Add N participants** (**Add 1 participant** for one). Up to 500
rows.

### Consent

1. You do not send the consent form. When you add a participant to a project (one, many from a
   file, an existing one, or **Add to that project**), the platform emails them the project's
   consent form: **"Consent form for <project name>"** with a private link. The message after
   adding says so: **Consent form emailed.**
2. If the project has no consent form text yet, nothing is sent. The message says **Write the
   project's consent form, then send it.** Write it on the project page, then click **Email
   consent form again** for each person.
3. The participant opens the link, reads the form, ticks **I have read and understood this form**
   and clicks **I agree** or **I do not agree**. **I agree** counts at once: nobody approves it.
   It is final: there is no way to withdraw it. Someone who clicked **I do not agree** can still
   agree later.
4. The **Consent form** column shows **No answer yet**, **Agreed** or **Did not agree**.
5. Email lost? Click **Email consent form again** on the participant's row. It is only there
   until they agree. For many at once: tick them, then click **Email consent form again** in the
   bar that appears; people who already agreed are skipped and named.
6. **Consent history** shows earlier answers, in a window. An answer shows where its link was
   emailed, masked (ka•••@example.org).
7. You can make a task only with people who have agreed (see section 6).

### Signed consent forms (projects whose Consent is a signed paper form)

1. Nothing is emailed. The message after adding someone says **This project takes a signed
   consent form uploaded by staff: no consent form is emailed. Upload it with Documents.**, unless
   you uploaded the form with **Add participant**.
2. The form on file is their consent: the **Consent form** column shows **Form uploaded**.
   Someone who already agreed online (for example before the project was switched) still counts.
3. Without either, the row shows **Consent form missing**. You can still make a task with them:
   the moderator photographs the form, and the address proof, when the session starts (section
   7, step 3). Calling and recording wait for both.
4. **Email consent form again** is not offered in these projects.
5. A project admin uploads or replaces a signed consent form at any time, except while a task
   with the person is being checked by QC: the form stays as QC sees it until QC decides. The
   Documents window then has no upload button and says which task is with QC, for example
   **T000045 is with QC: you can replace this form once QC decides, or when QC sends it back as
   Consent form to fix.** A moderator sees only their own tasks' numbers: another moderator's
   task shows as **Another task with this person is with QC**. A moderator uploads it on their
   task before the recording goes to QC, or when QC sends the task back for its consent form.
   Once QC has passed a task with the person, only a project admin replaces it.
6. A form of several pages (the project's **Pages in the signed consent form**, Rules → Consent)
   is saved as one PDF: one PDF with every page, or a photo of each page, which the page joins
   into one PDF. A single photo of a two-page form is refused: **The signed consent form has 2
   pages. Photograph each page, or upload one PDF with every page.**

### Documents

Every row has **Documents** (the page icon). The window shows one table (**Document**, **File**,
**Uploaded**, and the actions as icons):

- **Signed consent form** (this project's) and **Address proof**, each with **Uploaded**, or
  **Consent form missing** / **Address proof missing**; the file name, when and by whom it was
  uploaded, and its size.
- The eye icon (**View**) opens the file in a new browser tab. The link works for a few minutes
  only; click it again later.
- The upload icon: **Upload signed consent form** / **Replace signed consent form** and **Upload
  address proof** / **Replace address proof** (the words show when you point at it). A new file
  takes the place of the current one; the old one is kept. You may choose several photos at once
  (for example each page of the consent form, or the front and back of an address proof): they
  are joined into one PDF, a page each, in the order chosen. For a consent form of 2 pages,
  choose 2 photos, or one PDF. For an address proof of 2 pages with page 2 optional (the
  project's **Rules**), choose 1 or 2 photos, or one PDF.
- **Earlier versions**: a second table of the files that were replaced, with who uploaded and
  who replaced them, and when; each has the eye icon.

The rows also show **Consent form missing** (Upload projects) and **Address proof missing**, so
you can see at a glance who still needs one. The participant's **View** window has the same
**Documents** block. Every upload, replacement and **View** is saved in the audit log.

Removing a participant deletes their address proofs. Their signed consent forms are kept, as the
record of their consent for what was recorded.

### Everything about one participant

Click **View** on a participant's row. One window shows all the platform holds about them in the
project, as small tables in two columns (one column on a phone): **Profile** on the left; **Work
in this project**, **Personal link**, **Consent form** and **Documents** on the right; the
**Sessions** table under both. Admins open the same window from a task page (**Speaker details**
→ **View** in the **Participants** table). The task's moderator does too while the task is open,
for both people on it, also people an admin added; they see only their own sessions and calls
with the person, never another moderator's, and no **Documents** block (the task page has the
consent form and address proof). Once the task is closed it names the people by code only.

- **Profile**: code, name, phone, email, language, the speaker details (**Speaker details**
  says **Complete** or what is missing; **Age**, **Gender**, **Lives in**, **Native place**,
  **Native language**, **Education**, **Recorded in**), notes, who added them and when, when they
  were last changed, and the projects they are in. **Details missing** at the top means a task
  cannot be made with them yet.
- **Work in this project**: sessions, recorded and approved conversations and minutes, payable
  minutes, phone calls made to them, calls with a recording, and the last call. **Phone calls to
  them** counts the calls that rang the person: as A every call, as B the calls in which the
  moderator rang them in.
- **Personal link**: whether it works, who made it and when, until when it works, when it was
  last opened, and whether it was emailed or passed on by staff.
- **Consent form**: the answer, when, the form version and earlier answers; click **Form text
  they answered** to read the text. **Download consent form** saves it.
- **Sessions**: every task they were part of, with their role (A or B), the other participant,
  the moderator, the status, the recording length, and the number of phone calls. Click the task
  code to open the task.

Nobody on the staff sees a participant's personal link: it is only in the email the participant
gets, so only they can answer the consent form. If the email is lost, use **Email consent form
again**; it sends a new link (the old one stops working), at most once every 10 minutes for the
same person.

### Other actions on ticked rows

- **Also add them to another project**: choose the other project and click **Add to that project**. They stay in this project too, with the same code and consent history. Each one is emailed the other project's consent form; the list under the buttons says what happened to each.
- **Remove**: deletes the person's name, phone, email, notes and speaker details everywhere.
  Not possible while they are on an open task. It names how many (for example **Remove 2
  participants?**).

Ticks belong to the list on screen: another search, page or project clears them, so **Remove**
and the other actions reach only people you can see. A search that finds no one says **No
participants match**. On a project's **Participants** page, a participant without a phone shows
a dash.

---

## 6. Project Admin: tasks

**Tasks → New task**: choose **Project (active projects)**. The task takes the project's
**Recording type**, shown under it ("Face-to-face (the project's type)"); only a project made
before one type per project that still allows both asks you to choose it. Then choose
**Participant A** and **Participant B** (two different people), **Priority**, **Moderator** (choose
now and the task starts as **Assigned**, or **Assign later**) and **Due date**, then **Create task**. Each task gets a code such as `T000045`.

Each participant list shows the first 25 people by code. **Find participant (code or name)**
finds anyone else; people you have already chosen stay chosen while you search. A line under the
box says, for example, **Showing 25 of 150: type a code or name to find others.** In a phone-call
project, people without a phone number are greyed out (**no phone number**).

Only people who agreed to the project's consent form can be chosen. When someone is left out,
the page says **Only people who agreed to the consent form can be chosen.** If the project has
fewer than two participants, the page says so and links to **Add participants to the project**;
add them first.

The project's rules (its **Rules**, section 4) also apply. Someone who cannot be chosen is
greyed out in the list, with the reason after their name:

- **details missing**: they lack a speaker detail this project needs. Add it with **Edit** on the
  Participants page.
- **outside the ages 20 to 60**: their age is outside the project's speaker ages.
- **3 conversations already**: they reached **Conversations per speaker (at most)**. Cancelled and
  rejected tasks do not count.
- **30:00 spoken already**: they have the project's **Speaking time per speaker** (each
  conversation counts half its recording's length for each speaker). Cancelled and rejected tasks
  do not count.
- **already paired with the chosen A** (in the **Participant B** list): these two already share a
  task and the project has **Each pair of speakers only once**. Choosing another A clears a B who
  cannot be paired with them.
- **waiting for an admin's approval**: a moderator added them in a project where an admin
  approves such people. An admin clicks **Approve** on their row on the Participants page.

**Speaker 1 has the lower speaker ID** (where the project's **Rules** ask it, as they do at the
start): **Participant A** is Speaker 1 and must have the lower speaker ID. If you choose them the
other way round, a yellow box says, for example, **Speaker 1 must have the lower speaker ID.
Participant A has speaker ID 105 and participant B has 102: swap them, so that 102 is Speaker 1
and 105 is Speaker 2.**, and **Create task** stays grey. Click **Swap A and B**, then **Create
task**.

The server checks the same rules when you click **Create task** and says why if it refuses.

**Add many tasks** (on the same page, after choosing the project): paste or choose a CSV file, one
task per line. The first line must be exactly:

```
participant_a,participant_b,mode,priority,due_date,moderator
```

Write participants by their code (`P000001`); both must have agreed to the consent form, or
the row says who has not. The pairing rules apply to each row too, counting the rows above it: a
row says when someone lacks speaker details, is outside the speaker ages, has reached the most conversations, or is
already paired with the other person (in the project or higher up in the file). Where the project
asks **Speaker 1 has the lower speaker ID**, write the lower ID under `participant_a`: a line the
other way round is refused with **Speaker 1 must have the lower speaker ID. Swap them: ...**. `mode` is `face_to_face` or `telephony` (a phone
call); empty means the project's type (face-to-face in a project made before one type per project
that allows both), and the other type is refused on its row ("This project records phone calls
only"), `priority` is `low`, `normal`, `high` or `urgent` (empty means
normal), `due_date` is `YYYY-MM-DD`, and `moderator` is the moderator's email (the task is then assigned at once; empty
leaves it in Draft). **Download sample CSV** gives a file with the right first line and two example
rows to fill in. The button reads **Add tasks** until the rows are checked, then **Add 1 task** or
**Add N tasks**. Up to 500 rows.

**The Tasks list.** People who assign tasks see two more columns: **Participants** ("P000196 ·
P000197") and **Moderator** (the name, or **Not assigned**). A moderator's own list is
unchanged. The **Project** filter and column show each project's code with its name
("PRJ0012 · Test4"). On the **Tasks** tab of a project that records one type there is no **Recording
type** filter; the column shows only for an older task of the other type.

**Export Excel** / **Export CSV** (people who assign tasks, on the **Tasks** page and a project's
**Tasks** tab) save the list as a file: every task the filters show, all pages, with all its
details: project, task code, status, recording type, priority, due date, both participant codes
and languages, moderator, QC executive, recordings and minutes, the automatic check, the QC
decision, approval time, phone calls, the reason of a hold or cancel, who created it and when its
status last changed. Choose the filters first (for example **Status** Approved) to export only
those. No names or phone numbers of participants are in the file.

The task page is laid out so the status, both people and your next step show without
scrolling. Under the title, a small row of steps shows where the task is (Draft, Assigned, In
progress, Recorded, Audio QC, SQC check, Approved). On the left is your work: the box with
your next step and its button (or, when there is nothing for you to do, one line saying who acts
next, for example "Waiting for QC: Ravi checks the recording."), then the task's records (Audio
quality, Device details, Recordings, Phone calls). On the right, staying in view as you scroll:

- **Summary**: the **Project** first (its code opens the project), then status, recording type,
  priority, moderator, QC Executive and dates.
- **Participants**: one table with a column for **Participant A** and one for **Participant B**
  and a row each for **Code**, **Name**, **Consent**, **Consent form** (Upload projects: the file
  opens when you click its name; the upload icon uploads or replaces it), **Device details**
  (**Filled** or **Missing**) and, for admins, **Speaker details** → **View** (everything about
  the person, in a window).
- **History**: the comment box first (**Add comment**), then the newest three entries; **Show
  all** lists the rest.

When QC sends a task back for a consent form, the **Participants** table shows **New form** in
the **Consent** row (point at it to read **New form needed**) and a red mark on that file until a
new form is uploaded. An upload from a participant's details window updates the task at once
(**Documents of P000150 updated.**). The progress line of a rejected or cancelled task stops at
the step where the task ended. A cancelled task keeps its
recordings, audio check and device details visible, read only, if it had any.

On a phone everything is in one column, your work first.

- **Assign moderator**: on a task with nobody assigned, choose the Moderator and click
  **Assign**. The task becomes **Assigned**. This is refused while one of the two has not agreed
  to the consent form. To change the moderator later, open **Reassign moderator** under the
  **Summary** and give a reason. This works until the recording is sent to QC: a task that is
  **Recorded** can go to another moderator, who listens and sends it on.
- **Take back from moderator** (under the **Summary**, on a task that is Assigned or In
  progress): give a reason and click **Take task back**. The moderator loses the task at once
  and it is unassigned (Draft) again, ready to be given to someone else; the reason is in the
  task's History. It is refused while a recording or a call of the task is under way. The
  platform does the same by itself when the project's **Take a task back after (hours)** has
  passed; History then says "Taken back automatically".
- **Buttons at the top of the task page**: **Put on hold** and **Cancel task** each open a window
  with a **Reason** and a **Comment** (**Go back** closes it without a change). A task on hold
  shows **Resume task**, which puts it back where it was. A Draft put on hold and then given a
  moderator resumes as **Assigned**. If a task is put on hold while its recording is being saved
  (face to face or a phone call), the recording is kept and **Resume task** takes the task to
  **Recorded**, so nothing is recorded again.
- **Delete task** (also at the top): for a task made by mistake. Type the reason. It appears only
  while the task can still be deleted: a task with no recording, phone call, consent noted on it
  or audio check; otherwise cancel it instead.
- **QC is assigned by itself**: when the recording reaches Audio QC, the platform gives it to the
  project's active QC Executive with the fewest tasks waiting (in turn when equal), never the
  moderator or whoever recorded. If the project has no QC Executive free, nobody is set.
- **Audio quality → Assign QC**: to choose or change the QC Executive by hand. The person who
  recorded cannot check their own recording.
- **History**: everything that happened (the newest first); add a comment with **Add comment**.

### Downloads

On an approved task, in **Recordings**, click the download icon in the recording's row (**Download with consent form**). You get three files:

1. The audio file (16 kHz WAV, ready for delivery).
2. The consent record (`consent_<task>_<recording>.html`): both participants' consent for this
   session and their own form answers, plus the audio file's checksum.
3. The details file (`metadata_<task>_<recording>.json`): the project, session, participants,
   device, every file with its measurements, the automatic check and the QC decision.

Downloads are available to the Super Admin and Project Admin.

**Download task files** (top of **Recordings**, on an approved task): one ZIP with the task's
audio, consent record and details file, in the same folders and with the same tables as the
project's **Export**. Only for approved tasks.

**Recorded again.** When the moderator listened and clicked **Record again** (or **Call again**),
the older recording stays in the list, greyed, with the tag **Rejected by moderator – recorded
again**. Only the newest recording is checked by QC, exported and counted in minutes and
payments. QC Executives see only the newest one.

---

## 7. Moderator: recording

**Your own participants and tasks.** Your own people are those you added and those an admin gave
you. You add people only in projects whose admins allowed you (the project's **Team** tab,
**Adds participants**); elsewhere the page says **An admin of this project has not allowed you to
add participants** and has no **Add participant**. You make tasks only where they ticked you
under **Creates tasks**; elsewhere **New task** says **An admin of this project has not allowed
you to create tasks**. Open
**Participants**, choose the project and click **Add participant**: the same form as the
admins', without documents. The people you add are yours:
only you and the project's admins see them, and other moderators never do. Click **View** to see
everything about one of them. Then **Tasks** → **New task**: choose the project and two of your
own people (only they are listed); there is no moderator to choose, as the task is yours and
assigned to you as soon as it is made. People an admin added are listed for you only once an
admin gives them to you; otherwise the admins put them on tasks.

Where the project's admins approve the people a moderator adds, the message after **Add
participant** ends with **An admin approves them before a task.** and their row shows **Waiting
for approval** until then; on **New task** they are greyed out (**waiting for an admin's
approval**).

![Your tasks: each task's code, project, recording type, status and priority.](../frontend/public/guide/moderator-tasks.png)

1. Open **Tasks** and click your task.
2. Click **Start session** (the highlighted box near the top).
3. Consent is taken automatically from each participant's own consent form: you do not tick it.
   A task is only made for two people who agreed, so you normally see **Agreed** for both. On an
   older task where someone has not agreed, a **Waiting for consent** card lists them; people who
   manage participants can click **Email consent form again** there. A moderator asks their
   admin. **Open the recorder stays grey until both participants have agreed.**

   In a project whose **Consent** is a **signed paper form**, the session starts with photos: the
   **Photos before recording** card has a row for each person's **Signed consent form** and
   **Address proof**, each **Saved** or **Photo needed**. Click the camera button (for example
   **Photograph signed consent form of P000123**), allow the camera, hold the whole page flat
   and in the light, click **Take photo**, then **Use photo** (or **Take again**). The photo goes
   straight to the server: nothing is saved on your phone or computer. A consent form of several
   pages is taken page by page: the window shows **Page 1 of 2**; click **Take photo**, then
   **Use photo, next page**, turn the page, **Take photo** again, then **Use photo**. Both pages
   go to the server as one PDF. The address proof is taken the same way, **Page 1 of 2** then
   **Page 2 of 2 (optional)**: photograph the back too, or click **Skip page 2 and send** when
   there is no back (the project's **Rules** say how many pages are needed). **Open the
   recorder** (and **Start call**) stays grey until all four are saved. A form or address proof already on file
   shows **Saved**. The **Consent form** row of the **Participants** table (right of the page)
   has both forms: click a file's name to open it; its camera icon takes a new photo of a form.
   You cannot see their address proof once it is saved, or replace it: ask a project admin.

   ![The Photos before recording card: each person's signed consent form and address proof, Saved or Photo needed.](../frontend/public/guide/moderator-photos.png)

   ![The camera window on page 1 of 2 of a consent form, after Take photo.](../frontend/public/guide/moderator-camera.png)

4. Click **Open the recorder** (in the same highlighted box). The recorder shows the steps
   **Microphone**, **Sound check**, **Record**, **Save**, **Done**; **Back to the task** is above
   them. It records at 16000 Hz (the project's rate).
5. Click **Allow microphone** and allow it in the browser. Choose the **Microphone** if you have
   more than one, and watch the **Input level**.
6. Optional: **Test (5 s, then play back)** to hear yourself.
7. Read the **Reminders** note near the top to the speakers: each starts with only their speaker
   ID, digit by digit in English, and no name (the note shows each one's words, for example
   speaker ID 012: "zero one two"), what to talk about and avoid, and the
   tips (for example: place the recording device between the two speakers, no more than 2.5 feet
   from each mouth, and do not move it). The project sets these under its **Rules**.
8. Click **Start recording**. Talk. Keep this page open and the screen on until you click **Stop
   and save**: on a phone or tablet, if the screen locks, another app is opened or a call comes
   in, the browser stops the microphone. The recorder keeps the screen on while it is open. The
   clock shows the sound saved so far, and the audio uploads in small parts while you record.
9. Click **Stop and save**. Wait for **Recording saved**.
10. On the same screen, fill the **Device details** table: a row for each detail, a column for
    **Participant A** and one for **Participant B**. Type **Device make** and **Device model**
    (for example Samsung, Galaxy A14) and click **Yes** or **No** for **Bluetooth earphones
    used**, **Wired earphones used** and **Loudspeaker on** (only what the project asks). Face to
    face, one device records both people, so fill in **Participant A**'s column only:
    **Participant B**'s column shows the same details and cannot be typed in. (A phone call is
    different: each person has their own phone and their own column; see section 7a.) If a
    person was recorded before in this project, the **Same as last time** row at the top has a
    button with their last task's code (for example **T000012**) in their column: it fills their
    last answers in; check them, then click **Save device details**.
    Every detail has a red star after its name: all of them are required for both people before
    **Send to QC**.
    The **Still to fill** row says how many details each person still needs (point at it to see
    which). After **Save device details**, if something is still empty, the message says what
    (for example "Still to fill before Send to QC: Participant B (Device model)") and the empty
    boxes are outlined in red.
11. Click **Listen**. If it is good, click **Send to QC**; if not, click **Record again** and
    record it once more. (The same buttons, and the **Device details** card, are also on the task
    page.) **Send to QC** stays grey ("Fill in the device details of P000123 first") until both
    people's details are saved. After **Send to QC** the task page says **Sent to QC. A QC
    Executive checks it next.**

If the recording has more silence than the project allows, the recorder says so at once under the
result (for example "92.2% of this recording is silence; this project allows at most 25%.").

**No clipping.** If the sound reaches the top of the microphone's range (too loud) during the test
or the recording, the recorder says **Too loud: the sound is clipping** at once: move the
microphone further away or ask the speakers to talk more softly, then test or record again. A
saved recording that is clipped says so under the result, and **Send to QC** stays grey ("This
recording is too loud in places (clipped), so it cannot go to QC. Record it again."): click
**Record again**. The same holds for a phone call: call again. The **Camera and mic** page also
says when the microphone was too loud.
Listen, and record again while both speakers are still there if it is not good. If a recording
could not be prepared (**Processing failed**), **Record again** starts a new one; the uploaded
audio is kept for your admin.

The platform checks the sound within about a minute of saving; **Send to QC** works once that
check is done. Once the task is with QC the device details are read only (QC and admins see them,
with who filled them in and when).

**Consent form to fix.** In a project whose **Consent** is **Upload**, QC may find the recording
fine but a signed consent form not (for example not signed, or someone else's form). The task
then shows **Consent form to fix**, and its page has a **Consent form to fix** card: whose form,
**What QC found** (QC's words, who and when) and **New form needed** beside each person.

1. Get a new signed form from the person and scan it.
2. Click **Upload a new consent form of P000123** in the card and choose the scan. The person now
   shows **New form uploaded**.
3. Click **Send back to QC**. It stays grey (**Upload the new form first.**) until every form QC
   asked for is replaced. The task goes back to **Audio QC** with the same recording and the same
   QC Executive; nothing is recorded again. The page says **Sent back to QC with the same
   recording.**

A project admin can do the same, or **Cancel task** if no form can be had.

If the project's **Consent** was changed to **Online** while a task waited here (possible only
before the way was fixed at creation), a signed form no
longer counts: the card says so, each person shows **Not agreed yet** (then **Agreed
online**), and the task can go back to QC once the person has agreed on their personal page
(**They agree on their personal page first.**). QC can pass it only when both people have
agreed.

If the internet drops, recording carries on and the saved parts are sent when it comes back. If
the microphone stops or is unplugged during a recording, the browser stops it (the screen locked,
another app was opened or a call came in), or saving fails, the recorder stops at once, says **The
recording stopped** and why, and how much audio reached the server, and offers **Keep the saved m:ss** or
**Discard it**. If the tab closes by mistake, open the recorder again: it says **An earlier
recording did not finish** and offers the same buttons (**Discard it** asks you to confirm; the
saved audio is then deleted). **Keep** prepares the saved audio like any recording: **Recording
saved**, **Listen**, **Send to QC** and **Record again** follow on the same screen. If the task
was given to you while another moderator's recording was still open, you can keep or discard it
the same way. A recording can be up to 4 hours long.

---

## 7a. Moderator: phone calls

You start, follow and end every call on the task page in this portal. Your phone seat is set by
the Super Admin (section 4); if calls do not start, ask them.

**Your phone line.** When you sign in, the portal connects your phone seat to the phone system
and makes it ready for calls by itself. You do not click anything and you do not need the Chirp
app. The top of every page shows:

- **Phone line: Ready**: you can start a call.
- **Phone line: Connecting…**: wait a few seconds.
- **Phone line: On a call**: a call is open. When you close or cancel it, the line is ready again
  for the next call. If the call is ended somewhere else (for example cancelled on the **Phone
  calls** page), the line notices within 15 seconds and is ready again.
- **Phone line not connected:** and the reason: click **Try again**. If it fails again, ask your
  admin to check your seat number and password.

The line goes offline when you sign out, when you are signed out after 3 hours without use,
and when you close the tab. Opening the portal again connects it again. No seat password saved
yet? The call card says **Ask your admin to save your phone seat password.**

1. Open **Tasks** and click your **Phone call** task.
2. Click **Start session**. The card says **Ready to call**. **Start call** stays grey until
   both participants have agreed on their consent form (in a signed-paper-form project: until the
   photos of both forms and address proofs are saved, section 7, step 3) and the top of
   the page says **Phone line: Ready**. The card's **Reminders** note (also shown during the
   call) has what to tell the speakers: each starts with only their speaker ID, digit by digit
   in English, and no name (for example "zero one two"), what to talk about and avoid, and the
   phone tips (handset near the mouth,
   loudspeaker off, no ringtones or notifications).
3. Click **Start call**. The phone system rings participant A. The card shows **On the call**,
   with one button at a time; if the call could not be placed, the card says why.
4. When A answers, click **A answered – call B**: the phone system rings B into the same call. If
   B does not answer, click **Ring B again** (3 times at most in one call).

   ![On the call: A has answered and B is ringing. The Reminders note is under the buttons.](../frontend/public/guide/moderator-call.png)

5. When B answers, click **B answered – start recording**. The recording starts now.
6. Stay on the call, **muted**, and listen. If the line is poor (noise, echo, breaking up), tell
   them, then click **Cancel this call** and choose the **Reason** **Poor line quality**.
7. When they have finished, click **Stop and close call**. The whole call is recorded by the
   phone system; only the part between "B answered" and "Stop" is delivered, checked and counted.
8. The card shows **Fetching the recording**. The platform fetches the call's recording from the
    phone system, usually within a few minutes. The page updates on its own. You can still cancel
    the call while it is being fetched.
9. When it arrives, the task moves to **Recorded**. Fill the **Device details** card under the
    call card for both speakers (each their own phone: make, model, earphones, loudspeaker; see
    section 7, step 10) and click **Save device details**. Click **Listen**; if it is good, **Send to QC**
    (grey until the device details are saved); if not, **Call again**.

If the call did not work (no answer, wrong number, dropped), click **Cancel this call** and choose
the **Reason**. You can then start a new call. A task can be called at most 6 times in an hour.

**Needs a person to pick the recording.** If several calls in the phone system fit the time, or
none shows participant A's number, the card lists them with their start time, length and the last
two digits of each number. Click **This is the call** on the right one. If none was found, or the
phone system could not be searched (the card says why), click **Look for the recording again**
later, or cancel the call. A project admin can do the same, and cancel a call, from the task's
**Phone calls** history.

**Phone calls page.** The menu has **Phone calls** (Super Admin, Project Admin, Moderator). A
moderator's page is **My phone calls**: the list of their own calls, newest first, each with a
link to its task. Admins choose a **Project** and a **Period** (7, 30 or 90 days). Their page has
two tabs, **Figures** and **All calls**. Long tables show 10 rows; click **Show all** for the
rest. The **Figures** tab is plain tables under their headings, with one chart:

- One line of eight figures: calls; recorded (and the share of calls); failed or cancelled;
  **needs a person** (also calls left open); average call; recorded audio and how long recordings
  take to arrive; **Today** against the project's daily phone call target; phone tasks **not
  called yet**.
- **Calls per day** (recorded, still open, failed or cancelled), with a table view, beside **From
  call to approval**: a table of calls started, accepted by TxContact, closed by the moderator,
  recording stored, tasks sent to QC and tasks approved, each with its share of the calls started.
- **By moderator**, beside **Phone tasks by status** (a table: each stage, its count and its
  share as a short bar).
- **Checks, decisions and reasons**: two tables with a section each for the **Automatic audio
  check** and the **QC decisions** on call recordings, **Why calls were cancelled** and
  **Problems getting the recording**, each reason with its count.
- **Calls by hour of the day**: one table, an hour per column, with a row for the calls made
  and a row for **TxContact's own count** for the account (or why it is missing).
- **By project** when you look at all your projects.

The **All calls** tab lists the calls of the period, newest first, each with a link to its task;
**Show** filters it (for example **Needs a person**). **Download calls (CSV)** saves the period's
calls as a spreadsheet, times in India time (IST). A period with more than 20,000 calls is
refused: choose a project or a shorter period.

Moderators have no figures, charts or CSV: only the list of their own calls. No page shows a
full phone number: the last two digits only.

**Phone calls history.** Every task shows each call with every step, in plain words: when it was
started, when A and B were rung, each checklist tick, when it was closed, which recording was found
or chosen and when it was stored. The phone system's own answers are in a closed **Technical log**,
for the Super Admin only. The recording's details file (in **Download with consent form** and
in the project's metadata export) carries the same history in its **call** section.

---

## 8. QC Executive: checking a recording

![A recording waiting for QC: the Audio quality card, then the QC checklist with Pass, Send back for consent and Reject.](../frontend/public/guide/qc-checklist.png)

1. Open **Tasks** (set **Status: Audio QC** to see only waiting work), or your **Dashboard**.
2. Open the task. The **Audio quality** card shows the automatic check: overall **Passed**,
   **Listen and decide** or **Failed**. Only the checks that need attention are listed; **Show
   all checks (n)** shows every check (format, length, silence, clipping, loudness, duplicates and
   more). **Long pauses** says how many silences inside the conversation are longer than the
   project's limit and the longest ("3 over 3 s, longest 7.2 s"), with the effective speech
   under it; it asks for a listen only where the project's rules say so. The **Recordings** card
   shows the same under each recording's length: "Effective speech 6 min 12 s · 3 pauses over
   3 s".
3. Click **Listen** to hear the recording. The **Device details** card shows what the moderator
   filled for each speaker (device, earphones, loudspeaker), read only. Where the project's
   **Rules** ask **QC takes at least the recording's length** (ticked at the start), the time
   starts when you first open the task: you can decide only after the recording's length has
   passed (step 6).
4. Under **QC checklist**, click **Yes** or **No** for every question. **The conversation** is a
   table with one row per question. **Each speaker** is a table with one row per question and a
   column for **Participant A** and one for **Participant B** (code and name), so each question
   is answered twice on the same line. You can also use the keyboard: Tab to a question, Space
   to choose, the arrow keys to switch between Yes and No. An answer that fails the recording
   turns red with a cross. The line above the tables counts what is done, for example
   **Answered 31 / 43 · 2 failing**, with a bar. Questions marked **(optional)** may be left. Your
   answers are saved as you tick (**Answers saved.**), so a reload keeps them; they go with your
   decision.
5. **Consent**:
   - In a project whose **Consent** is **Upload**, **Signed consent forms** is one more row with
     a column per person: click **View** to open each form, check it is signed, by the right
     person, for this project, and click **Yes** or **No** (**Consent form of P000123 checked**).
   - In an **Online** project the table shows each person's online answer and its date. The
     platform recorded it: there is nothing to check.
6. **Your decision** stays at the bottom of the screen while you work down the questions. Its
   line says what your answers allow, and why **Pass** is grey when it is (for example **3
   questions and 2 consent forms still to answer.**). Until the recording's length has passed
   since you first opened the task, a second line counts down, for example **QC takes at least as
   long as the recording (10.2 min): you can decide in 7:07.**, and all three buttons are grey.
   Opening the task again does not restart the time. A task sent back for its consent form comes
   back with the same recording and no new wait; a new recording, or a task given to you from
   another QC Executive, starts the time again for you. Click:
   - **Pass** → the task becomes **Approved**, or **SQC check** when it is picked at random
     for the SQC (the project's share). The card says so, for example **Pass approves the task,
     or sends it to the SQC check (10% of passes, picked at random).** Pass works only when
     every required question is answered, no answer fails and (Upload projects) both consent
     forms are **Yes**. Both people must also have consent as it counts now: after a project
     was switched to **Online**, a signed form no longer counts and Pass waits until they agree.
   - **Reject** → **Rejected** (final). Possible at any time once the countdown has ended; your
     answers so far are kept.
   - **Send back for consent** (Upload projects) → **Consent form to fix**: the recording is
     fine but a form is not. It works when every required question is answered, none fails and
     at least one consent form is **No**. It asks **What is wrong with the form**; the moderator
     reads it, uploads a new form and sends the same recording back to you. The task then waits
     in **Audio QC** again with your earlier answers filled in: check the new form and decide.

   Reject asks for a **Reason** (a **Comment** is needed when the reason is "Other"). Passing a
   recording the automatic check failed asks **Why does it pass?**.

Everyone who sees the task (the SQC at **SQC check** too) finds the newest decision's
answers under **QC checklist**: what was decided, by whom and when; **Show every answer** shows
the same tables, each answer with a tick (it lets the recording pass) or a red cross and
**Fails**; an observation shows the word only.

**Check the stored file again** repeats the automatic check on the stored file.

In a project whose **Consent** is **Upload**, the **Consent form** row of the **Participants**
table on the task also opens both participants' signed forms (click the file's name). You cannot
upload or replace them.

You see only the newest recording of a task. Older ones the moderator replaced with **Record
again** are not shown to you.

The automatic check never approves or rejects anything by itself; a person always decides.

### SQC: the SQC check

After QC passes a recording, the project's share of them (picked at random) waits for an SQC:
status **SQC check**. An SQC sees these tasks in **Tasks** (set **Status: SQC check**), and the
tasks they decided before. Open one: the **SQC check** card says **QC passed this recording and
it was picked at random for the SQC check. Listen, then approve or reject it.** Click **Listen**,
then **Approve**, or **Reject** (it asks for a **Reason** and a **Comment**). After **Approve** the
task is **Approved** and ready to download; **Reject** makes it **Rejected** (final), as at QC.
The QC Executive who passed the recording, and anyone who recorded it, cannot also check it.

![The SQC check card: Listen, then Approve or Reject.](../frontend/public/guide/sqc-check.png)

The SQC role is given on **Users** (code `SQC`), and the person is added to the project's
**Team**. Admins are not SQC people: a Super Admin or Project Admin does not approve at this step.

**Many at once** (Tasks list): tick the tasks (or the box at the top of the list for the whole
page). A bar appears with:

- **Approve selected (N)**: approves the ticked tasks that are waiting for the SQC check; the
  others are skipped and named.
- **Clear selection**: removes the ticks.

### Export a project

Open the project and click **Export** in its menu (Super Admin and Project Admin).

**Recordings** are exported as one ZIP, prepared in the background. Under **Recordings** the page
says which layout the ZIP takes: **the speaker-pair delivery format** (every project starts with
it) or **the platform's own layout**, with an example audio file name and a link to change it under
**Rules** (section **Export format**).

1. Choose **What to export**: **Audio + metadata**, **Audio only** or **Metadata only**.
2. Choose **Which recordings**: **Approved tasks only** (the delivery) or **Every finished
   recording**. You can narrow it by **Recording type** (only in a project that still allows both
   types), **Language**, and the days it was recorded (**Recorded from**, **Recorded to**; days in
   India time).
3. Choose **Tables as** **CSV** or **TSV**.
4. Optional: **Also include the original recordings** (as recorded, before any processing; much
   larger). Super Admin only: **Also include names, phone numbers and email addresses**. Without
   it, participants appear by code only.
5. The page counts the recordings that fit a moment after you stop changing the choice
   (**Counting the recordings**) and shows how much audio; a project of one recording type shows
   them without a split by type. In the speaker-pair format it also says how many values and
   files are not on file ("3 items missing", or "Nothing missing"). Click **Prepare export**. A
   missing piece never stops the export; the list is in `MISSING.csv`. An export of more than
   300 GB of audio is refused: narrow it by language or days.
6. The export appears under **Prepared exports**: **Waiting**, **Being prepared**, then **Ready**.
   The page checks by itself; you can leave it and come back.
7. Click **Download**. The link works for 5 minutes; click again for a new one. A prepared
   export is kept for 24 hours, then removed. **Remove** (the bin) takes it away sooner; it is
   shown to the person who asked for that export and to the project's admins.

If an export shows **Failed**, the reason is written under its name: it names the task or speaker
whose file does not match its checksum or is missing from storage. Prepare it again; if it fails
again, tell the Super Admin. A prepared export in the speaker-pair format (marked **Speaker-pair
format**) also shows how many items it is missing, under the number of recordings.

**What is in the ZIP in the speaker-pair delivery format** (the example: speakers P000001 and
P000002 with native PIN codes 570001 and 576101, tasks T000001 by phone and T000002 face to face):

| Folder or file | What it is |
|---|---|
| `face_to_face/audio/`, `telephonic/audio/` | The 16 kHz WAV of each recording, named as the **Audio file name** says: `001_002_570001_576101_CON002.wav`. `originals/` beside it, if asked for |
| `face_to_face/metadata/`, `telephonic/metadata/` | One file per speaker of each conversation, `001_CON002_570001_METADATA.json`: speaker ID, device make and model, call type (Telephonic or Face-to-face), Bluetooth earphones, wired earphones, loudspeaker (Yes or No), then that speaker's QC answers (Yes or No) under the checklist keys, from the newest QC decision |
| `speakers/` | Once per speaker: `001_570001_METADATA.json` (age, gender, where they live, native state, district, language and PIN code, education and its medium, where they were recorded), `001_consent.pdf` (the signed consent form as uploaded; a scan uploaded as a photo stays `.jpg` or `.png`; in an Online project, or without a signed form, the speaker's online consent record, `001_consent.html`), `001_speaker_proof.pdf` (the address proof as uploaded) |
| `SPEAKER_METADATA_README.json` | What each key of the metadata files means |
| `MISSING.csv` | Everything not on file, a line each: speaker ID, participant code, conversation ID, task code, what is missing and why (for example "No address proof uploaded", "Not filled" for device details, "No QC decision with checklist answers yet") |
| `recordings.csv` or `.tsv`, `recordings.json` | One row per recording, with its conversation ID, both speaker IDs and their files |
| `participants.csv` or `.tsv` | The speakers, by code and speaker ID, with their files |
| `manifest.json`, `manifest.csv`, `SHA256SUMS`, `schema/`, `README.txt` | As below |

**Audio only** holds the audio folders and the tables; **Metadata only** has no audio. In the
JSON files a value not on file is empty (`""`), and a native PIN code not on file is `000000` in
file names; both are listed in `MISSING.csv`. The speaker-pair format's files hold no names,
phone numbers or email addresses. They do hold the speakers' age, gender and PIN codes, so only the project's
admins prepare and download an export in this format (a Client Viewer cannot).

**What is in the ZIP in the platform's own layout:**

| Folder or file | What it is |
|---|---|
| `face_to_face/`, `telephony/` | One folder per kind of recording. Inside each: `audio/` (16 kHz WAV), `originals/` (if asked for), `metadata/` (details file, JSON), `consent/` (consent record) |
| `recordings.csv` or `.tsv`, `recordings.json` | One row per recording: task, mode, language, people by code, consent, length, checks, file names and checksum |
| `participants.csv` or `.tsv` | The people in these recordings, by code |
| `manifest.json`, `manifest.csv`, `SHA256SUMS` | Every file with its size and checksum. The receiver can check the files with `sha256sum -c SHA256SUMS` |
| `schema/`, `README.txt` | The description of the JSON files, and a short explanation |

There are no transcripts in an export: this version makes none.

**Reports** are one table each, saved as **CSV** or **TSV** with the button in its row; if the
download is refused, the reason shows above the table. The **Progress report**'s times are in
India time (IST). File names carry the day in India time.

| Report | You get |
|---|---|
| **Progress report** | A row per task with status, participants, moderator, QC, recording length, checks, approval date and phone calls |
| **Participant minutes** | A row per participant with conversations, recorded minutes, approved minutes and payable minutes |

### Participant minutes (payment)

Every conversation has two participants, and its length is **split equally** between them: a
5-minute conversation gives each participant **2.5 minutes**. The recorded, approved and payable
minutes shown for a participant are all their share. Payment follows **approved** audio. A re-recorded task counts once (its newest finished recording). Project Admins see the
**Recorded**, **Approved** and **Payable** columns (each value in minutes, e.g. 2.5 min) on the
project's **Participants** page; the **Participant minutes** export gives the same numbers as a
spreadsheet.

### Payments (Super Admin and Project Admin)

Menu **Payments**. It shows what each person earned on **approved** tasks.

**Rates.** At the bottom of the page, each project has two rates in rupees per approved minute:
**Moderators** and **Participants**. Click **Change**, type the rates (for example `2.50`) and
click **Save rates**. Leave a box empty when there is no rate yet. Every change is kept in the
**Audit log**. A new rate also changes the amounts for work approved before.

**Filters.** Choose a **Project** (or **All my projects**) and the days the tasks were approved:
**Approved from** and **Approved to** (India time).

**Two tabs:**

- **Moderators**: one row per moderator and project: **Approved tasks**, **Approved minutes**
  (the full length of the tasks they recorded), **Rate** and **Amount**. **Search by name**.
- **Participants**: one row per participant and project: **Code**, **Name**, **Approved
  sessions**, **Payable minutes** (their half of each session), **Rate** and **Amount**.
  **Search by code or name**.

Only approved tasks count. A task recorded again counts once, with its newest recording.
With **All my projects** a person who worked on two projects has two rows, one per project,
because each project has its own rate. The **Total** line adds them up. A project with no rate
shows the minutes and **No rate set** instead of an amount; the Total line says how many
minutes have no rate.

A long list shows 50 rows a page (**Previous**, **Next**); the **Total** line and **Download CSV**
always cover every row. A new choice or search starts again at the first page.

**Download CSV** saves the tab as a spreadsheet with the same rows and a **Total** line. The
Participants file also has each person's **account_holder**, **account_number**, **ifsc** and
**upi_id**, to pay from (empty when not given).

Moderators, QC Executives, SQCs and Client Viewers do not see payments.

---

## 9. Client Viewer: progress

The **Dashboard** (**Collection progress**) shows recorded and approved hours, the effective
speech in them, **Completed** hours (approved, counted as each project's rules say: effective
speech or the full length; several projects add up their own), today's hours against the daily
target, and an hours-per-day chart. Choose a **Project** and a **Period** (last 7,
30 or 90 days, or **Choose dates (from – to)**). You can narrow it by **Recording
type**, **Language** (and **Dialect**, when the project has any) and **District**. Days are counted in India
Standard Time. A task recorded again counts once, with its newest recording (**Moderator output**
still shows every take). The daily target is the chosen project's own; with **All my projects**
it adds the active projects' targets only. When the busiest day has less than an hour, **Hours
per day** is marked in minutes.

### Dashboard filters (everyone)

Under the page title is a row of filters. Each one narrows every figure on the page:

| Filter | Who has it | What it does |
|---|---|---|
| **Project**, **Period** | everyone | One project or all of yours; the last 7, 30 or 90 days, or **Choose dates (from – to)** |
| **From**, **To** (with Choose dates) | everyone | Counts only recordings started on those days; the chart shows exactly those days. At most 366 days |
| **Recording type** | everyone | Face-to-face or phone call |
| **Language**, **Dialect** | everyone | Conversations in which a participant speaks it |
| **District** | everyone | Conversations with a participant whose native district it is (shown once participants have one) |
| **Task status** | staff | Tasks in that status |
| **Staff** | Super Admin, Project Admin | One person's tasks and the recordings they made |

**Clear filters** takes them all off. Without chosen days the totals at the top count
everything ever recorded; with chosen days they count those days only.

The page is plain tables under their headings. At the top, one line of key figures: recorded,
effective speech, approved and completed hours, today against the daily target, approved tasks
(and, for managers, the storage used). Then **Hours per day** (the one chart) beside **By
recording type** (one table: face-to-face, phone and the total, for recordings, recorded,
effective speech, approved, completed and the daily target). Staff also see **Tasks by status**
(a table: each stage, its statuses named under it, its count and its share as a short bar) and
**Audio QC** (one table: the QC decisions, and the automatic check of the recordings waiting).

Managers also see **Needs attention**, **Moderator output** (10 rows; **Show all** for the rest)
and **Phone calls** (placed, recorded, could not be placed, waiting for a person, still open). In **Needs attention**, a queue with work in it has its count in amber; the
**Waiting for audio QC**, **Tasks on hold** and **Consent forms to fix** (sent back by QC for a
new signed form) rows open the **Tasks** list filtered to those tasks.

---

## 10. Participant: the private page

The participant opens the link from the consent email. No login is needed. The page shows:

- **Your details**: code, name, language, dialect and the last two digits of the phone number.
  Read-only; to correct anything the participant contacts the project team.
- **Minutes**: sessions, recorded time, accepted time, and **Your share for payment** (half of
  each accepted conversation).
- **Consent form**: read it, tick **I have read and understood this form**, click **I agree** or
  **I do not agree**. After agreeing the page says **You agreed on <date>.** with no buttons: the
  answer is final, and the page shows the text and version they agreed to, even if the project's
  form changes later. After **I do not agree** they can still agree later. A form still to answer
  comes first on the page. Where the project takes signed forms and theirs is on file, the page
  says **The project team has your signed consent form (received on <date>).** and asks nothing.
- **Your sessions**: each session and its state (**Planned**, **Recorded, being checked**,
  **Accepted**, **Not used**).
- **Your camera and microphone**: whether their browser may use each, and a test of each, as on
  the staff page (section 2, **Check your camera and microphone**). Nothing is recorded or sent.

The link works for 30 days. If it stops working, the project team sends a new one.

![A participant's private page: their details, minutes, consent form and sessions.](../frontend/public/guide/participant-page.png)

---

## 11. Not available in this version

- **Phone calls are new and not yet tested on the TxContact account.** Try one test call (section
  7a) before real work. Whether a second person can be added to a call, and whether the two
  speakers are recorded apart, is for TxContact to confirm.
- **Transcription.**

---

## 12. Problems and fixes

| What you see | What to do |
|---|---|
| "Microphone permission was refused" | Click the lock icon in the address bar, allow the microphone, reload. |
| "No microphone was found" | Connect a microphone, then choose it again. |
| "This browser cannot record here" | Use the latest Chrome or Edge on a computer. |
| "This browser cannot record at 16000 Hz" | Use the latest Chrome or Edge. |
| New task: **Create task** stays grey | Choose both participants. If the lists are empty, the project needs at least two participants: use **Add participants to the project**. |
| New task: "Speaker 1 must have the lower speaker ID" | Click **Swap A and B**. Participant A (Speaker 1) must have the lower speaker ID (section 6). |
| QC: the buttons are grey and the line says "you can decide in 7:07" | Keep listening: QC takes at least as long as the recording, counted from when you first opened the task (section 8). |
| New task: a participant is not in the list | Only people who agreed to the consent form can be chosen. If their email was lost, click **Email consent form again** on the Participants page. In an Upload project, upload their signed consent form with **Documents**. |
| An upload says "Only PDF, JPEG or PNG files can be uploaded" or "larger than 10 MB" | Scan the page again as a PDF or a photo (JPEG or PNG), at a lower resolution if it is large. |
| An upload says "This file holds more than a scanned page" or "This file is damaged or incomplete" | The file has something besides the page in it (a script, another file) or was cut off. Scan the page again, or save it again as a plain PDF or photo. |
| New task: a participant is greyed out | The reason is after their name: **details missing** (add them with **Edit**), **3 conversations already**, **already paired with the chosen A**, or **waiting for an admin's approval** (an admin clicks **Approve** on their row). See section 6. |
| **This page could not be shown** | Click **Try again** (it reloads the page) or **Go to the start page**. The menu stays, so you can also choose another page. If it keeps happening, tell your administrator. |
| **Cannot reach the server** | The server is restarting or the connection dropped. You are still signed in; the page tries again by itself. |
| **You are still signed in: the server could not be reached** | Click **Sign out** again once the connection is back. |
| "The task must be in progress to record" | Moderator: open the task and click **Start session**. If the task is on hold, ask the Project Admin to click **Resume task**. |
| **Send to QC** is grey: "Fill in the device details of P000123 first" | Moderator: fill the **Device details** card for both speakers (only the boxes shown) and click **Save device details**. After **Send to QC** they cannot be changed. |
| "This link is invalid or has expired" | Click **Request a new link** on that page, or ask the admin for **Send password link**. |
| "Too many failed sign-in attempts" | Wait 15 minutes, then try again or reset the password. |
| No invitation or consent email | Check spam. Emails come from no-reply@dubdesk.live. For a consent form, click **Email consent form again**. |
| "No access" | Your role does not include that page. Ask an administrator. |
| **Phone line not connected** at the top of the page | Click **Try again**. If it fails again, ask your admin to check your phone seat number and password. |
| The site does not open on one computer only | That computer still remembers an old address. Wait a few hours or restart the router. |
