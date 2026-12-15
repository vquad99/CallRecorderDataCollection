// The guide's own Markdown reader (D-197): every construct docs/USER_GUIDE.md uses becomes React
// elements, links go only to safe addresses, raw HTML stays text, screenshots come from
// frontend/public/guide/ only, and a mermaid chain is drawn as steps (else shown as code).
// Requirements: SEC-007, SEC-013, FND-021
import { render, screen, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { Markdown, parseFlow, parseMarkdown, slugify } from "./markdown";

const show = (source: string, idPrefix?: string) =>
  render(
    idPrefix === undefined ? (
      <Markdown source={source} />
    ) : (
      <Markdown source={source} idPrefix={idPrefix} />
    ),
  ).container;

describe("headings and paragraphs", () => {
  it("gives headings GitHub's ids, unique, with the page's prefix", () => {
    show("# Title\n\n## 7a. Moderator: phone calls\n\n### Users\n\n#### Users\n", "guide-");
    // The page's own title is its only h1.
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(screen.getByRole("heading", { level: 2, name: "Title" })).toHaveAttribute(
      "id",
      "guide-title",
    );
    expect(
      screen.getByRole("heading", { level: 2, name: "7a. Moderator: phone calls" }),
    ).toHaveAttribute("id", "guide-7a-moderator-phone-calls");
    expect(screen.getByRole("heading", { level: 3, name: "Users" })).toHaveAttribute(
      "id",
      "guide-users",
    );
    expect(screen.getByRole("heading", { level: 4, name: "Users" })).toHaveAttribute(
      "id",
      "guide-users-1",
    );
    expect(slugify("Settings, System status, Audit log")).toBe("settings-system-status-audit-log");
  });

  it("joins a paragraph's lines and keeps paragraphs apart", () => {
    const page = show("One line\nand the next.\n\nA second paragraph.");
    const paragraphs = page.querySelectorAll("p");
    expect([...paragraphs].map((p) => p.textContent)).toEqual([
      "One line and the next.",
      "A second paragraph.",
    ]);
  });

  it("reads bold, italic and code, also across lines, and leaves a lone star alone", () => {
    const page = show(
      "**Enter your full\nemail address.** and *this* and `a **b**` and marked * here, and 3 * 4.",
    );
    expect(page.querySelector("strong")).toHaveTextContent("Enter your full email address.");
    expect(page.querySelector("em")).toHaveTextContent("this");
    expect(page.querySelector("code")).toHaveTextContent("a **b**");
    expect(page.querySelector("p")).toHaveTextContent(
      "Enter your full email address. and this and a **b** and marked * here, and 3 * 4.",
    );
  });

  it("shows raw HTML as its letters, never as elements", () => {
    const page = show('<script>alert(1)</script> and <img src=x onerror="alert(1)"> and <b>no</b>');
    expect(page.querySelector("script, img, b")).toBeNull();
    expect(page.querySelector("p")).toHaveTextContent(
      '<script>alert(1)</script> and <img src=x onerror="alert(1)"> and <b>no</b>',
    );
  });
});

describe("links", () => {
  it("opens web addresses in a new tab, keeps mailto and anchors, and finds bare addresses", () => {
    show(
      "[Site](https://dubdesk.live/x) · [Mail](mailto:help@example.org) · [Up](#3-how) · " +
        "sign in at **https://dubdesk.live**. Or <https://example.org/a_(b)>.",
      "guide-",
    );
    const site = screen.getByRole("link", { name: /^Site/ });
    expect(site).toHaveAttribute("href", "https://dubdesk.live/x");
    expect(site).toHaveAttribute("target", "_blank");
    expect(site).toHaveAttribute("rel", "noopener noreferrer");
    const mail = screen.getByRole("link", { name: "Mail" });
    expect(mail).toHaveAttribute("href", "mailto:help@example.org");
    expect(mail).not.toHaveAttribute("target");
    expect(screen.getByRole("link", { name: "Up" })).toHaveAttribute("href", "#guide-3-how");
    // The address stops before the stars and the full stop after it.
    const bare = screen.getByRole("link", { name: /^https:\/\/dubdesk\.live\b/ });
    expect(bare).toHaveAttribute("href", "https://dubdesk.live");
    expect(bare.closest("strong")).not.toBeNull();
    expect(screen.getByRole("link", { name: /^https:\/\/example\.org/ })).toHaveAttribute(
      "href",
      "https://example.org/a_(b)",
    );
  });

  it("does not link to javascript:, data: or other addresses: the words show as text", () => {
    const page = show(
      "[Click](javascript:alert(1)) [Data](data:text/html,x) [Page](../docs/x.md) [Net](//evil.org)",
    );
    expect(screen.queryByRole("link")).toBeNull();
    expect(page.querySelector("a")).toBeNull();
    expect(page).toHaveTextContent("Click Data Page Net");
    expect(page.innerHTML).not.toContain("javascript:");
  });
});

describe("lists", () => {
  it("reads nested lists, items of several lines and numbered lists that start later", () => {
    const page = show(
      [
        "- **Speakers**",
        "  - **Youngest speaker age** and **Oldest",
        "    speaker age** (20 and 60).",
        "  - Each pair once.",
        "- Second item",
        "on a lazy line.",
        "",
        "3. Third",
        "   - Pass",
        "",
        "   Reject asks for a reason.",
        "4. Fourth",
      ].join("\n"),
    );
    const outer = page.querySelector("ul");
    const items = outer?.querySelectorAll(":scope > li") ?? [];
    expect(items).toHaveLength(2);
    const nested = items[0]?.querySelector("ul");
    expect(nested?.querySelectorAll("li")).toHaveLength(2);
    const bold = [...(nested?.querySelector("li")?.querySelectorAll("strong") ?? [])];
    expect(bold.map((b) => b.textContent)).toEqual(["Youngest speaker age", "Oldest speaker age"]);
    expect(items[1]).toHaveTextContent("Second item on a lazy line.");
    const ordered = page.querySelector("ol");
    expect(ordered).toHaveAttribute("start", "3");
    expect(ordered?.querySelectorAll(":scope > li")).toHaveLength(2);
    // A blank line inside an item: its paragraphs are paragraphs.
    expect(ordered?.querySelector("li > p:last-child")).toHaveTextContent(
      "Reject asks for a reason.",
    );
  });
});

describe("tables, rules, code and quotes", () => {
  it("reads a pipe table with its header, alignment and inline text", () => {
    show(
      [
        "| Step | Who | What |",
        "|---|:---:|--:|",
        "| 1 | **Project Admin** | Creates `T000045` |",
        "| 2 | a \\| b | short row |",
      ].join("\n"),
    );
    const table = screen.getByRole("table");
    const headers = within(table).getAllByRole("columnheader");
    expect(headers.map((h) => h.textContent)).toEqual(["Step", "Who", "What"]);
    expect(headers[1]).toHaveClass("md__center");
    expect(headers[2]).toHaveClass("md__right");
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1] as HTMLElement).getByText("Project Admin").tagName).toBe("STRONG");
    expect(within(rows[1] as HTMLElement).getByText("T000045").tagName).toBe("CODE");
    expect(within(rows[2] as HTMLElement).getAllByRole("cell")[1]).toHaveTextContent("a | b");
  });

  it("draws a rule, keeps a code block as it is and reads a quote", () => {
    const page = show(
      "Above\n\n---\n\n```\nemail,display_name,roles\n**not bold**\n```\n\n> Quoted **words**",
    );
    expect(page.querySelector("hr")).not.toBeNull();
    expect(page.querySelector("pre code")?.textContent).toBe(
      "email,display_name,roles\n**not bold**",
    );
    expect(page.querySelector("pre strong")).toBeNull();
    expect(page.querySelector("blockquote strong")).toHaveTextContent("words");
  });

  it("makes a table or an example that scrolls sideways a Tab stop, and only then", () => {
    // UI audit 2026-12-15 (axe scrollable-region-focusable): on a phone the keyboard could not
    // scroll a wide table or example. jsdom draws nothing and has no ResizeObserver, so the
    // widths are given, and the observer reports each box once at the start, as a browser does.
    vi.stubGlobal(
      "ResizeObserver",
      class {
        report: () => void;
        constructor(report: () => void) {
          this.report = report;
        }
        observe() {
          this.report();
        }
        disconnect() {
          this.report = () => undefined;
        }
      },
    );
    try {
      const text = "| Step | Who |\n|---|---|\n| 1 | Admin |\n\n```\nemail,display_name,roles\n```";
      show(text);
      expect(screen.queryByRole("group")).toBeNull(); // they fit: no extra Tab stop
      vi.spyOn(Element.prototype, "scrollWidth", "get").mockReturnValue(900);
      vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(320);
      show(text);
      const table = screen.getByRole("group", { name: "Table, scrolls sideways" });
      expect(table).toHaveAttribute("tabindex", "0");
      expect(table).toContainElement(screen.getAllByRole("table").at(-1) ?? null);
      const example = screen.getByRole("group", { name: "Example, scrolls sideways" });
      expect(example.tagName).toBe("PRE");
      expect(example).toHaveAttribute("tabindex", "0");
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe("screenshots", () => {
  it("shows a picture from frontend/public/ at the site's root, as a figure with its words", () => {
    show("![The sign-in page](../frontend/public/guide/sign-in.png)");
    const image = screen.getByRole("img", { name: "The sign-in page" });
    expect(image).toHaveAttribute("src", "/guide/sign-in.png");
    expect(image).toHaveAttribute("loading", "lazy");
    expect(image.closest("figure")?.querySelector("figcaption")).toHaveTextContent(
      "The sign-in page",
    );
  });

  it("shows only the words of a picture from anywhere else", () => {
    const page = show(
      "![Remote](https://example.org/a.png)\n\n![Up](../frontend/public/../secret.png)\n\n" +
        "Inline ![Other](/guide/x.png) here.",
    );
    expect(page.querySelector("img")).toBeNull();
    expect(page).toHaveTextContent("Remote");
    expect(page).toHaveTextContent("Inline Other here.");
  });
});

describe("mermaid flowcharts", () => {
  it("draws a chain over several lines as numbered steps, with the words on the arrows", () => {
    show(
      [
        "```mermaid",
        "flowchart LR",
        "  A[Draft] --> B[Assigned] -->|Start session| C[In progress]",
        '  C --> D["SQC check (only if picked)"]',
        "```",
      ].join("\n"),
    );
    const steps = within(screen.getByRole("list", { name: "Steps in order" })).getAllByRole(
      "listitem",
    );
    expect(steps.map((s) => s.textContent)).toEqual([
      "Draft",
      "→Assigned",
      "Start session→In progress",
      "→SQC check (only if picked)",
    ]);
    expect(parseFlow("graph TD\nX --> Y")).toEqual([
      { label: "X", edge: "" },
      { label: "Y", edge: "" },
    ]);
  });

  it("shows any other diagram as code", () => {
    const branch = "flowchart LR\n  A[Draft] --> B[Assigned]\n  A --> C[Cancelled]";
    const page = show(
      `\`\`\`mermaid\n${branch}\n\`\`\`\n\n\`\`\`mermaid\nsequenceDiagram\n  A->>B: hi\n\`\`\``,
    );
    expect(screen.queryByRole("list")).toBeNull();
    const code = page.querySelectorAll("pre code");
    expect(code).toHaveLength(2);
    expect(code[0]?.textContent).toBe(branch);
    expect(parseFlow("flowchart LR\n  A --> B\n  B --> A")).toBeNull();
    expect(parseFlow("flowchart LR\n  A --> B\n  C --> D")).toBeNull();
  });
});

describe("the real guide", () => {
  const guide = readFileSync("../docs/USER_GUIDE.md", "utf8");

  it("renders with no Markdown left in the text", () => {
    const page = show(guide);
    const text = page.textContent ?? "";
    expect(text).not.toContain("**");
    expect(text).not.toContain("|---");
    expect(text).not.toContain("```");
    expect(text).not.toMatch(/\]\(/);
    const sections = guide.match(/^## /gm)?.length ?? 0;
    expect(sections).toBeGreaterThan(10);
    expect(page.querySelectorAll("h2")).toHaveLength(sections + 1); // and the # title
    // The diagram at the start of section 3 is drawn as steps.
    const steps = page.querySelectorAll('ol[aria-label="Steps in order"] > li');
    expect([...steps].map((s) => s.textContent?.replace(/^.*→/, ""))).toEqual([
      "Draft",
      "Assigned",
      "In progress",
      "Recorded",
      "Audio QC",
      "SQC check (only if picked)",
      "Approved",
    ]);
  });

  it("gives every heading its own id", () => {
    const ids = parseMarkdown(guide).flatMap((b) => (b.kind === "heading" ? [b.id] : []));
    expect(new Set(ids).size).toBe(ids.length);
  });
});
