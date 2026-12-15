# Visual QA

Each check of the screens in a real browser: what ran, at which sizes, and what was seen. Newest
first. Defects found: `UI_UX_AUDIT.md`. Accessibility: `ACCESSIBILITY_AUDIT.md`.

## Set-up

- The production build (`npm run build`) served by `vite preview` on 127.0.0.1, with the API
  and a local PostgreSQL holding test data. Each role's pages in Practice, which has sample data
  only. Never the live site (CLAUDE.md rule 10).
- Chromium through Playwright (headless, light colours, device scale 1), axe-core 4.14.0.
- Sizes: 360 × 800 (a small Android phone), 390 × 844 (a phone; the layout journey), 768 × 1024
  (a tablet), 1280 × 800 (a laptop), 1920 × 1080 (a wide screen).

## 2026-12-15 (D-208)

**Code:** `main` at 7d56578 (D-206) and the fixes of D-208. Every run below was repeated on the
final build.

| Run | What | Sizes | Checks | First run | Final run |
|---|---|---|---|---|---|
| D-206 screens | Rules → Speakers, Rules → Approval, New task (warning, Swap), Add many tasks, the QC decision in Practice | 360, 768, 1280, 1920 | 97: what shows, that it works, keyboard, focus, axe, page width, console | Focus lost after Swap (4 sizes); axe: the back link, the signed form's button | 97 pass |
| Every main page | 36 addresses as Super Admin, 6 pages in Practice (moderator, QC, SQC, participant) | 360, 1280 | axe, page width, console | 8 of 84 loads with axe violations; the guide 362 px wide on a 360 px screen | 84 loads: no violation, none too wide, no console error |
| Signed-out pages | Sign-in, forgotten password, new password, a participant's page with no link and with a bad link, a refused sign-in | 360, 1280 | axe, page width, console | Low contrast on every sign-in and password page; no h1 on the participant's page | No violation |
| Wide tables by keyboard | Calls, Progress, Guide | 360, 1280 | 26: a Tab stop only while it scrolls, named, reached by Tab, ring shown, arrow keys scroll | (new) | 26 pass |
| Target size | Every main page | 360, 1280 | axe `target-size` | — | No violation |
| Layout journey | `frontend/journeys/layout.spec.ts`: every main page and a project's tabs | 360, 390, 1920 | No page wider than the screen; no empty strip on a wide screen | 360 was not checked | Passes; fails on the old guide stylesheet (2 px) |
| Guide screenshots | `npm run guide:screenshots`: 7 pictures, compared pixel by pixel with the old ones | 1280 | What changed | — | The back link's darker blue, the fields' firmer border, Practice's dates and times |

**Console.** The only errors are expected: 401 from `/api/v1/auth/me` before signing in, and 404
for a participant link that is not valid.

### Screens looked at by eye

- New task with the order wrong (360 and 1280 px): the warning wraps cleanly, **Swap** sits
  under it, **Create task** is greyed; the fields' borders are firm; the back link is the darker
  blue.
- The QC decision with its countdown (360 px): the text wraps; the three buttons are greyed.
- Rules → Approval and Rules → Speakers (1280 px): ticks and hints line up with the rest.
- Calls (360 px): the "Calls by hour of the day" frame shows its blue ring and has moved
  sideways under the arrow keys. Guide (360 px): the same for the "Who does what" table.
- Sign-in after a wrong password (1280 px): the same paper-and-teal look, with darker grey text
  and a darker red message.
- The 7 guide pictures (`frontend/public/guide/`).

### Not covered

- Firefox, Safari and real phones; the tablet size for the D-206 screens only.
- No pixel-by-pixel regression suite: the guide pictures are documentation, compared by hand this
  time. The scripts of this run were one-off; what repeats in CI is the layout journey,
  `contrast.test.ts` and `pages.test.tsx` (`ACCESSIBILITY_AUDIT.md`).
- No Figma file exists to compare with.
