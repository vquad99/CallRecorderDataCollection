# Design system

The rules every screen follows, and why. The code is the source: `frontend/src/styles/global.css`
(tokens and shared styles) and `frontend/src/components/` (shared parts). If this page and the
code disagree, fix one of them in the same change. Audits of the screens: `UI_UX_AUDIT.md`,
`ACCESSIBILITY_AUDIT.md`, `VISUAL_QA.md`.

## 1. Who it is for, and the direction

A working tool for a speech-data collection team. Super Admin, Project Admin, Moderator, QC
Executive, SQC and Client Viewer sign in; a participant sees one private page. People use it for
hours, on laptops and on phones in the field, to find a task, act on it and check figures. So the
look is quiet and dense: "matrix and tables" rather than "cards and boxes" (owner, D-150).

- White sections with thin grey lines on a light grey page (D-156). No shadows, except on windows
  and menus.
- One working blue for links, main buttons and focus (D-063). Other colours only for meaning:
  green done, amber waiting, red refused or deleting, teal in progress (D-141).
- Tables for records; figures as a row of numbers; a chart only where a trend matters, and every
  chart has **Show as a table**.
- A blue side menu, a second panel for a project's own pages, a white top bar (D-150).
- The signed-out pages (sign-in, password reset, a participant's link) have a look of their own:
  paper and teal, IBM Plex Sans (D-087).

The colours come from KoboToolbox's published palette, at the owner's request (D-099: "refer
kobotoolbox.org"). Only colour values are used: no logo, name or screen of theirs.

## 2. Type

| Use | Font | Size | Weight |
|---|---|---|---|
| Page title (h1, one per page) | Roboto | 1.375rem (22 px) | 500 |
| Section title (h2) | Roboto | 1rem (16 px) | 500 |
| Sub-title (h3) | Roboto | 0.875rem (14 px) | 500 |
| Table text, labels, most page text | Roboto | 0.8125rem (13 px) | 400; 500 for labels and buttons |
| Hints, small print | Roboto | 0.75rem (12 px) | 400 |
| Codes (task and participant codes) | system monospace | 0.85em | 400 |
| Signed-out pages | IBM Plex Sans, IBM Plex Mono | 0.9375rem (15 px) base | 400 to 600 |

- Fonts are served by the site itself (`@fontsource`, Latin only): the content policy allows no
  font from another site. Roboto 400 and 500 in the app; the guide adds a 700 for its bold text.
- Base size 100 % (16 px), line height 1.5 (1.3 for titles). Sentence case in the app; the
  signed-out pages' side panel and main button use capitals as part of their look.

## 3. Colour

Tokens are set on `:root` in `global.css`; the signed-out pages change some of them on `.public`.
Text needs 4.5:1 against its background (WCAG 2.2, 1.4.3). `frontend/src/styles/contrast.test.ts`
checks every pair below from the stylesheet itself; a new pair goes there too.

| Text | On | Contrast | Used for |
|---|---|---|---|
| `--text` #333847 | `--surface` #ffffff | 11.7:1 | body text |
| `--text` | `--page-bg` #f3f5f9 | 10.7:1 | text on the page background |
| `--text-2` #5a627d | `--surface` | 6.0:1 | secondary text |
| `--muted` #687089 | `--surface` / `--page-bg` | 4.9:1 / 4.5:1 | hints, dates |
| `--primary` #1977c2 | `--surface` | 4.7:1 | links and blue text inside sections |
| `--primary-hover` #135991 | `--page-bg` | 6.7:1 | links on the grey page background (see below) |
| `--primary-text` #ffffff | `--primary` | 4.7:1 | main buttons |
| `--ok` / `--warn` / `--danger` / `--info` | their `-soft` colour | 5.5 / 6.7 / 7.4 / 5.9:1 | badges and notices |
| `--panel-text` / `--panel-muted` / `--panel-current` | `--panel-bg` #e6edf7 | 12.2 / 6.3 / 9.2:1 | a project's panel |
| `--nav-text` / `--nav-muted` | `--nav-bg` #0b4fb3 | 7.5 / 5.3:1 | the side menu |

**Links on the grey page background.** `--primary` reaches only 4.3:1 on `--page-bg`. Blue text
that sits on the page itself, outside any white section (the back link, a not-found page's link,
the dashboards' **How these are counted**), uses `--primary-hover` (D-208).

**Signed-out pages** (`.public`):

| Text | On | Contrast |
|---|---|---|
| `--text` #2a2622 | `--bg` #f1ede6 | 12.9:1 |
| `--muted` #6e665c | `--surface` #faf8f4, `--bg`, the side panel #ece7de | 5.3 / 4.8 / 4.6:1 |
| `--primary` #36707f | `--surface`, `--bg`, the side panel | 5.2 / 4.8 / 4.5:1 |
| white | `--primary` (buttons) | 5.5:1 |
| `--danger` #a9433b | `--danger-soft` #f6e2dd (an error) | 4.7:1 |

Icon colours (`--icon-*`, D-141) are 4.2:1 or more on white: icons are decorative, and each one
sits beside its text.

## 4. Space, size and layout

- Spacing steps (D-150): `--space-1` to `--space-6` = 4, 8, 12, 16, 20, 24 px. The page gutter is
  16 px; a section's inner space 16 px, 12 px on a phone.
- Every title bar has one height (D-158): 32 px controls, 6 px above and below.
- Top bar 56 px; side menu 224 px; a project's panel 224 px.
- Corners: `--radius` 6 px, `--radius-sm` 4 px (12 and 8 px on the signed-out pages). Lines, not
  shadows; `--shadow-lg` only on windows and menus.
- The content runs to the right edge on a wide screen: no empty strip (D-186).

**Breakpoints.** 900 px and less: one column; the side menu folds behind **Menu**. 640 px and
less (phones): a title bar's buttons take the whole width, filters sit two to a row, sections get
12 px of inner space, table cells do not wrap, the step bar shortens. Screens are checked at
360, 390, 768, 1280 and 1920 px (`VISUAL_QA.md`).

## 5. Focus and keyboard

- Everything that can be clicked can be reached with Tab, in reading order.
- Focus ring: a 2 px solid `--primary` outline, 2 px out, on links, buttons, fields, `summary` and
  any box made a Tab stop (`[tabindex="0"]`). Text fields show `--focus-ring` (a soft 3 px ring)
  instead; the side menu's links show a white outline.
- Windows (`Modal`) use the browser's `<dialog>`: the focus stays inside, Esc closes, and the
  focus goes back to what opened it.
- When an action removes or replaces the button that had the focus, the focus moves to a sensible
  place, never to the page itself (D-208: after **Swap** on New task, Participant A).

## 6. Icons

Phosphor Icons (MIT), generated as path data by `frontend/scripts/gen-icons.mjs`: only the icons
in use (61), so the first screen stays small. `frontend/src/components/Icon.test.ts` fails when an
icon is no longer used. Drawn two-tone in the colour of their meaning (D-141). Icons are hidden
from screen readers; every control keeps its text, so its name is its words.

## 7. Parts (`frontend/src/components/`)

| Part | Rule |
|---|---|
| `Button` | `primary` for the main action of an area (one per area), `secondary` for the rest, `danger` for deleting and rejecting. An icon is optional; the text is not. |
| `TextField`, `Select` | Label above, `*` when required, a hint below tied to the field (`aria-describedby`). The field's border is `--muted` (4.9:1 on white; 3:1 is the least for the edge of a control, WCAG 1.4.11), darker on hover, blue with a ring on focus. A disabled button says why, in text tied to it. |
| `DataTable` | Every table (a lint rule checks). The header row is grey. On a narrow screen the table scrolls sideways inside its frame, never the page (D-157, D-186); while it scrolls, the frame is a Tab stop named "*table*, scrolls sideways" (`useScrollsSideways`, D-208). |
| `StatusBadge` | One colour per status, the same on every page. |
| `Stepper` | A task's steps. Screen readers get them as one sentence (its label), not as colours. |
| `Modal`, `ConfirmDialog` | Sizes: normal, `medium` (a small table), `wide` (a large view). A confirm names what will happen. |
| `Notice` | Success, information, warning, error. An error is announced at once (`role="alert"`), a success politely (`role="status"`). |
| `LoadingState`, `EmptyState`, `ErrorState` | Loading is announced politely; an error gives the server's reference and **Try again**. When the state is the whole page it is the page's h1 (`level="h1"`). |
| `PageHeader`, `BackLink` | One h1 per page, the back link above it. |
| `Pagination` | Under a long table. |
| Charts (`components/charts`) | Drawn at the panel's own width; **Show as a table** gives the numbers to screen readers and for copying. |

## 8. Pages and data

- Real data only. A figure that failed to load must show an error, never a zero.
- An object outside the caller's projects answers 404 and shows **Not found** (CLAUDE.md rule 1).
- Every page names itself in the browser tab: "*Page* · Conversation Collection".
- Printing leaves out the menus; long tables print all their rows.
- `prefers-reduced-motion`: no animation or transition at all.

## 9. Before a screen is done

1. Tokens only. A new colour pair goes into `contrast.test.ts` first.
2. One h1; titles in order; every table through `DataTable`.
3. Check it at 360 px and 1920 px (`frontend/journeys/layout.spec.ts` runs every main page at
   360, 390 and 1920 px), and with the keyboard alone.
4. Run axe in a real browser (`ACCESSIBILITY_AUDIT.md` says how); jsdom cannot measure colour.
5. The first screen has a size limit (`frontend/scripts/check-bundle.mjs`): 136 KB compressed
   since D-208, when it held 135.0 KB. Growth needs a trim or a decision, not a quiet raise.
6. No new font, icon set or component library without a decision row.
