// Journey: from an empty project to a recorded face-to-face conversation, through the interface
// only, by the people who would do it (owner's test list, Option D).
// Requirements: USER-001, USER-002, AUTH-004, PROJ-001, PROJ-002, PROJ-009, PART-001, TASK-001,
// TASK-002, TASK-003, PART-006, FTF-001..FTF-014, AUDIO-014, STOR-005, SEC-001, EXP-005,
// EXP-009, EXP-010
import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import {
  ADMIN_EMAIL,
  agree,
  api,
  emailedLink,
  fillDeviceDetails,
  fillSpeakerDetails,
  fillUpiId,
  NEW_PASSWORD,
  playToEnd,
  requireSetup,
  runCode,
  SEEDED_PASSWORD,
  sha256,
  signIn,
} from "./support";

/** Select the option whose text names this participant (the label also carries the code). */
async function pickParticipant(page: Page, label: string, name: string) {
  const option = page.getByLabel(label).locator("option", { hasText: name });
  await expect(option).toHaveCount(1);
  await page.getByLabel(label).selectOption((await option.getAttribute("value")) ?? "");
}

interface Asset {
  id: string;
  kind: string;
  sample_rate: number;
  bit_depth: number;
  channels: number;
  size_bytes: number;
  sha256: string;
}

test("set up a project, invite a moderator, and record a face-to-face conversation", async ({
  browser,
}, info) => {
  requireSetup();
  const code = runCode(info);
  const name = `Journey ${code}`;
  const moderatorEmail = `moderator.${code.toLowerCase()}@example.org`;
  const admin = await (await browser.newContext()).newPage();
  const moderator = await (await browser.newContext()).newPage();
  let projectUrl = "";
  let projectCode = "";
  let taskUrl = "";

  await test.step("the Super Admin creates and opens the project", async () => {
    await signIn(admin, ADMIN_EMAIL, SEEDED_PASSWORD);
    await admin
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Projects" })
      .click();
    await admin.getByRole("link", { name: "New project" }).click();
    await admin.getByLabel(/^Name/).fill(name);
    // One recording type per project (D-153), and how participants give consent (D-173).
    await admin.getByRole("radio", { name: "Face-to-face" }).check();
    await admin
      .getByRole("radio", { name: "Online (participant agrees on their personal page)" })
      .check();
    await admin.getByRole("button", { name: "Create project" }).click();
    // The platform gives the project code (D-083) and goes back to the list (D-084).
    const note = admin.getByRole("status").filter({ hasText: `${name} created.` });
    await expect(note).toHaveText(new RegExp(`^PRJ\\d{4,} ${name} created\\.`));
    projectCode = ((await note.textContent()) ?? "").split(" ")[0] ?? "";
    await admin.getByRole("link", { name: projectCode, exact: true }).click();
    await expect(admin.getByRole("heading", { level: 1 })).toHaveText(`${projectCode} · ${name}`);
    projectUrl = new URL(admin.url()).pathname;
    await admin.getByRole("button", { name: "Make active" }).click();
    await admin.getByRole("dialog").getByRole("button", { name: "Make active" }).click();
    await expect(admin.getByText("This project accepts new work.")).toBeVisible();
    await admin.getByRole("link", { name: "Languages" }).click();
    await admin.getByRole("combobox", { name: /^Language/ }).selectOption("hi");
    await admin.getByRole("button", { name: "Add language" }).click();
    await expect(admin.getByRole("row").filter({ hasText: /^Hindi \(hi\)/ })).toBeVisible();
  });

  await test.step("the Super Admin invites a moderator by email", async () => {
    const sent = Date.now() - 1000;
    await admin
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Users" })
      .click();
    await admin.getByRole("link", { name: "Add user" }).click();
    await admin.getByLabel(/^Email/).fill(moderatorEmail);
    await admin.getByLabel(/^Name/).fill(`Moderator ${code}`);
    await admin.getByRole("checkbox", { name: "Moderator" }).check();
    await admin.getByRole("button", { name: "Add and send invitation" }).click();
    await expect(admin.getByText(`${moderatorEmail} was invited by email`)).toBeVisible();

    await test.step("the moderator sets a password from the email and signs in", async () => {
      await moderator.goto(await emailedLink(moderatorEmail, sent));
      await moderator.getByLabel(/^New password/).fill(NEW_PASSWORD);
      await moderator.getByLabel(/^Repeat new password/).fill(NEW_PASSWORD);
      await moderator.getByRole("button", { name: "Set password" }).click();
      await expect(moderator.getByText("Your password is set. You can sign in now.")).toBeVisible();
      await signIn(moderator, moderatorEmail, NEW_PASSWORD);
    });
  });

  await test.step("the Super Admin adds the moderator and two participants to the project", async () => {
    await admin.goto(`${projectUrl}/team`);
    await admin.getByLabel("Find by name or email").fill(moderatorEmail);
    await admin.getByRole("button", { name: "Search" }).click();
    // The people found are a table now, one row each (D-158).
    await admin
      .getByRole("row")
      .filter({ hasText: moderatorEmail })
      .getByRole("button", { name: /^Add/ })
      .click();
    await expect(admin.getByText(`${moderatorEmail} added.`)).toBeVisible();
    await admin
      .getByRole("navigation", { name: "Project sections" })
      .getByRole("link", { name: "Participants" })
      .click();
    for (const person of ["Asha", "Bina"]) {
      await admin.getByRole("button", { name: "Add participant" }).first().click();
      const form = admin.getByRole("dialog", { name: "Add participant" });
      await form.getByLabel(/^Name or label/).fill(`${person} ${code}`);
      // Every participant has an email: the consent form is sent there (D-128).
      await form
        .getByLabel(/^Email address/)
        .fill(`${person.toLowerCase()}.${code.toLowerCase()}@example.org`);
      await form.getByLabel(/^Language/).selectOption("hi");
      await fillSpeakerDetails(form); // every one, for someone new (D-143)
      await fillUpiId(form, `${person.toLowerCase()}.${code.toLowerCase()}@ybl`); // D-176
      await form.getByRole("button", { name: "Add participant" }).click();
      await expect(admin.getByRole("cell", { name: `${person} ${code}` })).toBeVisible();
      // The project's consent form goes out by itself (D-129; the project has the sample text).
      await expect(admin.getByText(/ added\. Consent form emailed\.$/)).toBeVisible();
    }
  });

  await test.step("a task waits until both have agreed to the consent form (D-129)", async () => {
    await admin
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Tasks" })
      .click();
    await admin.getByRole("link", { name: "New task" }).click();
    await admin
      .getByLabel("Project (active projects)")
      .selectOption({ label: `${projectCode} ${name}` });
    await expect(
      admin.getByText(/Nobody here has agreed yet, and a task needs two\./),
    ).toBeVisible();
    await expect(
      admin.getByLabel("Participant A").locator("option", { hasText: `Asha ${code}` }),
    ).toHaveCount(0);
    // Each answers "I agree" on their personal page.
    const projectId = projectUrl.split("/")[2] ?? "";
    const listed = await api<{ items: { id: string }[] }>(
      admin,
      "GET",
      `/api/v1/projects/${projectId}/participants`,
    );
    for (const person of listed.items) await agree(admin, projectId, person.id);
  });

  await test.step("the Super Admin creates the task and assigns the moderator", async () => {
    await admin.reload();
    await admin
      .getByLabel("Project (active projects)")
      .selectOption({ label: `${projectCode} ${name}` });
    // The project records face-to-face only: its tasks take that type, nothing to choose (D-153).
    await expect(admin.getByText("(the project's type)")).toBeVisible();
    await pickParticipant(admin, "Participant A", `Asha ${code}`);
    await pickParticipant(admin, "Participant B", `Bina ${code}`);
    await admin.getByRole("button", { name: "Create task" }).click();
    await expect(admin.getByRole("heading", { level: 1, name: /^Task T\d{6}$/ })).toBeVisible();
    taskUrl = new URL(admin.url()).pathname;
    await admin
      .getByLabel("Moderator")
      .selectOption({ label: `Moderator ${code} (${moderatorEmail})` });
    await admin.getByRole("button", { name: "Assign" }).click();
    await expect(admin.getByText(`Moderator ${code}`).first()).toBeVisible();
  });

  await test.step("the moderator finds the task and starts it: nobody waits for consent", async () => {
    await moderator
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Tasks" })
      .click();
    const taskCode =
      (await admin.getByRole("heading", { level: 1 }).textContent())?.replace("Task ", "") ?? "";
    await moderator.getByRole("link", { name: taskCode }).click();
    // D-091: one button starts the session; the recorder link then appears in the same card.
    await moderator.getByRole("button", { name: "Start session" }).click();
    await expect(moderator.getByText("In progress").first()).toBeVisible();
    await expect(moderator.getByRole("heading", { name: "Waiting for consent" })).toHaveCount(0);
  });

  await test.step("the moderator records the conversation and plays it back", async () => {
    await moderator.getByRole("link", { name: "Open the recorder" }).click();
    // Before Start recording: the project's reminders, with each speaker's own ID said digit by
    // digit (D-147, D-195).
    const reminders = moderator.getByRole("note", { name: "Reminders" });
    await expect(reminders).toContainText(
      /speaker ID \d{3,}: “(zero|one|two|three|four|five|six|seven|eight|nine)( |”)/,
    );
    await expect(reminders).toContainText("Talk about:");
    await expect(reminders).toContainText("2.5 feet");
    await moderator.getByRole("button", { name: "Allow microphone" }).click();
    await moderator.getByRole("button", { name: "Start recording" }).click();
    await expect(moderator.getByText(/Recording 0:0[1-9]/)).toBeVisible();
    await moderator.waitForTimeout(7_000);
    await moderator.getByRole("button", { name: "Stop and save" }).click();
    await expect(moderator.getByRole("heading", { name: "Recording saved" })).toBeVisible({
      timeout: 60_000,
    });
    // Recorded at the project's rate and kept as recorded (owner 2026-11-17): one file, named in
    // plain words; the original capture is in the Super Admin's technical details only.
    await expect(moderator.getByText("Recorded at 16000 Hz.")).toBeVisible();
    await expect(moderator.getByText("Recording, 16000 Hz, mono")).toBeVisible();
    await expect(moderator.getByText("Original capture")).toHaveCount(0);
    await moderator.getByRole("button", { name: "Listen" }).click();
    const played = await playToEnd(moderator, "Recorded conversation");
    expect(played.error).toBeNull();
    expect(played.ended).toBe(true);
    expect(played.duration).toBeGreaterThan(5);
    await expect(moderator.getByText("The task is now marked as recorded.")).toBeVisible();
  });

  await test.step("the moderator fills both speakers' device details beside Send to QC (D-147)", async () => {
    // Send to QC waits for them; the task stays Recorded here (the steps below expect it).
    await expect(moderator.getByRole("button", { name: "Send to QC" })).toBeDisabled();
    await fillDeviceDetails(moderator, "face to face");
    await expect(moderator.getByRole("button", { name: "Send to QC" })).toBeEnabled();
  });

  await test.step("the task shows as recorded, with its history", async () => {
    await admin.goto(taskUrl);
    await expect(admin.getByText("Recorded").first()).toBeVisible();
    await expect(admin.getByText("In progress → Recorded")).toBeVisible();
  });

  await test.step("the Super Admin downloads both files through short-lived links", async () => {
    const taskId = taskUrl.split("/").pop() ?? "";
    const [recording] = await api<{ id: string }[]>(
      admin,
      "GET",
      `/api/v1/tasks/${taskId}/recordings`,
    );
    const detail = await api<{ assets: Asset[] }>(
      admin,
      "GET",
      `/api/v1/recordings/${recording?.id}`,
    );
    expect(detail.assets.map((a) => a.kind).sort()).toEqual([
      "BROWSER_ORIGINAL",
      "FTF_DERIVED_PCM",
    ]);
    for (const asset of detail.assets) {
      const link = await api<{ url: string; expires_in: number }>(
        admin,
        "POST",
        `/api/v1/assets/${asset.id}/url`,
        { purpose: "download" },
      );
      expect(link.expires_in).toBe(300);
      const file = await admin.request.get(link.url);
      expect(file.status()).toBe(200);
      const body = await file.body();
      expect(body.length).toBe(asset.size_bytes);
      expect(sha256(body)).toBe(asset.sha256);
    }
  });

  await test.step("the Super Admin exports the project as a bundle with its checksum (D-105)", async () => {
    await admin.goto(`${projectUrl}/export`);
    // Nothing is approved yet: the default choice has nothing, every finished recording has one.
    await expect(admin.getByText(/Nothing to export/)).toBeVisible();
    await expect(admin.getByRole("button", { name: "Prepare export" })).toBeDisabled();
    await admin.getByLabel("Which recordings").selectOption("finished");
    await expect(admin.getByText("1 recording", { exact: true })).toBeVisible();
    // A project of one recording type (D-153): the count has no split by type.
    await expect(admin.getByText(/ of audio$/)).toBeVisible();
    await expect(admin.getByText(/face-to-face, 0 phone calls/)).toHaveCount(0);
    await admin.getByRole("button", { name: "Prepare export" }).click();
    const list = admin.getByRole("table", { name: "Prepared exports" });
    await expect(list.getByText("Ready", { exact: true })).toBeVisible({ timeout: 60_000 });
    const projectId = projectUrl.split("/").pop() ?? "";
    const listed = await api<{
      items: { id: string; state: string; sha256: string; size_bytes: number; files: number }[];
    }>(admin, "GET", `/api/v1/projects/${projectId}/exports`);
    const job = listed.items[0];
    expect(job?.state).toBe("READY");
    // The button gets a short-lived link and the browser saves the file from storage.
    const [download] = await Promise.all([
      admin.waitForEvent("download"),
      list.getByRole("button", { name: /^Download both_/ }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^both_PRJ\d+_\d{8}_\d{4}\.zip$/);
    const body = readFileSync(await download.path());
    expect(body.subarray(0, 2).toString()).toBe("PK");
    expect(body.length).toBe(job?.size_bytes);
    expect(sha256(body)).toBe(job?.sha256);
    await expect(admin.getByText(/The link works for 5 minutes/)).toBeVisible();
    await expect(list.getByText("Downloaded 1 time")).toBeVisible();
    // A report is one table, saved straight away.
    const [report] = await Promise.all([
      admin.waitForEvent("download"),
      admin.getByRole("button", { name: "Progress report as TSV" }).click(),
    ]);
    expect(report.suggestedFilename()).toMatch(/^progress_PRJ\d+_\d{8}\.tsv$/);
    const table = readFileSync(await report.path()).toString("utf8");
    expect(table.charCodeAt(0)).toBe(0xfeff);
    expect(table.split("\n")[0]).toContain("task_code\tstatus\tmode");
  });

  await test.step("the audit log shows what happened", async () => {
    await admin
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Audit log" })
      .click();
    for (const action of [
      "task.created",
      "consent.self_recorded",
      "recording.started",
      "recording.completed",
      "task.device_details_changed",
      "export.requested",
      "export.download_link",
    ]) {
      await admin.getByLabel("Action").fill(action);
      await expect(admin.getByText(action).first()).toBeVisible();
    }
  });
});
