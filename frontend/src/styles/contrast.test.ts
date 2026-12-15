// The colour tokens' contrast (WCAG 2.2, 1.4.3: 4.5:1 for text): axe cannot measure colours in
// jsdom (pages.test.tsx switches that rule off), so the pairs the screens use are checked here from
// global.css itself. docs/DESIGN_SYSTEM.md lists the same pairs.
// Requirements: FND-019, FND-020
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

// Paths from frontend/, where vitest runs (as GuidePage.test.tsx reads the guide).
const css = readFileSync("src/styles/global.css", "utf8");
const sheets = [css, readFileSync("src/components/charts/charts.css", "utf8")];
const colours = (block: string): [string, string][] =>
  [...block.matchAll(/--([\w-]+):\s*(#[0-9a-f]{6})\s*;/gi)].map(([, name = "", value = ""]) => [
    name,
    value,
  ]);
const tokens = new Map(colours(/:root\s*\{([^}]*)\}/.exec(css)?.[1] ?? ""));
// The signed-out pages (D-087) have a paper palette of their own, set on `.public`; the side
// panel's background is a colour of its own rule.
const signedOut = new Map<string, string>([
  ...tokens,
  ...colours(/\n\.public\s*\{([^}]*)\}/.exec(css)?.[1] ?? ""),
  ["panel", /\n\.public__panel\s*\{[^}]*\sbackground:\s*(#[0-9a-f]{6})/i.exec(css)?.[1] ?? ""],
]);

/** A token's colour; a colour written out (#rrggbb) is itself. */
function hex(name: string, palette: Map<string, string> = tokens): string {
  const value = name.startsWith("#") ? name : palette.get(name);
  if (!value) throw new Error(`no colour token --${name}`);
  return value;
}

function luminance(colour: string): number {
  const channel = (i: number) => {
    const c = parseInt(colour.slice(1 + 2 * i, 3 + 2 * i), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(0) + 0.7152 * channel(1) + 0.0722 * channel(2);
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** The colour the rules naming this selector give it, as a token name or a colour written out
 * (the last one wins, as in the cascade), or null where none sets one. A rule may name several
 * selectors (`.a, .b {`). */
function ruleColour(selector: string): string | null {
  let found = false;
  let colour: string | null = null;
  for (const sheet of sheets.map((s) => s.replace(/\/\*[\s\S]*?\*\//g, ""))) {
    for (const [, names = "", body = ""] of sheet.matchAll(
      /(?<=^|[{}])\s*([^{}@]+?)\s*\{([^{}]*)\}/g,
    )) {
      if (!names.split(",").some((name) => name.trim() === selector)) continue;
      found = true;
      const set = /(?:^|[;\s])color:\s*(?:var\(--([\w-]+)\)|(#[0-9a-f]{6}))/i.exec(body);
      colour = set?.[1] ?? set?.[2] ?? colour;
    }
  }
  if (!found) throw new Error(`no rule ${selector}`);
  return colour;
}

describe("colour tokens reach WCAG AA contrast for text", () => {
  const pairs: [text: string, background: string][] = [
    ["text", "surface"],
    ["text", "page-bg"],
    ["text-2", "surface"],
    ["text-2", "page-bg"],
    ["muted", "surface"],
    ["muted", "page-bg"],
    ["primary", "surface"],
    ["primary-text", "primary"],
    ["ok", "ok-soft"],
    ["warn", "warn-soft"],
    ["danger", "danger-soft"],
    ["info", "info-soft"],
    ["panel-text", "panel-bg"],
    ["panel-muted", "panel-bg"],
    ["panel-current", "panel-bg"],
  ];
  it.each(pairs)("--%s on --%s", (text, background) => {
    expect(contrast(hex(text), hex(background))).toBeGreaterThanOrEqual(4.5);
  });

  // Link-like text that sits on the grey page background, outside any card (axe in a real
  // browser, UI audit 2026-12-15): the back link, a not-found or empty state's link, and the
  // dashboards' "How these are counted".
  it.each([".back-link", ".state a", ".dash-notes > summary"])(
    "%s on the page background",
    (selector) => {
      const own = ruleColour(selector) ?? ruleColour("a") ?? "text";
      expect(contrast(hex(own), hex("page-bg"))).toBeGreaterThanOrEqual(4.5);
    },
  );

  // Sign-in, password reset and the participant's link pages (axe in a real browser, UI audit
  // 2026-12-15: the grey reached 3.8:1 on the side panel, the error's red 4.4:1).
  const signedOutPairs: [text: string, background: string][] = [
    ["text", "bg"],
    ["text-2", "surface"],
    ["muted", "bg"],
    ["muted", "surface"],
    ["muted", "surface-2"],
    ["muted", "surface-hover"],
    ["muted", "panel"],
    ["primary", "bg"],
    ["primary", "surface"],
    ["primary", "panel"],
    ["primary-text", "primary"],
    ["danger", "danger-soft"],
    ["danger", "surface"],
  ];
  it.each(signedOutPairs)("signed out: --%s on --%s", (text, background) => {
    expect(contrast(hex(text, signedOut), hex(background, signedOut))).toBeGreaterThanOrEqual(4.5);
  });

  // A field's border is all that shows where to type: 3:1 for parts of a control (WCAG 1.4.11),
  // against the section round it and the field's own background (UI audit 2026-12-15).
  it("a text field's border against the section and the field", () => {
    const border = /\n\.field__input\s*\{[^}]*\sborder:\s*1px solid var\(--([\w-]+)\)/.exec(
      css,
    )?.[1];
    if (!border) throw new Error("no border on .field__input");
    for (const background of ["surface", "page-bg"]) {
      expect(contrast(hex(border), hex(background))).toBeGreaterThanOrEqual(3);
    }
    const signedOutField =
      /\n\.public \.field__input\s*\{[^}]*background-color:\s*(#[0-9a-f]{6})/i.exec(css)?.[1];
    for (const background of ["surface", "bg", signedOutField ?? "missing"]) {
      expect(contrast(hex(border, signedOut), hex(background, signedOut))).toBeGreaterThanOrEqual(
        3,
      );
    }
  });

  it("signed out: the side panel's footer on the panel", () => {
    const own = ruleColour(".public__bottom") ?? "text";
    expect(contrast(hex(own, signedOut), hex("panel", signedOut))).toBeGreaterThanOrEqual(4.5);
  });
});
