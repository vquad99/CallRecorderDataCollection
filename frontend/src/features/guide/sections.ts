// Which roles see which part of the in-app guide (D-197). Every `##` heading of docs/USER_GUIDE.md
// has a line here, by its words without the "7a." number; a `###` heading without a line of its
// own goes with its `##`. A test fails when the guide gets a `##` heading this table does not name,
// so a new section is given to its roles on purpose. Who may open which role's guide: their own
// roles; admins any role's; moderators, QC and SQC also the participant's page, as they help them.
import { ROLE_LABELS } from "../../api/admin";
import { blocksText, type Block, type HeadingBlock } from "./markdown";

export const GUIDE_ROLES = [
  "SUPER_ADMIN",
  "PROJECT_ADMIN",
  "MODERATOR",
  "QC_EXECUTIVE",
  "SQC",
  "CLIENT_VIEWER",
  "PARTICIPANT",
] as const;
export type GuideRole = (typeof GUIDE_ROLES)[number];

/** Everyone who signs in. */
const STAFF: readonly GuideRole[] = [
  "SUPER_ADMIN",
  "PROJECT_ADMIN",
  "MODERATOR",
  "QC_EXECUTIVE",
  "SQC",
  "CLIENT_VIEWER",
];
const ADMINS: readonly GuideRole[] = ["SUPER_ADMIN", "PROJECT_ADMIN"];

/** The roles that may open every role's guide. */
const SEE_ALL: readonly string[] = ["SUPER_ADMIN", "PROJECT_ADMIN"];
/** The roles that work with participants, so also see the participant's page. */
const HELP_PARTICIPANTS: readonly string[] = ["MODERATOR", "QC_EXECUTIVE", "SQC"];
/** The roles with a Practice page to try their work on (a link beside the search). */
export const PRACTICE_ROLES: readonly GuideRole[] = [
  "MODERATOR",
  "QC_EXECUTIVE",
  "SQC",
  "PARTICIPANT",
];

/** The guide's headings, by their words without the section number, and who sees each. */
export const SECTION_ROLES: Readonly<Record<string, readonly GuideRole[]>> = {
  "Who does what": STAFF,
  "Signing in": STAFF,
  // The participant's page has the same check (section 10 points here).
  "Check your camera and microphone": [...STAFF, "PARTICIPANT"],
  "How a recording moves through the platform": STAFF,
  "Super Admin": ["SUPER_ADMIN"],
  Users: ["SUPER_ADMIN"],
  // Creating a project is the Super Admin's; the project's own menu is both admins'.
  Projects: ADMINS,
  "Rules (project admins)": ADMINS,
  "Progress (project admins)": ADMINS,
  // Settings and System status are the Super Admin's; the Audit log is in both admins' menus.
  "Settings, System status, Audit log": ADMINS,
  "Project Admin: participants": ADMINS,
  // The task's moderator opens the same window from the task page and from their participants.
  "Everything about one participant": [...ADMINS, "MODERATOR"],
  "Project Admin: tasks": ADMINS,
  "Moderator: recording": ["MODERATOR"],
  "Moderator: phone calls": ["MODERATOR"],
  "QC Executive: checking a recording": ["QC_EXECUTIVE"],
  "SQC: the SQC check": ["SQC"],
  "Export a project": ADMINS,
  "Participant minutes (payment)": ADMINS,
  "Payments (Super Admin and Project Admin)": ADMINS,
  "Client Viewer: progress": ["CLIENT_VIEWER"],
  "Dashboard filters (everyone)": STAFF,
  "Participant: the private page": ["PARTICIPANT"],
  "Not available in this version": STAFF,
  "Problems and fixes": STAFF,
};

/** "7a. Moderator: phone calls" is "Moderator: phone calls". */
export function sectionKey(heading: string): string {
  return heading.trim().replace(/^\d+[a-z]?\.\s+/i, "");
}

const own = (key: string): readonly GuideRole[] | undefined =>
  Object.hasOwn(SECTION_ROLES, key) ? SECTION_ROLES[key] : undefined;

export function roleLabel(role: GuideRole): string {
  return role === "PARTICIPANT" ? "Participant" : (ROLE_LABELS[role] ?? role);
}

/** The role guides this person may open, in the guide's order. */
export function guideRolesFor(userRoles: readonly string[]): GuideRole[] {
  if (userRoles.some((r) => SEE_ALL.includes(r))) return [...GUIDE_ROLES];
  const helps = userRoles.some((r) => HELP_PARTICIPANTS.includes(r));
  return GUIDE_ROLES.filter((r) => userRoles.includes(r) || (r === "PARTICIPANT" && helps));
}

/** The guide a person sees first: their own first role's. */
export function defaultGuideRole(userRoles: readonly string[]): GuideRole | null {
  return GUIDE_ROLES.find((r) => userRoles.includes(r)) ?? guideRolesFor(userRoles)[0] ?? null;
}

// ---------- The guide in parts ----------

export interface GuidePart {
  heading: HeadingBlock;
  blocks: Block[];
  roles: readonly GuideRole[];
  /** The part's words in lower case, for the search. */
  text: string;
}

export interface GuideSection extends GuidePart {
  subsections: GuidePart[];
}

export interface Guide {
  /** The text before the first `##`, without the document's own title: for everyone. */
  intro: Block[];
  introText: string;
  sections: GuideSection[];
}

/** A part ends with the rule (---) that separates it from the next: the page draws its own. */
function trimRules(blocks: Block[]): Block[] {
  let end = blocks.length;
  while (end > 0 && blocks[end - 1]?.kind === "rule") end--;
  return blocks.slice(0, end);
}

const words = (heading: HeadingBlock | null, blocks: Block[]) =>
  `${heading?.text ?? ""} ${blocksText(blocks)}`.toLowerCase();

/** The guide's blocks cut at its `##` and `###` headings, each part with its roles. A `##` heading
 * the table does not name is for everyone who signs in (the test makes sure there is none). */
export function splitGuide(blocks: readonly Block[]): Guide {
  const intro: Block[] = [];
  const sections: GuideSection[] = [];
  let part: Block[] = intro;
  for (const block of blocks) {
    if (block.kind === "heading" && block.level === 2) {
      const section: GuideSection = {
        heading: block,
        blocks: [],
        roles: own(sectionKey(block.text)) ?? STAFF,
        text: "",
        subsections: [],
      };
      sections.push(section);
      part = section.blocks;
    } else if (block.kind === "heading" && block.level === 3 && sections.length > 0) {
      const section = sections[sections.length - 1];
      const sub: GuidePart = {
        heading: block,
        blocks: [],
        roles: own(sectionKey(block.text)) ?? section?.roles ?? STAFF,
        text: "",
      };
      section?.subsections.push(sub);
      part = sub.blocks;
    } else if (!(block.kind === "heading" && block.level === 1)) {
      part.push(block);
    }
  }
  const finish = <T extends GuidePart>(p: T): T => {
    const kept = trimRules(p.blocks);
    return { ...p, blocks: kept, text: words(p.heading, kept) };
  };
  const introBlocks = trimRules(intro);
  return {
    intro: introBlocks,
    introText: words(null, introBlocks),
    sections: sections.map((s) => ({ ...finish(s), subsections: s.subsections.map(finish) })),
  };
}

/** The `##` headings the table does not name. */
export function unmappedSections(guide: Guide): string[] {
  return guide.sections.map((s) => s.heading.text).filter((t) => !own(sectionKey(t)));
}

// ---------- What one role sees ----------

export interface ShownSection {
  heading: HeadingBlock;
  /** The text under the `##` heading itself: empty when only some of its `###` parts are shown. */
  blocks: Block[];
  subsections: GuidePart[];
}

export interface GuideView {
  intro: boolean;
  sections: ShownSection[];
  /** How many parts are shown (the text under a `##`, and each `###`). */
  parts: number;
}

/** The parts of the guide for one role (null: no role, the parts for everyone) that hold every
 * word of the search, in any case. A `##` heading shows when its own text or one of its `###`
 * parts does. */
export function viewGuide(guide: Guide, role: GuideRole | null, search: string): GuideView {
  const wanted = search.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = (text: string) => wanted.every((w) => text.includes(w));
  const sees = (roles: readonly GuideRole[]) =>
    role ? roles.includes(role) : STAFF.every((r) => roles.includes(r));
  const intro = guide.intro.length > 0 && matches(guide.introText);
  let parts = intro ? 1 : 0;
  const sections = guide.sections.flatMap((s): ShownSection[] => {
    const itself = sees(s.roles) && matches(s.text);
    const subsections = s.subsections.filter((sub) => sees(sub.roles) && matches(sub.text));
    if (!itself && subsections.length === 0) return [];
    parts += (itself ? 1 : 0) + subsections.length;
    return [{ heading: s.heading, blocks: itself ? s.blocks : [], subsections }];
  });
  return { intro, sections, parts };
}
