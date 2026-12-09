// Which roles see which part of the in-app guide (D-197): every `##` heading of docs/USER_GUIDE.md
// is given to its roles on purpose (a new one fails here, by name), a `###` without a line of its
// own goes with its `##`, and who may open which role's guide.
// Requirements: ROLE-011, FND-021
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { parseMarkdown } from "./markdown";
import {
  defaultGuideRole,
  guideRolesFor,
  roleLabel,
  SECTION_ROLES,
  sectionKey,
  splitGuide,
  unmappedSections,
  viewGuide,
} from "./sections";

const guide = splitGuide(parseMarkdown(readFileSync("../docs/USER_GUIDE.md", "utf8")));

describe("the guide's sections and their roles", () => {
  it("names every ## heading of docs/USER_GUIDE.md in the table (add a new one to sections.ts)", () => {
    expect(unmappedSections(guide)).toEqual([]);
  });

  it("names the new heading when the guide gets a section the table does not know", () => {
    const changed = splitGuide(
      parseMarkdown("## 1. Who does what\n\nText.\n\n## 13. Something new\n\n### Its part\n"),
    );
    expect(unmappedSections(changed)).toEqual(["13. Something new"]);
  });

  it("has no line for a heading the guide no longer has", () => {
    const headings = new Set(
      guide.sections.flatMap((s) => [s, ...s.subsections].map((p) => sectionKey(p.heading.text))),
    );
    expect(Object.keys(SECTION_ROLES).filter((k) => !headings.has(k))).toEqual([]);
  });

  it("reads a heading without its number", () => {
    expect(sectionKey("7a. Moderator: phone calls")).toBe("Moderator: phone calls");
    expect(sectionKey("12. Problems and fixes")).toBe("Problems and fixes");
    expect(sectionKey("Users")).toBe("Users");
  });

  it("gives a ### without a line of its own its ## heading's roles", () => {
    const tasks = guide.sections.find((s) => sectionKey(s.heading.text) === "Project Admin: tasks");
    const downloads = tasks?.subsections.find((s) => s.heading.text === "Downloads");
    expect(Object.hasOwn(SECTION_ROLES, "Downloads")).toBe(false);
    expect(downloads?.roles).toEqual(["SUPER_ADMIN", "PROJECT_ADMIN"]);
    const qc = guide.sections.find((s) => sectionKey(s.heading.text).startsWith("QC Executive"));
    expect(qc?.subsections.find((s) => s.heading.text === "SQC: the SQC check")?.roles).toEqual([
      "SQC",
    ]);
  });

  it("shows a role its own sections, those for everyone, and a ## heading over a part it sees", () => {
    const headings = (role: Parameters<typeof viewGuide>[1]) =>
      viewGuide(guide, role, "").sections.flatMap((s) => [
        s.heading.text,
        ...s.subsections.map((sub) => `  ${sub.heading.text}`),
      ]);
    const sqc = headings("SQC");
    expect(sqc).toContain("8. QC Executive: checking a recording");
    expect(sqc).toContain("  SQC: the SQC check");
    expect(sqc).not.toContain("  Export a project");
    expect(sqc).toContain("12. Problems and fixes");
    // Only the SQC part shows under the QC heading.
    const qc = viewGuide(guide, "SQC", "").sections.find((s) => s.heading.text.startsWith("8."));
    expect(qc?.blocks).toEqual([]);
    expect(headings("PARTICIPANT")).toEqual([
      "2. Signing in",
      "  Check your camera and microphone",
      "10. Participant: the private page",
    ]);
  });
});

describe("who may open which role's guide", () => {
  it("gives admins every role, helpers the participant's page too, others their own", () => {
    const all = [
      "SUPER_ADMIN",
      "PROJECT_ADMIN",
      "MODERATOR",
      "QC_EXECUTIVE",
      "SQC",
      "CLIENT_VIEWER",
      "PARTICIPANT",
    ];
    expect(guideRolesFor(["SUPER_ADMIN"])).toEqual(all);
    expect(guideRolesFor(["PROJECT_ADMIN"])).toEqual(all);
    expect(guideRolesFor(["MODERATOR"])).toEqual(["MODERATOR", "PARTICIPANT"]);
    expect(guideRolesFor(["QC_EXECUTIVE", "SQC"])).toEqual(["QC_EXECUTIVE", "SQC", "PARTICIPANT"]);
    expect(guideRolesFor(["CLIENT_VIEWER"])).toEqual(["CLIENT_VIEWER"]);
    expect(defaultGuideRole(["PROJECT_ADMIN"])).toBe("PROJECT_ADMIN");
    expect(defaultGuideRole(["SQC", "MODERATOR"])).toBe("MODERATOR");
    expect(defaultGuideRole([])).toBeNull();
    expect(roleLabel("QC_EXECUTIVE")).toBe("QC Executive");
    expect(roleLabel("PARTICIPANT")).toBe("Participant");
  });
});
