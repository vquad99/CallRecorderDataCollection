// The icon file holds only icons a page uses (D-063, D-103, D-208): each one costs the first
// screen, which has a size limit (scripts/check-bundle.mjs). An icon no page names any more is
// taken out of scripts/gen-icons.mjs and the file generated again.
// Requirements: FND-020
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { ICON_PATHS } from "./icons.generated";

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$|icons\.generated\.ts$/.test(name) ? [path] : [];
  });
}

describe("the icon file", () => {
  it("holds no icon that no page uses", () => {
    const code = sources("src")
      .map((file) => readFileSync(file, "utf8"))
      .join("\n");
    // A page names an icon in quotes (icon="trash", or a value in a list); the colour list in
    // Icon.tsx names them without quotes, so it does not count as a use.
    const unused = Object.keys(ICON_PATHS).filter(
      (name) => !new RegExp(`["'\`]${name}["'\`]`).test(code),
    );
    expect(unused).toEqual([]);
  });
});
