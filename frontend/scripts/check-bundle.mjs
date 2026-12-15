// Bundle budget (owner's list, O11): what the first screen downloads, compressed, and the largest
// page loaded on demand. Run after `npm run build`; fails when a limit is passed, so growth needs
// a decision instead of slipping in.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

// 2026-11-10: about 109 KB (React, router, shell, sign-in, Projects). Raised to 125 KB by D-063
// for the product design (icon set of 52, icon tiles, avatars, navigation rail): about 123 KB.
// 2026-11-19: raised to 130 KB by D-141 (owner: "proper icons, not colourless"): 60 icons drawn
// two-tone in their own colours, file-type icons for every download: about 128.5 KB.
// 2026-11-22: raised to 135 KB by D-150 (owner: new side menu and section menu, denser layout):
// the shell's styles grew about 1.2 KB: about 130.0 KB.
// 2026-12-15: raised to 136 KB by D-208 (the owner's UI and accessibility audit, WCAG 2.2 AA):
// wide tables reachable by keyboard, contrast and focus fixes, about 0.2 KB, partly paid for by
// two unused icons and a dead selector; about 135.0 KB, which the hashed file names move by a
// few bytes from one build to the next.
const FIRST_SCREEN_KB = 136;
const PAGE_KB = 30; // 2026-11-10: largest page (recorder) about 6 KB

const dir = "dist/assets";
const kb = (file) => gzipSync(readFileSync(join(dir, file))).length / 1024;
const html = readFileSync("dist/index.html", "utf8");
const entry = /src="\/assets\/([^"]+\.js)"/.exec(html)?.[1];
if (!entry) throw new Error("no entry script in dist/index.html");

// Everything the entry imports statically, followed recursively.
const first = new Set();
const visit = (file) => {
  if (first.has(file)) return;
  first.add(file);
  const code = readFileSync(join(dir, file), "utf8");
  for (const m of code.matchAll(/(?:from|import)\s*"\.\/([^"]+\.js)"/g)) visit(m[1]);
};
visit(entry);

const firstKb = [...first].reduce((n, f) => n + kb(f), 0);
// Stylesheets the page itself links; a page's own stylesheet loads with that page.
const firstCss = [...html.matchAll(/href="\/assets\/([^"]+\.css)"/g)].map((m) => m[1]);
const css = firstCss.reduce((n, f) => n + kb(f), 0);
const pages = readdirSync(dir)
  .filter(
    (f) => (f.endsWith(".js") || f.endsWith(".css")) && !first.has(f) && !firstCss.includes(f),
  )
  .map((f) => [f, kb(f)])
  .sort((a, b) => b[1] - a[1]);
const [largest, largestKb] = pages[0] ?? ["none", 0];
console.log(
  `first screen ${(firstKb + css).toFixed(1)} KB compressed (${first.size} files, limit ${FIRST_SCREEN_KB} KB); ` +
    `${pages.length} pages on demand, largest ${largest} ${largestKb.toFixed(1)} KB (limit ${PAGE_KB} KB)`,
);
const problems = [];
if (firstKb + css > FIRST_SCREEN_KB) problems.push("first screen is over its limit");
if (largestKb > PAGE_KB) problems.push(`${largest} is over the page limit`);
if (problems.length) {
  console.error(problems.join("; "));
  process.exit(1);
}
