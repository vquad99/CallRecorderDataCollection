# Accessibility audit

Target: WCAG 2.2 level AA. Newest audit first. Each defect, its fix and its test are in
`UI_UX_AUDIT.md` (UX-numbers); the browser runs in `VISUAL_QA.md`; the rules in
`DESIGN_SYSTEM.md`.

## How to run it again

1. Build the site and serve it locally (`npm run build`, then `vite preview`), with the API and a
   database holding test data. Never against the live site (CLAUDE.md rule 10).
2. In Playwright, open each page, load `node_modules/axe-core/axe.min.js` into it and run
   `axe.run(document)`: the default rules (WCAG 2.0, 2.1 and 2.2 A and AA, and best practices);
   then `axe.run(document, { runOnly: ["target-size"] })`, a WCAG 2.2 rule axe leaves off. Do it
   at 360 and 1280 px, signed in (every main page, and each role's pages in Practice) and signed
   out (sign-in, password reset, a participant's link).
3. jsdom cannot measure colour: `frontend/src/styles/contrast.test.ts` checks the colour pairs
   from the stylesheet, and `frontend/src/app/pages.test.tsx` runs axe without colour on every
   page in CI.

## 2026-12-15 (D-208)

**Code:** `main` at 7d56578 (D-206) and the fixes of D-208. **Tools:** axe-core 4.14.0 in
Chromium (Playwright's build 1255), Playwright 1.64.1 for keyboard checks.

### Result

| Area | Before | After |
|---|---|---|
| Every main page, signed in, and each role's pages in Practice: 42 pages at 360 and 1280 px (84 loads) | 8 loads with axe violations: `scrollable-region-focusable` on 5, `color-contrast` on 4; the guide 2 px wider than a 360 px screen | 0 violations, no page wider than the screen, no console error |
| The D-206 screens (Rules → Speakers and Approval, New task, Add many tasks, the QC decision) at 360, 768, 1280 and 1920 px | `color-contrast` on the back link, `label-content-name-mismatch` on the signed form's button; focus lost after **Swap** | 97 checks pass; 0 violations |
| Signed-out pages: sign-in, forgotten password, new password, a participant's page without a valid link, a refused sign-in; 360 and 1280 px | `color-contrast` on every sign-in and password page (grey text 3.8 to 4.5:1, the error's red 4.4:1); no h1 on the participant's page without a valid link | 0 violations |
| Wide tables and examples, keyboard alone (Calls, Progress, Guide; 360 and 1280 px) | Not reachable by Tab | 26 checks pass: reached by Tab, ring shown, arrow keys scroll, a Tab stop only while it scrolls |
| Text fields' borders (measured; axe does not test WCAG 1.4.11) | 1.6:1 | 4.9:1 (5.6:1 signed out) |

### By success criterion

Only the criteria this audit touched or measured. "Checked" means by the tools above; "not
checked" means it still needs a person.

| WCAG 2.2 | Result | Evidence |
|---|---|---|
| 1.1.1 Non-text content | Pass (checked) | Icons are hidden from screen readers and every control has words; charts have **Show as a table**; axe |
| 1.3.1 Info and relationships | Pass (checked) | Tables have header cells (`DataTable`); fields have labels and tied hints; one h1 per page (UX-9); axe |
| 1.4.3 Contrast (minimum) | Fixed (UX-2, 3, 4, 8) | `contrast.test.ts` (every token pair, the signed-out palette, link-coloured selectors); axe 0 |
| 1.4.10 Reflow | Pass at 360 px (checked) | No page wider than 360 px (layout journey: 360, 390 px); wide data tables scroll inside their frame, which WCAG allows for tables. 320 px not checked |
| 1.4.11 Non-text contrast | Fixed for text fields (UX-12) | Field border 4.9:1; focus ring `--primary` 4.7:1 on white, 4.3:1 on the page background (3:1 needed). Other controls' edges not measured |
| 2.1.1 Keyboard | Fixed (UX-6) | Wide tables and examples reachable; the D-206 screens worked by keyboard alone |
| 2.3.3 Animation from interactions | Pass | `prefers-reduced-motion` turns every animation and transition off |
| 2.4.2 Page titled | Pass | Every page names itself in the browser tab (`pages.test.tsx`, `navigation.test.tsx`) |
| 2.4.3 Focus order | Fixed (UX-1) | Focus stays on Participant A after **Swap** at 4 sizes |
| 2.4.6 Headings and labels | Pass (checked) | Layout journey waits for an h1 on every main page; UX-9 |
| 2.4.7 Focus visible | Pass (checked) | 2 px outline on links, buttons, fields, `summary` and Tab-stop boxes; seen on Swap and the table frames |
| 2.4.11 Focus not obscured (minimum) | Not checked | The top bar stays at the top; whether it ever covers a focused control was not tested |
| 2.5.3 Label in name | Fixed (UX-5) | The signed form's button name starts with its file name |
| 2.5.8 Target size (minimum) | Pass (checked) | axe's `target-size` rule, which axe leaves off unless asked, found nothing on the 84 loads |
| 3.3.1 Error identification, 3.3.2 Labels or instructions | Pass on the screens checked | Errors are text in a notice announced at once (`role="alert"`); New task's warning says what is wrong and how to fix it |
| 4.1.2 Name, role, value | Pass (checked) | axe 0; the table frames are named groups while they scroll |
| 4.1.3 Status messages | Pass on the screens checked | Loading is announced politely; the QC countdown is a `timer`, not read out every second; disabled decision buttons point to the text that says why |

### Not done

- **Screen readers.** Not tried with NVDA, JAWS, VoiceOver or TalkBack. Worth doing first on the
  QC decision (countdown, disabled buttons), New task (warning and Swap) and the recorder.
- **Real devices and other browsers.** Chromium only; no Firefox, Safari, iPhone or Android.
- **Zoom.** Not tried at 200 % and 400 % on a laptop, or at 320 px wide.
- **Windows contrast themes** (forced colours) not tried.
- **2.4.11, and 1.4.11 for controls other than text fields:** see the table.
- **Figma:** there is no Figma file for this product, so nothing was compared with one.
