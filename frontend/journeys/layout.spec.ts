// Journey: every main page fits the screen it is on (D-186). On a phone no page is wider than
// the screen (a wide table scrolls inside its own frame); on a wide screen the content runs to
// the right edge, with no empty strip beside it. Requirements: FND-020, PWA-003
import { expect, test, type Page } from "@playwright/test";

import { ADMIN_EMAIL, requireSetup, SEEDED_PASSWORD, signIn } from "./support";

const PAGES = [
  "/dashboard",
  "/projects",
  "/projects/new",
  "/tasks",
  "/tasks/new",
  "/calls",
  "/participants",
  "/payments",
  "/device-check",
  "/status",
  "/admin/users",
  "/admin/audit",
  "/admin/settings",
  "/guide",
  "/practice",
];
const PROJECT_TABS = ["", "/progress", "/team", "/participants", "/tasks", "/audio", "/rules"];

/** How far the page reaches past the screen's right edge, and the empty strip between the
 * content and the right edge of the area beside the menu (the scroll bar's room left out). */
function measure(page: Page) {
  return page.evaluate(() => {
    const screen = document.documentElement.clientWidth;
    const area = document.querySelector(".shell__main")?.getBoundingClientRect().right ?? screen;
    const content = document.querySelector(".section-layout__main, .shell__content");
    const right = content ? content.getBoundingClientRect().right : area;
    return { past: document.documentElement.scrollWidth - screen, strip: area - right };
  });
}

test("every main page fits a phone and fills a wide screen", async ({ browser }) => {
  requireSetup();
  const page = await (
    await browser.newContext({ viewport: { width: 1920, height: 1080 } })
  ).newPage();
  await signIn(page, ADMIN_EMAIL, SEEDED_PASSWORD);
  const answer = (await (await page.request.get("/api/v1/projects?page_size=1")).json()) as
    { id: string }[] | { items: { id: string }[] };
  const first = (Array.isArray(answer) ? answer : answer.items)[0];
  const paths = [...PAGES, ...(first ? PROJECT_TABS.map((t) => `/projects/${first.id}${t}`) : [])];
  for (const [name, size] of [
    // 360 px: the narrowest common Android phone (UI audit 2026-12-15 found the guide 2 px too
    // wide there; 390 px had not shown it).
    ["small phone", { width: 360, height: 800 }],
    ["phone", { width: 390, height: 844 }],
    ["wide", { width: 1920, height: 1080 }],
  ] as const) {
    await page.setViewportSize(size);
    for (const path of paths) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const { past, strip } = await measure(page);
      expect(past, `${path} on a ${name} is wider than the screen`).toBeLessThanOrEqual(0);
      if (name === "wide") expect(strip, `${path}: empty strip on the right`).toBeLessThan(2);
    }
  }
});
