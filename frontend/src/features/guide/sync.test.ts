// The in-app guide reads frontend/public/guide/user-guide.md, a copy of docs/USER_GUIDE.md (D-197):
// the copy must be the same, byte for byte, and every screenshot the guide shows must exist.
// Requirements: FND-021, FND-028
import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { imageSource } from "./markdown";

// Tests run in frontend/.
const docs = readFileSync("../docs/USER_GUIDE.md");
const copy = readFileSync("public/guide/user-guide.md");

describe("the guide's copy for the app", () => {
  it("is the same as docs/USER_GUIDE.md", () => {
    expect(copy.equals(docs), "docs/USER_GUIDE.md changed: run npm run guide:sync").toBe(true);
  });

  it("has every screenshot it shows in frontend/public/", () => {
    const pictures = [...docs.toString("utf8").matchAll(/!\[[^\]]*\]\(\s*<?([^)\s>]+)/g)].map(
      (m) => m[1] ?? "",
    );
    const shown = pictures.flatMap((path) => {
      const src = imageSource(path);
      return src ? [src] : [];
    });
    expect(shown.filter((src) => !existsSync(`public${src}`))).toEqual([]);
    // A picture written another way would show only its words in the app.
    expect(pictures.filter((path) => imageSource(path) === null)).toEqual([]);
  });
});
