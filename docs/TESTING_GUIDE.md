# Testing guide (for the client)

How to check the platform yourself, step by step, with what you should see after each step.
Screen labels are in **bold**. For more detail on any screen, see [USER_GUIDE.md](USER_GUIDE.md).

Website: **https://dubdesk.live** (Chrome or Edge on a computer).

## Test accounts

Four test accounts and a project called **Test project** (code `TEST`, face-to-face) are ready on
the live site. All four accounts are members of Test project.

| Role | Email |
|---|---|
| Project Admin | sent to you with the password |
| Moderator | sent to you with the password |
| QC Executive | sent to you with the password |
| Client Viewer | sent to you with the password |

The sign-in addresses and passwords are sent to you separately; they are never written in this
repository. The `@dubdesk.live` addresses have no mailbox, so **Forgot your password?** does not
work for these four accounts; ask us for a new password instead.

The SQC check needs an account with the SQC role in Test project: ask us for one.

One person can test every role: sign out (top right) and sign in as the next role.

## Main test: one recording from start to finish

| # | Sign in as | Do this | You should see |
|---|---|---|---|
| 1 | Project Admin | **Projects → Test project → Overview**. Type a short text in **Consent form text**. Click **Save project**. | The text is saved. |
| 2 | Project Admin | **Participants**, choose Test project, **Add participant**. Add two people with **your own email addresses**: **Name or label**, **Email address**, **Language** (from the list) and every box marked *. | Each gets a code such as P000001, and the message says **Consent form emailed.** |
| 3 | (Participant) | Look in each inbox. Nobody clicks Send: the form is emailed when a person is added. | An email "Consent form for Test project" arrives at each address. |
| 4 | (Participant) | Open each email's link. Tick **I have read and understood this form**. Click **I agree**. | The page shows **You agreed**. |
| 5 | Project Admin | **Participants**: look at the **Consent form** column. | **Agreed** for both. It counts at once: nobody approves it. |
| 6 | Project Admin | **Tasks → New task**. Project **Test project**, **Participant A** and **Participant B**, **Moderator**: **Assign later**. Click **Create task**. | A task such as T000001 with status **Draft**. |
| 7 | Project Admin | On the task page, **Assign moderator**: choose Test Moderator. Click **Assign**. | Status **Assigned**. |
| 8 | Moderator | **Tasks** → open the task. Click **Start session**. | Status **In progress**. |
| 9 | Moderator | Look at the **Participants** table on the right of the task page. | **Agreed** for both. Consent comes from their own forms: there is nothing to tick. |
| 10 | Moderator | **Open the recorder** (same box) **→ Allow microphone** (allow in the browser) **→ Start recording**. Talk for 1 to 2 minutes. **Stop and save**. | **Recording saved**, with the files listed. |
| 11 | Moderator | On the same screen, fill the **Device details** of both people if asked and click **Save device details**. Click **Listen**, then **Send to QC**. | Status **Audio QC**. |
| 12 | Project Admin | Open the task. | The **Summary** shows Test QC Executive: QC is assigned by itself. **Audio quality → Assign QC** changes it. |
| 13 | QC Executive | **Tasks** → open the task. Read the check results. Click **Listen**. | The recording plays. |
| 14 | QC Executive | Under **QC checklist**, click **Yes** or **No** for every question. Under **Your decision**, click **Pass**. | Status **Approved**, or **SQC check** if it was picked at random for the SQC check (the share is on the project's **Rules**). |
| 15 | SQC | Only if the status is **SQC check**: open the task. In **SQC check**, click **Listen**, then **Approve**. | Status **Approved**. |
| 16 | Project Admin | **Recordings →** the download icon in the row (**Download with consent form**). | Three files download: the audio (.wav), the consent record (.html) and the details file (.json). |
| 17 | Client Viewer | Open the **Dashboard**. | **Collection progress** shows the recorded and approved time. |

## Extra checks

| # | Check | How | You should see |
|---|---|---|---|
| A | Record again | Repeat steps 6 to 10 with a new task. At step 11 click **Record again** instead of **Send to QC**, and record once more. | The older recording stays under **Recordings**, greyed, tagged **Rejected by moderator – recorded again**. QC sees only the new one. |
| B | Reject | At step 14 click **Reject** and give a **Reason**. | Status **Rejected** (final). |
| C | Consent refused | At step 4 click **I do not agree**. | The Participants list shows **Did not agree**. |
| D | Roles are limited | Sign in as Client Viewer and look at the menu. | Only **Dashboard** and **Projects**; no Tasks, Participants or Users. |
| E | Quiet recording | Record 30 seconds of silence. | The automatic check flags silence (**Listen and decide** or **Failed**). |
| F | Private link | Open a participant's consent link in a private window after they answered. | Their own page only: no other participant, no staff pages. |
| G | Many tasks at once | **Tasks → New task**, choose Test project. Under **Add many tasks**, paste the first line `participant_a,participant_b,mode,priority,due_date,moderator` and one line with your two participant codes and the test Moderator's email as moderator. **Check rows**, then **Add 1 task**. | **1 task added.** The new task is **Assigned** to Test Moderator. |

## Phone-call test (needs the TxContact logins and one agent seat)

Use two phones you own. The portal signs the Moderator's phone seat in by itself (no Chirp app):
after P1, the top of the Moderator's page must say **Phone line: Ready**.

| # | Sign in as | Do this | You should see |
|---|---|---|---|
| P1 | Super Admin | **Users → Test Moderator → Phone calls**. Type the TxContact seat in **Seat number** (for example 70001) and its password in **Seat password**. Click **Save phone seat**. | **Phone seat saved.** |
| P2 | Project Admin | Use a project whose recording type is phone calls (Test project is face-to-face), with Test Moderator and Test QC Executive in its team. Add two participants **with phone numbers** (Indian mobile numbers, +91) who agree to the consent form (steps 2 to 5). **Tasks → New task** in that project. Assign Test Moderator. | Status **Assigned**. |
| P3 | Moderator | Open the task. **Start session**, then **Start call**. | **On the call**, and the first phone rings. The history shows what TxContact answered. |
| P4 | Moderator | When A answers, click **A answered – call B**. When B answers, click **B answered – start recording**. Mute yourself and listen. | B's phone rings into the same call. The recording starts at the second click. |
| P5 | Moderator | Let them talk for a minute. Click **Stop and close call**. | **Fetching the recording**; within a few minutes **Check the call recording**. |
| P6 | Moderator | Fill the **Device details** of both people if asked (**Save device details**). Click **Listen**, then **Send to QC**. | The recording plays. Status **Audio QC**. The automatic check does not fail on channels. |
| P7 | Project Admin | Open **Phone calls** in the menu. | The call is counted; **All calls** lists it with **Recording stored**. **Download calls (CSV)** saves the list. |
| P8 | Project Admin | Continue from step 12 of the main test (QC, approval, download). | The details file (.json) has a **call** section. |

Extra phone checks: start a call and click **Cancel this call → No answer** (a new call can be
started); let a call sit after **Stop and close call** with TxContact's recording login wrong (after the
search window the call shows **Needs a person** with the reason, and can be cancelled).

Please tell us what you see at P3 to P5: whether the second number can be added, whether both
people hear each other with the moderator muted, and whether the recording has both voices.

## Not in this version

Downloads for the Client Viewer, and transcription. Phone calls are built but
have not been tried on the TxContact account yet: treat the phone-call test above as the first trial.

## Reporting a problem

Send us: the step number, the account you used, what you expected, what you saw, and a
screenshot. The time it happened helps us find it in the logs.
