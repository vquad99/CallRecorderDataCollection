# UI and UX audit

The screens checked, what was wrong, what changed and how it was proven. Newest audit first. The
rules the screens follow: `DESIGN_SYSTEM.md`. How the browser checks were run: `VISUAL_QA.md`.
Accessibility in detail: `ACCESSIBILITY_AUDIT.md`.

## 2026-12-15 (D-208)

**Code:** `main` at 7d56578 (D-206) and the fixes of D-208.
**Scope:** the screens D-206 added or changed, in depth; every main page as a Super Admin and
every role's page in Practice, at 360 and 1280 px; the signed-out pages.
**How:** the code of each D-206 screen traced from the click to the API and back to what is
shown; then a real browser (Chromium through Playwright) on a local copy of the production build
with the real API and database, axe-core 4.14.0 on each page, keyboard checks, screenshots
looked at by eye. Never against the live site (CLAUDE.md rule 10).

**Severity.** High: some people cannot finish a task. Medium: a WCAG 2.2 AA failure, or a task
made needlessly hard. Low: a small defect, or a best practice missed.

### Findings

| ID | Screen and route | User goal | Issue | Evidence | Severity, impact | Change | Validation |
|---|---|---|---|---|---|---|---|
| UX-1 | New task, `/tasks/new` | Make a task with Speaker 1 first | After **Swap**, the keyboard focus fell to the page itself: a keyboard user had to Tab from the top again | Tab to Swap, press Enter: `document.activeElement` was `BODY` at all 4 sizes | Medium (WCAG 2.4.3, focus order); every keyboard user who swaps | Focus moves to Participant A once the swap is drawn (`TaskCreatePage.tsx`; `Select` passes its `ref`) | `tasks.test.tsx` "swaps from the keyboard and leaves focus on participant A"; browser: focus on Participant A at 360, 768, 1280, 1920 px |
| UX-2 | Every task page, `/tasks/:code` (and other pages with a back link) | Go back to the list | The back link was 4.3:1 on the grey page background; small text needs 4.5:1 | axe `color-contrast` on `.back-link` | Medium (WCAG 1.4.3); people with low vision | The back link uses the darker blue `--primary-hover` (6.7:1) | `contrast.test.ts`; axe: no violation |
| UX-3 | A wrong address (the not-found page) | Get back to work | **Go to projects** was 4.3:1 | axe `color-contrast` on `.state > a`, 360 and 1280 px | Medium (WCAG 1.4.3) | Same darker blue for links in a page state | `contrast.test.ts`; axe |
| UX-4 | Progress dashboards, `/projects/:id/progress` | Learn how the figures are counted | **How these are counted** was 4.3:1 | axe `color-contrast` on `summary`, 360 and 1280 px | Medium (WCAG 1.4.3) | Same darker blue (`charts.css`) | `contrast.test.ts`; axe |
| UX-5 | Task page and a participant's documents: the signed consent form's button | Open the signed form | Its spoken name ("View the signed consent form of P000001") did not contain the words shown on it (the file name): a voice-control user saying the visible words could not press it | axe `label-content-name-mismatch` on `.mx-file__open` | Low to Medium (WCAG 2.5.3, label in name) | The name starts with the file name: "asha-consent.pdf: view the signed consent form of P000001" (`TaskSide.tsx`) | `consentfix.test.tsx`, `documents.test.tsx`; axe |
| UX-6 | Wide tables on a phone: Calls, Progress, a participant's page; the guide's tables and examples | Read a whole table on a narrow screen | A table wider than its frame scrolls sideways inside it, but a keyboard user could not reach the frame to scroll it, unless the table held a link | axe `scrollable-region-focusable` on 5 of 84 page loads | Medium (WCAG 2.1.1, keyboard); keyboard users on phones, and on a zoomed laptop | While its content is wider than it, the frame is a Tab stop: a named group ("*table*, scrolls sideways") with a 2 px focus ring; when it fits, no extra Tab stop (`hooks/useScrollsSideways.ts`, used by `DataTable` and the guide) | `markdown.test.tsx`; browser: 26 keyboard checks (Tab reaches it, the ring shows, the arrow keys scroll it, a Tab stop only while it scrolls, also in a section just opened) |
| UX-7 | Guide, `/guide`, on a 360 px phone | Read the guide | The page was 2 px wider than the screen, so it wobbled sideways: the file-name pattern `{a}_{b}_{a_pin}_{b_pin}_{conversation}` (280 px) sat in a 234 px list item | Page width 362 px on a 360 px screen | Low | Code inside the guide's text breaks at the line's end (`guide.css`) | `journeys/layout.spec.ts` now also checks 360 px: it fails on the old stylesheet (2 px) and passes now |
| UX-8 | Signed-out pages: `/login`, `/forgot-password`, `/reset-password`, a participant's link | Sign in; read why it failed | The grey small text was 3.8:1 to 4.5:1 (the side panel's figures, the footer, field hints); the error message's red 4.4:1 | axe `color-contrast` on up to 8 parts of a page, including "Invalid email or password" | Medium (WCAG 1.4.3); the first page every user sees | In the signed-out palette: grey #7a7268 → #6e665c, red #b2473e → #a9433b, the panel's footer in the same grey (was #727d94, 3.4:1). The look stays paper and teal | `contrast.test.ts` (signed-out pairs; 9 fail on the old values); axe: none at 360 and 1280 px, the refused sign-in included |
| UX-9 | A participant's page, `/portal`, with no or a broken link; its Super Admin preview | Understand that the link does not work | The page had no title (h1) in that state: someone moving by headings found none | axe `page-has-heading-one` | Low (best practice; WCAG 1.3.1, 2.4.6) | **Not found** is the page's h1 there (`ErrorState level="h1"`) | `portal.test.tsx`, `StateViews.test.tsx`; axe |
| UX-10 | (tests) | — | The layout journey checked phones at 390 px only, so UX-7 went unseen | — | Low | It checks 360, 390 and 1920 px | Runs in CI (journeys job) |
| UX-11 | (first screen) | Fast first page | The fixes added about 0.2 KB to the first screen, whose limit (135 KB) had 69 bytes left | `scripts/check-bundle.mjs`: 135.1 KB, over the limit | — | Removed what no page used: 2 icons (`copy`, `userMinus`) and a dead selector (`.calls-list__head`, in 11 places); that brought it back to 135.0 KB, a few bytes either side of the limit from one build to the next (the file names carry content hashes). The limit is now 136 KB (D-208) | `Icon.test.ts` fails on an unused icon; the bundle check passes |
| UX-12 | Every form: text fields and lists to choose from | See where to type | A field's border was 1.6:1 against the white section and the white field; the edge of a control needs 3:1 when nothing else shows it. axe does not test this | Measured from the stylesheet: `--border-strong` #cacdd9 on #ffffff | Medium (WCAG 1.4.11); people with low vision, bright screens outdoors | The border takes the colour the hover used, `--muted` (4.9:1; 5.6:1 on the signed-out pages); hover goes a step darker. Every form's fields look a little firmer | `contrast.test.ts` "a text field's border" (fails on the old stylesheet) |

### The D-206 screens

Checked at 360, 768, 1280 and 1920 px: what shows, the data behind it, the keyboard, axe, overflow
and the console. No defect apart from UX-1, UX-2 and UX-5.

| Screen | What was checked |
|---|---|
| Rules → Speakers | The **Speaker 1 has the lower speaker ID** tick shows its state and its hint says what it does on New task; saving keeps it |
| Rules → Approval | The **QC takes at least the recording's length** tick, the same way |
| New task | With A's speaker ID higher than B's, the warning names both IDs and the way out; **Create task** stays off while the order is wrong; **Swap** fixes it in one step and Create task comes on. The IDs are the participants' own, from the API |
| Add many tasks | The help text states the same rule |
| QC decision (Practice, a 24 s recording) | "QC takes at least as long as the recording (24 s): you can decide in 0:24" counts down; Pass, Reject and Send back stay off, each tied to that text (`aria-describedby`) so a screen reader says why; at 0:00 they come on. The text has `role="timer"`, so it is not read out every second |

### Seen, not changed

- The colours are KoboToolbox's published palette, chosen by the owner (D-099). Only colour
  values are used; recorded in `DESIGN_SYSTEM.md`.
- The first screen's limit was raised to 136 KB (UX-11): it holds 135.0 KB.
- There is no Figma file for this product: screens are designed in code and checked in a real
  browser. Nothing was compared with a Figma design.
