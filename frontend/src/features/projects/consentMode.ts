// How participants give consent (D-144): chosen on the New project page and fixed after (D-173),
// shown on the Rules tab's Consent page.
import type { ConsentMode } from "../../api/projects";

export const CONSENT_MODES: readonly { value: ConsentMode; label: string }[] = [
  { value: "ONLINE", label: "Online (participant agrees on their personal page)" },
  { value: "UPLOAD", label: "Upload (scanned signed form)" },
];

/** What each way means, said under it. */
export const CONSENT_HINTS: Record<ConsentMode, string> = {
  ONLINE:
    "Everyone who joins the project is emailed the consent form (its text is on the Overview page) and agrees on their personal page.",
  UPLOAD:
    "No consent form is emailed. Staff upload each person's signed consent form when they add them, and a task needs it. A person who already agreed online still counts.",
};
