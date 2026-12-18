// Practice mode (D-198) in a real browser: a Super Admin opens Practice from the menu and works
// the moderator's sample tasks end to end (photos of a two-page form, a face-to-face recording
// with the microphone, a pretend phone call, device details, Send to QC), then the QC Executive's
// and the SQC's sample checks and the participant's page. Throughout practice, not one request
// reaches the server: the page answers them itself.
import { expect, test, type Page } from "@playwright/test";

import {
  ADMIN_EMAIL,
  fillDeviceDetails,
  paperCamera,
  requireSetup,
  SEEDED_PASSWORD,
  signIn,
} from "./support";

/** Every request that leaves the page for the platform's server or another site, from now on. */
function watchNetwork(page: Page): string[] {
  const sent: string[] = [];
  const site = new URL(test.info().project.use.baseURL ?? "http://127.0.0.1:5181").origin;
  page.on("request", (request) => {
    const url = new URL(request.url());
    const own = url.origin === site;
    if (!own || /^\/(api|health)(\/|$)/.test(url.pathname))
      sent.push(`${request.method()} ${url.href}`);
  });
  return sent;
}

/** Nothing practice answered with "not available in practice". */
async function nothingRefused(page: Page): Promise<void> {
  const refused = await page.evaluate(
    () => (window as unknown as { __practice?: { refused: string[] } }).__practice?.refused ?? null,
  );
  expect(refused).toEqual([]);
}

/** Practise a role from the start, without the real sign-in (QC, SQC, participant). */
async function practiseAs(page: Page, role: string, path: string): Promise<string[]> {
  await page.addInitScript((r) => window.sessionStorage.setItem("ccp-practice", r), role);
  const sent = watchNetwork(page);
  await page.goto(path);
  return sent;
}

/** Takes the photos of one paper in the camera window: a photo of each page. */
/** Photographs `taken` of the paper's `pages` pages in the camera window; a page left out after
 * them is skipped (D-200: the address proof's page 2 is optional). */
async function photograph(page: Page, label: string, pages: number, taken = pages): Promise<void> {
  await page.getByRole("button", { name: label }).click();
  const camera = page.getByRole("dialog");
  for (let n = 1; n <= taken; n++) {
    if (pages > 1)
      await expect(camera.getByText(new RegExp(`^Page ${n} of ${pages}`))).toBeVisible();
    await camera.getByRole("button", { name: "Take photo" }).click();
    await camera
      .getByRole("button", { name: n < pages ? "Use photo, next page" : "Use photo" })
      .click();
  }
  if (taken < pages) {
    await expect(camera.getByText(`Page ${taken + 1} of ${pages} (optional)`)).toBeVisible();
    await camera.getByRole("button", { name: `Skip page ${taken + 1} and send` }).click();
  }
  await expect(camera).toHaveCount(0);
}

test("practice as a moderator: real screens, sample tasks, nothing reaches the server", async ({
  page,
}) => {
  requireSetup();
  await paperCamera(page);
  await signIn(page, ADMIN_EMAIL, SEEDED_PASSWORD);
  let sent: string[] = [];

  await test.step("the Practice page offers a Super Admin every role", async () => {
    await page
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Practice" })
      .click();
    for (const role of ["Moderator", "QC Executive", "SQC", "Participant"])
      await expect(page.getByRole("button", { name: `Practise as ${role}` })).toBeVisible();
    await page.getByRole("button", { name: "Practise as Moderator" }).click();
    await page.waitForURL("**/tasks");
    // From the first load of practice on, watch everything the page sends.
    sent = watchNetwork(page);
    await page.reload();
    await expect(
      page.getByText(/Practice as Moderator: sample data, nothing is saved/),
    ).toBeVisible();
    await expect(page.getByText("Phone line: Ready")).toBeVisible();
    for (const code of ["T000211", "T000212", "T000205", "T000201"])
      await expect(page.getByRole("link", { name: code })).toBeVisible();
  });

  await test.step("photos of both people's two-page forms and address proofs, then record", async () => {
    await page.getByRole("link", { name: "T000211" }).click();
    await page.getByRole("button", { name: "Start session" }).click();
    // D-200: one address proof with both sides, the other with page 2 skipped.
    for (const [code, sides] of [
      ["P000101", 2],
      ["P000102", 1],
    ] as const) {
      await photograph(page, `Photograph signed consent form of ${code}`, 2);
      await photograph(page, `Photograph address proof of ${code}`, 2, sides);
    }
    await page.getByRole("link", { name: "Open the recorder" }).click();
    const reminders = page.getByRole("note", { name: "Reminders" });
    await expect(reminders).toContainText("speaker ID 101: “one zero one”");
    await page.getByRole("button", { name: "Allow microphone" }).click();
    await page.getByRole("button", { name: "Start recording" }).click();
    await expect(page.getByText(/Recording 0:0[1-9]/)).toBeVisible();
    await page.waitForTimeout(4_000);
    await page.getByRole("button", { name: "Stop and save" }).click();
    await expect(page.getByRole("heading", { name: "Recording saved" })).toBeVisible();
    await expect(page.getByText("Recording, 16000 Hz, mono")).toBeVisible();
    await expect(page.getByRole("button", { name: "Send to QC" })).toBeDisabled();
    await fillDeviceDetails(page, "face to face");
    await page.getByRole("button", { name: "Send to QC" }).click();
    await expect(page.locator(".page-header .badge").first()).toHaveText("Audio QC");
  });

  await test.step("a pretend phone call: A answers, B answers, record, close, then Send to QC", async () => {
    await page
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Tasks" })
      .click();
    await page.getByRole("link", { name: "T000212" }).click();
    await page.getByRole("button", { name: "Start session" }).click();
    await page.getByRole("button", { name: "Start call" }).click();
    await expect(page.getByText("Phone line: On a call")).toBeVisible();
    await page.getByRole("button", { name: /A answered/ }).click();
    await page.getByRole("button", { name: /B answered/ }).click();
    await page.waitForTimeout(3_000);
    await page.getByRole("button", { name: "Stop and close call" }).click();
    await expect(page.getByText("Phone line: Ready")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Check the call recording" })).toBeVisible({
      timeout: 30_000,
    });
    await page.getByRole("button", { name: "Listen" }).first().click();
    await expect(page.getByLabel("Recording", { exact: true })).toBeVisible();
    await fillDeviceDetails(page, "call");
    await page.getByRole("button", { name: "Send to QC" }).click();
    await expect(page.locator(".page-header .badge").first()).toHaveText("Audio QC");
  });

  await test.step("nothing was sent, and every screen was answered", async () => {
    await nothingRefused(page);
    expect(sent).toEqual([]);
  });

  await test.step("Exit practice brings back the real platform", async () => {
    await page.getByRole("button", { name: "Exit practice" }).first().click();
    await page.waitForURL("**/practice");
    await expect(page.getByRole("button", { name: "Practise as Moderator" })).toBeVisible();
    await expect(page.getByText(/sample data, nothing is saved/)).toHaveCount(0);
  });
});

test("practice as the QC Executive: answer the checklist and pass", async ({ page }) => {
  const sent = await practiseAs(page, "QC_EXECUTIVE", "/tasks");
  await page.getByRole("link", { name: "T000190" }).click();
  const checklist = page.getByRole("region", { name: "QC checklist" });
  await expect(checklist).toBeVisible();
  // Yes everywhere, then No wherever Yes fails the recording.
  const groups = checklist.getByRole("radiogroup");
  await expect(groups.first()).toBeVisible();
  const count = await groups.count();
  expect(count).toBeGreaterThan(20);
  for (let i = 0; i < count; i++) await groups.nth(i).getByText("Yes", { exact: true }).click();
  const failing = checklist.locator(".yn__opt.is-fail");
  while ((await failing.count()) > 0)
    await failing.first().locator("xpath=..").getByText("No", { exact: true }).click();
  await page.getByRole("button", { name: "Pass", exact: true }).click();
  await expect(page.locator(".page-header .badge").first()).toHaveText("Approved");
  await nothingRefused(page);
  expect(sent).toEqual([]);
});

test("practice as the SQC: approve a recording QC passed", async ({ page }) => {
  const sent = await practiseAs(page, "SQC", "/tasks");
  await page.getByRole("link", { name: "T000185" }).click();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.locator(".page-header .badge").first()).toHaveText("Approved");
  await nothingRefused(page);
  expect(sent).toEqual([]);
});

test("practice as a participant: their private page", async ({ page }) => {
  const sent = await practiseAs(page, "PARTICIPANT", "/portal#practice");
  await expect(page.getByText(/Practice as Participant/)).toBeVisible();
  await expect(page.getByText("P000103").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your camera and microphone" })).toBeVisible();
  await nothingRefused(page);
  expect(sent).toEqual([]);
});
