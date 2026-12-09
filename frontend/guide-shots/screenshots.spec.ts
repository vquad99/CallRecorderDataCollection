// Takes the user guide's screenshots (D-197) in practice mode (D-198): the real screens with
// sample data only, so no real person's details can appear in a picture. Run with
// `npm run guide:screenshots` whenever a screen shown here changes, then commit public/guide/.
import { expect, test, type Page } from "@playwright/test";

import { paperCamera } from "../journeys/support";

const OUT = "public/guide";

async function practise(page: Page, role: string, path: string): Promise<void> {
  await page.addInitScript((r) => window.sessionStorage.setItem("ccp-practice", r), role);
  await page.goto(path);
}

/** A picture of the page as it is now, once nothing is still loading. */
async function shot(page: Page, name: string): Promise<void> {
  await expect(page.locator(".spinner, [aria-busy='true']")).toHaveCount(0);
  // The guide shows the screens as they are for real: without the practice bar.
  await page.addStyleTag({ content: ".practice-bar { display: none !important; }" });
  await page.mouse.move(0, 0);
  await page.screenshot({ path: `${OUT}/${name}.png` });
}

test("moderator", async ({ page }) => {
  await paperCamera(page);
  await practise(page, "MODERATOR", "/tasks");
  await expect(page.getByRole("link", { name: "T000211" })).toBeVisible();
  await shot(page, "moderator-tasks");

  await page.getByRole("link", { name: "T000211" }).click();
  await page.getByRole("button", { name: "Start session" }).click();
  await expect(page.getByRole("heading", { name: "Photos before recording" })).toBeVisible();
  await shot(page, "moderator-photos");

  await page.getByRole("button", { name: "Photograph signed consent form of P000101" }).click();
  const camera = page.getByRole("dialog");
  await camera.getByRole("button", { name: "Take photo" }).click();
  await expect(camera.getByRole("button", { name: "Use photo, next page" })).toBeVisible();
  await shot(page, "moderator-camera");
  await camera.getByRole("button", { name: "Use photo, next page" }).click();
  await camera.getByRole("button", { name: "Take photo" }).click();
  await camera.getByRole("button", { name: "Use photo" }).click();

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Tasks" }).click();
  await page.getByRole("link", { name: "T000212" }).click();
  await page.getByRole("button", { name: "Start session" }).click();
  await page.getByRole("button", { name: "Start call" }).click();
  await page.getByRole("button", { name: /A answered/ }).click();
  await expect(page.getByRole("button", { name: /B answered/ })).toBeVisible();
  await shot(page, "moderator-call");
});

test("QC Executive", async ({ page }) => {
  await practise(page, "QC_EXECUTIVE", "/tasks");
  await page.getByRole("link", { name: "T000190" }).click();
  await expect(page.getByRole("region", { name: "QC checklist" })).toBeVisible();
  await shot(page, "qc-checklist");
});

test("SQC", async ({ page }) => {
  await practise(page, "SQC", "/tasks");
  await page.getByRole("link", { name: "T000185" }).click();
  await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();
  await shot(page, "sqc-check");
});

test("participant", async ({ page }) => {
  await practise(page, "PARTICIPANT", "/portal#practice");
  await expect(page.getByText("P000103").first()).toBeVisible();
  await shot(page, "participant-page");
});
