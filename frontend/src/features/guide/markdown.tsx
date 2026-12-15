// The in-app guide's own Markdown reader (D-197): docs/USER_GUIDE.md becomes React elements, with no
// library and never raw HTML. It reads what the guide uses: headings with ids for links (the ids
// GitHub gives), paragraphs, bold, italic, code, links (http, https, mailto and #anchors only),
// lists (nested, numbered, items of several lines), tables, rules, code blocks, quotes,
// screenshots from frontend/public/guide/, and a mermaid flowchart drawn as a row of steps.
// Anything else stays plain text: a tag in the text shows as the tag's letters.
import { useRef, type ReactNode } from "react";

import { DataTable } from "../../components/DataTable";
import { useScrollsSideways } from "../../hooks/useScrollsSideways";

export type Inline =
  | { kind: "text"; text: string }
  | { kind: "code"; text: string }
  | { kind: "strong"; children: Inline[] }
  | { kind: "em"; children: Inline[] }
  /** href null: an address the guide may not link to; the words show as text. */
  | { kind: "link"; href: string | null; external: boolean; children: Inline[] }
  /** src null: a picture from elsewhere; only its words show. */
  | { kind: "image"; alt: string; src: string | null };

export type Align = "left" | "center" | "right" | null;

/** A box of a flowchart, with the words on the arrow that leads into it ("" for the first). */
export interface FlowStep {
  label: string;
  edge: string;
}

export interface HeadingBlock {
  kind: "heading";
  level: number;
  /** Unique in the document: GitHub's anchor for the heading, after the reader's prefix. */
  id: string;
  /** The heading's words without Markdown. */
  text: string;
  content: Inline[];
}

export type Block =
  | HeadingBlock
  | { kind: "paragraph"; content: Inline[] }
  | { kind: "figure"; alt: string; src: string | null }
  | { kind: "list"; ordered: boolean; start: number; tight: boolean; items: Block[][] }
  | { kind: "table"; align: Align[]; head: Inline[][]; rows: Inline[][][] }
  | { kind: "rule" }
  | { kind: "code"; lang: string; text: string }
  | { kind: "quote"; blocks: Block[] }
  | { kind: "flow"; steps: FlowStep[] };

export interface ParseOptions {
  /** Put before every heading id and #anchor, so the guide's ids cannot clash with the page's. */
  idPrefix?: string;
}

interface Context {
  prefix: string;
  used: Map<string, number>;
}

// ---------- Blocks ----------

const HEADING = /^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$/;
const FENCE_OPEN = /^( {0,3})(`{3,}|~{3,})[ \t]*([^\s`]*)[^`]*$/;
const FENCE_CLOSE = /^ {0,3}(`{3,}|~{3,})[ \t]*$/;
const RULE = /^ {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$/;
const QUOTE = /^ {0,3}> ?/;
const LIST_ITEM = /^( {0,3})(?:([-+*])|(\d{1,9})([.)]))(?:([ \t]+)(.*))?$/;
const DELIMITER_ROW = /^ {0,3}\|?(?:[ \t]*:?-+:?[ \t]*\|)*[ \t]*:?-+:?[ \t]*\|?[ \t]*$/;

const isBlank = (line: string) => line.trim() === "";
const indentOf = (line: string) => line.length - line.trimStart().length;

/** The guide as blocks. Heading ids are unique across the whole text, whatever is shown later. */
export function parseMarkdown(source: string, options: ParseOptions = {}): Block[] {
  const lines = source.replace(/\r\n?/g, "\n").replace(/\t/g, "    ").split("\n");
  return parseBlocks(lines, { prefix: options.idPrefix ?? "", used: new Map() });
}

function parseBlocks(lines: string[], ctx: Context): Block[] {
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i] ?? "";
    if (isBlank(line)) {
      i++;
      continue;
    }
    const fence = FENCE_OPEN.exec(line);
    if (fence) {
      const [, indent = "", marks = "```", lang = ""] = fence;
      const body: string[] = [];
      i++;
      while (i < lines.length) {
        const inner = lines[i] ?? "";
        i++;
        const close = FENCE_CLOSE.exec(inner)?.[1] ?? "";
        if (close[0] === marks[0] && close.length >= marks.length) break;
        body.push(inner.slice(Math.min(indent.length, indentOf(inner))));
      }
      blocks.push(codeBlock(lang.toLowerCase(), body.join("\n")));
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      blocks.push(makeHeading(heading[1]?.length ?? 1, heading[2] ?? "", ctx));
      i++;
      continue;
    }
    if (RULE.test(line)) {
      blocks.push({ kind: "rule" });
      i++;
      continue;
    }
    if (QUOTE.test(line)) {
      const body: string[] = [];
      while (i < lines.length && QUOTE.test(lines[i] ?? "")) {
        body.push((lines[i] ?? "").replace(QUOTE, ""));
        i++;
      }
      blocks.push({ kind: "quote", blocks: parseBlocks(body, ctx) });
      continue;
    }
    if (isTableStart(lines, i)) {
      const { block, next } = parseTable(lines, i, ctx);
      blocks.push(block);
      i = next;
      continue;
    }
    if (listMarker(line)) {
      const { block, next } = parseList(lines, i, ctx);
      blocks.push(block);
      i = next;
      continue;
    }
    // A paragraph: its lines joined into one.
    const words = [line.trim()];
    i++;
    while (i < lines.length && !isBlank(lines[i] ?? "") && !interrupts(lines, i)) {
      words.push((lines[i] ?? "").trim());
      i++;
    }
    blocks.push(paragraph(words.join(" "), ctx));
  }
  return blocks;
}

/** Whether the line starts a block that ends the paragraph above it (CommonMark's rules). */
function interrupts(lines: string[], i: number): boolean {
  const line = lines[i] ?? "";
  if (HEADING.test(line) || FENCE_OPEN.test(line) || RULE.test(line) || QUOTE.test(line)) {
    return true;
  }
  const item = listMarker(line);
  if (item && item.content.trim() !== "" && (!item.ordered || item.start === 1)) return true;
  return isTableStart(lines, i);
}

function codeBlock(lang: string, text: string): Block {
  if (lang === "mermaid") {
    const steps = parseFlow(text);
    if (steps) return { kind: "flow", steps };
  }
  return { kind: "code", lang, text };
}

function makeHeading(level: number, raw: string, ctx: Context): HeadingBlock {
  const content = parseInline(raw.trim(), ctx, false);
  const text = plainText(content);
  const base = slugify(text) || "section";
  const seen = ctx.used.get(base) ?? 0;
  ctx.used.set(base, seen + 1);
  return {
    kind: "heading",
    level,
    id: ctx.prefix + (seen ? `${base}-${seen}` : base),
    text,
    content,
  };
}

function paragraph(text: string, ctx: Context): Block {
  const content = parseInline(text, ctx, false);
  const only = content.length === 1 ? content[0] : undefined;
  if (only?.kind === "image") return { kind: "figure", alt: only.alt, src: only.src };
  return { kind: "paragraph", content };
}

/** GitHub's anchor for a heading: lower case, punctuation dropped, each space a hyphen. */
export function slugify(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}\s_-]/gu, "")
    .replace(/\s/g, "-");
}

// ---------- Lists ----------

interface Marker {
  ordered: boolean;
  /** The bullet (- + *) or the number's delimiter (. or )): a list keeps one. */
  symbol: string;
  start: number;
  /** Where the item's text starts: its other lines are indented this far. */
  width: number;
  content: string;
}

function listMarker(line: string): Marker | null {
  const m = LIST_ITEM.exec(line);
  if (!m || RULE.test(line)) return null;
  const indent = m[1]?.length ?? 0;
  const ordered = m[2] === undefined;
  const markerLength = ordered ? (m[3]?.length ?? 1) + 1 : 1;
  const spaces = m[5]?.length ?? 0;
  const content = m[6] ?? "";
  // Five spaces or more after the marker: the text starts after one (CommonMark).
  const gap = content === "" || spaces > 4 ? 1 : spaces;
  return {
    ordered,
    symbol: (ordered ? m[4] : m[2]) ?? "-",
    start: ordered ? Number(m[3]) : 1,
    width: indent + markerLength + gap,
    content: spaces > 4 ? " ".repeat(spaces - 1) + content : content,
  };
}

function parseList(lines: string[], from: number, ctx: Context): { block: Block; next: number } {
  const first = listMarker(lines[from] ?? "");
  const items: Block[][] = [];
  let loose = false;
  let i = from;
  while (i < lines.length && first) {
    const marker = listMarker(lines[i] ?? "");
    if (!marker || marker.ordered !== first.ordered || marker.symbol !== first.symbol) break;
    const body = [marker.content];
    let blanks = 0;
    let j = i + 1;
    while (j < lines.length) {
      const line = lines[j] ?? "";
      if (isBlank(line)) {
        blanks++;
        body.push("");
      } else if (indentOf(line) >= marker.width) {
        blanks = 0;
        body.push(line.slice(marker.width));
      } else if (blanks > 0 || interrupts(lines, j) || listMarker(line)) {
        break;
      } else {
        body.push(line.trim()); // a lazy continuation of the item's paragraph
      }
      j++;
    }
    // Blank lines at the end of an item lie between items.
    while (body.length > 0 && body[body.length - 1] === "") body.pop();
    if (body.includes("")) loose = true;
    items.push(parseBlocks(body, ctx));
    i = j;
    const next = listMarker(lines[i] ?? "");
    if (blanks > 0 && next && next.ordered === first.ordered && next.symbol === first.symbol) {
      loose = true;
    }
  }
  return {
    block: {
      kind: "list",
      ordered: first?.ordered ?? false,
      start: first?.start ?? 1,
      tight: !loose,
      items,
    },
    next: Math.max(i, from + 1),
  };
}

// ---------- Tables ----------

function splitRow(line: string): string[] {
  let row = line.trim();
  if (row.startsWith("|")) row = row.slice(1);
  if (row.endsWith("|") && !row.endsWith("\\|")) row = row.slice(0, -1);
  const cells: string[] = [];
  let cell = "";
  for (let i = 0; i < row.length; i++) {
    const c = row[i];
    if (c === "\\" && row[i + 1] === "|") {
      cell += "\\|";
      i++;
    } else if (c === "|") {
      cells.push(cell.trim());
      cell = "";
    } else {
      cell += c;
    }
  }
  cells.push(cell.trim());
  return cells;
}

function isTableStart(lines: string[], i: number): boolean {
  const head = lines[i];
  const delimiter = lines[i + 1];
  if (head === undefined || delimiter === undefined) return false;
  if (!head.includes("|") || !delimiter.includes("|") || !DELIMITER_ROW.test(delimiter)) {
    return false;
  }
  return splitRow(head).length === splitRow(delimiter).length;
}

function parseTable(lines: string[], from: number, ctx: Context): { block: Block; next: number } {
  const head = splitRow(lines[from] ?? "");
  const align = splitRow(lines[from + 1] ?? "").map((cell): Align => {
    const left = cell.startsWith(":");
    const right = cell.endsWith(":");
    return left && right ? "center" : right ? "right" : left ? "left" : null;
  });
  const rows: Inline[][][] = [];
  let i = from + 2;
  while (i < lines.length && !isBlank(lines[i] ?? "") && (lines[i] ?? "").includes("|")) {
    const cells = splitRow(lines[i] ?? "");
    rows.push(head.map((_, k) => parseInline(cells[k] ?? "", ctx, false)));
    i++;
  }
  return {
    block: { kind: "table", align, head: head.map((c) => parseInline(c, ctx, false)), rows },
    next: i,
  };
}

// ---------- Flowchart ----------

const FLOW_HEAD = /^(?:flowchart|graph)\s+(?:LR|RL|TD|TB|BT)\s*;?$/i;
const FLOW_NODE =
  /^([A-Za-z0-9_]+)(?:\s*\[\s*"([^"]*)"\s*\]|\s*\[([^[\]"]*)\]|\s*\(\s*"([^"]*)"\s*\)|\s*\(([^()"]*)\)|\s*\{\s*"([^"]*)"\s*\}|\s*\{([^{}"]*)\})?/;
const FLOW_ARROW = /^-->\s*(?:\|([^|]*)\|)?\s*/;

/** The steps of a mermaid flowchart that is one chain (A --> B --> C, over one or more lines, with
 * words on an arrow as -->|words|); null for any other diagram, which then shows as code. */
export function parseFlow(source: string): FlowStep[] | null {
  const lines = source
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l !== "" && !l.startsWith("%%"));
  if (!FLOW_HEAD.test(lines.shift() ?? "")) return null;
  // Every box by its id, with the words of the first place that gives them (null: none yet).
  const labels = new Map<string, string | null>();
  const edges: { from: string; to: string; label: string }[] = [];
  const takeNode = (text: string): { id: string; rest: string } | null => {
    const m = FLOW_NODE.exec(text);
    if (!m?.[1]) return null;
    const label =
      m
        .slice(2)
        .find((g) => g !== undefined)
        ?.trim() || null;
    if (!labels.get(m[1])) labels.set(m[1], label);
    return { id: m[1], rest: text.slice(m[0].length).trim() };
  };
  for (const line of lines) {
    let node = takeNode(line.replace(/;$/, "").trim());
    if (!node) return null;
    while (node.rest !== "") {
      const arrow = FLOW_ARROW.exec(node.rest);
      if (!arrow) return null;
      const next = takeNode(node.rest.slice(arrow[0].length));
      if (!next) return null;
      edges.push({ from: node.id, to: next.id, label: (arrow[1] ?? "").trim() });
      node = next;
    }
  }
  // One chain: each box has at most one arrow out and one in, and the walk from the first box
  // reaches every box once.
  const out = new Map<string, { to: string; label: string }>();
  const into = new Set<string>();
  for (const e of edges) {
    if (out.has(e.from) || into.has(e.to)) return null;
    out.set(e.from, { to: e.to, label: e.label });
    into.add(e.to);
  }
  const starts = [...labels.keys()].filter((id) => !into.has(id));
  if (edges.length === 0 || starts.length !== 1 || !starts[0]) return null;
  const steps: FlowStep[] = [{ label: labels.get(starts[0]) ?? starts[0], edge: "" }];
  for (let at = out.get(starts[0]); at; at = out.get(at.to)) {
    steps.push({ label: labels.get(at.to) ?? at.to, edge: at.label });
    if (steps.length > labels.size) return null;
  }
  return steps.length === labels.size ? steps : null;
}

// ---------- Inline text ----------

const PUNCTUATION = /^[!-/:-@[-`{-~]$/;

function runLength(text: string, at: number, char: string): number {
  let n = 0;
  while (text[at + n] === char) n++;
  return n;
}

/** Where a code span opened by `run` backticks before `from` closes, or -1. */
function codeClose(text: string, from: number, run: number): number {
  for (let i = from; i < text.length;) {
    if (text[i] === "`") {
      const n = runLength(text, i, "`");
      if (n === run) return i;
      i += n;
    } else {
      i++;
    }
  }
  return -1;
}

function codeText(raw: string): string {
  const text = raw.replace(/\n/g, " ");
  return text.length > 2 && text.startsWith(" ") && text.endsWith(" ") && text.trim() !== ""
    ? text.slice(1, -1)
    : text;
}

/** Where the address is allowed to go: http and https (a new tab), mailto, and #anchors. */
function linkTarget(url: string, ctx: Context): { href: string | null; external: boolean } {
  const u = url.trim();
  if (/^#[^\s#]+$/.test(u)) return { href: `#${ctx.prefix}${u.slice(1)}`, external: false };
  if (/^https?:\/\/[^\s/?#]+[^\s]*$/i.test(u)) return { href: u, external: true };
  if (/^mailto:[^\s]+$/i.test(u)) return { href: u, external: false };
  return { href: null, external: false };
}

/** A screenshot in the guide is written as ../frontend/public/guide/<name>.png, so GitHub shows it
 * too; the site serves frontend/public/ at its root. Any other picture is not shown. */
export function imageSource(path: string): string | null {
  const m = /^\.\.\/frontend\/public\/([\w-]+(?:\/[\w.-]+)*\.(?:png|jpe?g|gif|webp|svg))$/i.exec(
    path.trim(),
  );
  return m?.[1] && !m[1].includes("..") ? `/${m[1]}` : null;
}

/** A bare address ends before the punctuation that follows it (GitHub's rule). */
function trimUrl(url: string): string {
  let end = url.length;
  for (;;) {
    const last = url[end - 1] ?? "";
    if (/[?!.,:;*_~'"]/.test(last)) {
      end--;
    } else if (last === ")") {
      const part = url.slice(0, end);
      if ((part.match(/\)/g) ?? []).length <= (part.match(/\(/g) ?? []).length) break;
      end--;
    } else {
      break;
    }
  }
  return url.slice(0, end);
}

/** [text](address) or ![words](address) starting at the "[". */
function linkAt(text: string, at: number): { label: string; url: string; end: number } | null {
  let depth = 0;
  let close = -1;
  for (let i = at; i < text.length; i++) {
    const c = text[i];
    if (c === "\\") {
      i++;
    } else if (c === "`") {
      const n = runLength(text, i, "`");
      const end = codeClose(text, i + n, n);
      i = end < 0 ? i + n - 1 : end + n - 1;
    } else if (c === "[") {
      depth++;
    } else if (c === "]" && --depth === 0) {
      close = i;
      break;
    }
  }
  if (close < 0 || text[close + 1] !== "(") return null;
  const m = /^\(\s*(?:<([^<>\n]*)>|((?:[^\s()\\]|\\.|\([^\s()]*\))*))(?:\s+"[^"]*")?\s*\)/.exec(
    text.slice(close + 1),
  );
  if (!m) return null;
  return {
    label: text.slice(at + 1, close),
    url: m[1] ?? m[2] ?? "",
    end: close + 1 + m[0].length,
  };
}

/** **bold**, *italic* or ***both*** starting at `at`, with its closing stars. */
function emphasisAt(
  text: string,
  at: number,
  ctx: Context,
  inLink: boolean,
): { node: Inline; end: number } | null {
  const run = runLength(text, at, "*");
  const after = text[at + run];
  if (run > 3 || after === undefined || /\s/.test(after)) return null;
  for (let i = at + run; i < text.length;) {
    const c = text[i];
    if (c === "\\") {
      i += 2;
    } else if (c === "`") {
      const n = runLength(text, i, "`");
      const end = codeClose(text, i + n, n);
      i = end < 0 ? i + n : end + n;
    } else if (c === "*") {
      const n = runLength(text, i, "*");
      if (n === run && i > at + run && !/\s/.test(text[i - 1] ?? " ")) {
        const children = parseInline(text.slice(at + run, i), ctx, inLink);
        const node: Inline =
          run === 1
            ? { kind: "em", children }
            : run === 2
              ? { kind: "strong", children }
              : { kind: "strong", children: [{ kind: "em", children }] };
        return { node, end: i + n };
      }
      i += n;
    } else {
      i++;
    }
  }
  return null;
}

function parseInline(text: string, ctx: Context, inLink: boolean): Inline[] {
  const out: Inline[] = [];
  let plain = "";
  const push = (node: Inline) => {
    if (plain) out.push({ kind: "text", text: plain });
    plain = "";
    out.push(node);
  };
  let i = 0;
  while (i < text.length) {
    const c = text[i] ?? "";
    if (c === "\\" && PUNCTUATION.test(text[i + 1] ?? "")) {
      plain += text[i + 1];
      i += 2;
      continue;
    }
    if (c === "`") {
      const n = runLength(text, i, "`");
      const end = codeClose(text, i + n, n);
      if (end >= 0) {
        push({ kind: "code", text: codeText(text.slice(i + n, end)) });
        i = end + n;
      } else {
        plain += "`".repeat(n);
        i += n;
      }
      continue;
    }
    if (c === "!" && text[i + 1] === "[") {
      const image = linkAt(text, i + 1);
      if (image) {
        const alt = plainText(parseInline(image.label, ctx, true));
        push({ kind: "image", alt, src: imageSource(image.url) });
        i = image.end;
        continue;
      }
    }
    if (c === "[" && !inLink) {
      const link = linkAt(text, i);
      if (link) {
        push({
          kind: "link",
          ...linkTarget(link.url, ctx),
          children: parseInline(link.label, ctx, true),
        });
        i = link.end;
        continue;
      }
    }
    if (c === "<" && !inLink) {
      const auto = /^<((?:https?:\/\/|mailto:)[^\s<>]+)>/i.exec(text.slice(i));
      if (auto?.[1]) {
        push({
          kind: "link",
          ...linkTarget(auto[1], ctx),
          children: [{ kind: "text", text: auto[1] }],
        });
        i += auto[0].length;
        continue;
      }
    }
    if ((c === "h" || c === "H") && !inLink && !/[\p{L}\p{N}]/u.test(text[i - 1] ?? "")) {
      const bare = /^https?:\/\/[^\s<>]+/i.exec(text.slice(i));
      const url = bare ? trimUrl(bare[0]) : "";
      if (/^https?:\/\/[^\s/?#]+/i.test(url)) {
        push({ kind: "link", ...linkTarget(url, ctx), children: [{ kind: "text", text: url }] });
        i += url.length;
        continue;
      }
    }
    if (c === "*") {
      const emphasis = emphasisAt(text, i, ctx, inLink);
      if (emphasis) {
        push(emphasis.node);
        i = emphasis.end;
      } else {
        const n = runLength(text, i, "*");
        plain += "*".repeat(n);
        i += n;
      }
      continue;
    }
    plain += c;
    i++;
  }
  if (plain) out.push({ kind: "text", text: plain });
  return out;
}

// ---------- Plain text (contents list, search) ----------

export function plainText(nodes: readonly Inline[]): string {
  return nodes
    .map((n) => {
      switch (n.kind) {
        case "text":
        case "code":
          return n.text;
        case "image":
          return n.alt;
        default:
          return plainText(n.children);
      }
    })
    .join("");
}

/** Every word of the blocks, for the guide's search. */
export function blocksText(blocks: readonly Block[]): string {
  return blocks
    .map((b): string => {
      switch (b.kind) {
        case "heading":
        case "paragraph":
          return plainText(b.content);
        case "figure":
          return b.alt;
        case "list":
          return b.items.map(blocksText).join(" ");
        case "table":
          return [...b.head, ...b.rows.flat()].map(plainText).join(" ");
        case "rule":
          return "";
        case "code":
          return b.text;
        case "quote":
          return blocksText(b.blocks);
        case "flow":
          return b.steps.map((s) => `${s.edge} ${s.label}`).join(" ");
      }
    })
    .join(" ");
}

// ---------- React ----------

function renderInline(nodes: readonly Inline[]): ReactNode[] {
  return nodes.map((n, i) => {
    switch (n.kind) {
      case "text":
        return n.text;
      case "code":
        return <code key={i}>{n.text}</code>;
      case "strong":
        return <strong key={i}>{renderInline(n.children)}</strong>;
      case "em":
        return <em key={i}>{renderInline(n.children)}</em>;
      case "image":
        return n.src ? (
          <img key={i} className="md__image" src={n.src} alt={n.alt} loading="lazy" />
        ) : (
          <span key={i}>{n.alt}</span>
        );
      case "link":
        if (!n.href) return <span key={i}>{renderInline(n.children)}</span>;
        return n.external ? (
          <a key={i} href={n.href} target="_blank" rel="noopener noreferrer">
            {renderInline(n.children)}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        ) : (
          <a key={i} href={n.href}>
            {renderInline(n.children)}
          </a>
        );
    }
  });
}

const HEADING_TAGS = ["h2", "h3", "h4"] as const;
const ALIGN_CLASS = { left: "md__left", center: "md__center", right: "md__right" } as const;

function FlowDiagram({ steps }: { steps: readonly FlowStep[] }) {
  return (
    <ol className="md__flow" aria-label="Steps in order">
      {steps.map((step, i) => (
        <li key={i} className="md__flow-step">
          {i > 0 ? (
            <span className="md__flow-arrow">
              {step.edge ? <span className="md__flow-edge">{step.edge}</span> : null}
              <span className="md__flow-line" aria-hidden="true">
                →
              </span>
            </span>
          ) : null}
          <span className="md__flow-box">{step.label}</span>
        </li>
      ))}
    </ol>
  );
}

function BlockView({ block, tight = false }: { block: Block; tight?: boolean }) {
  switch (block.kind) {
    case "heading": {
      // The page's own title is its only h1: a # title in the text is an h2.
      const Tag = HEADING_TAGS[Math.min(Math.max(block.level, 2), 4) - 2] ?? "h4";
      return <Tag id={block.id}>{renderInline(block.content)}</Tag>;
    }
    case "paragraph":
      return tight ? <>{renderInline(block.content)}</> : <p>{renderInline(block.content)}</p>;
    case "figure":
      return block.src ? (
        <figure className="md__figure">
          <img src={block.src} alt={block.alt} loading="lazy" />
          <figcaption>{block.alt}</figcaption>
        </figure>
      ) : (
        <p>{block.alt}</p>
      );
    case "list": {
      const items = block.items.map((item, i) => (
        <li key={i}>
          {item.map((b, k) => (
            <BlockView key={k} block={b} tight={block.tight} />
          ))}
        </li>
      ));
      return block.ordered ? (
        <ol start={block.start === 1 ? undefined : block.start}>{items}</ol>
      ) : (
        <ul>{items}</ul>
      );
    }
    case "table": {
      const align = (k: number) => {
        const a = block.align[k];
        return a ? ALIGN_CLASS[a] : undefined;
      };
      return (
        <DataTable className="md__table">
          <thead>
            <tr>
              {block.head.map((cell, k) => (
                <th key={k} scope="col" className={align(k)}>
                  {renderInline(cell)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row, r) => (
              <tr key={r}>
                {row.map((cell, k) => (
                  <td key={k} className={align(k)}>
                    {renderInline(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </DataTable>
      );
    }
    case "rule":
      return <hr />;
    case "code":
      return <CodeBlock text={block.text} />;
    case "quote":
      return (
        <blockquote>
          <MarkdownBlocks blocks={block.blocks} />
        </blockquote>
      );
    case "flow":
      return <FlowDiagram steps={block.steps} />;
  }
}

/** An example in a box: a long line scrolls sideways, and then the box is a Tab stop. */
function CodeBlock({ text }: { text: string }) {
  const box = useRef<HTMLPreElement>(null);
  const scrolling = useScrollsSideways(box, "Example");
  return (
    <pre ref={box} className="md__code" {...scrolling}>
      <code>{text}</code>
    </pre>
  );
}

export function MarkdownBlocks({ blocks }: { blocks: readonly Block[] }) {
  return (
    <>
      {blocks.map((block, i) => (
        <BlockView key={i} block={block} />
      ))}
    </>
  );
}

/** Markdown text as React elements. */
export function Markdown({ source, idPrefix }: { source: string; idPrefix?: string }) {
  const options: ParseOptions = idPrefix === undefined ? {} : { idPrefix };
  return <MarkdownBlocks blocks={parseMarkdown(source, options)} />;
}
