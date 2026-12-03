// How participants give consent (D-144): chosen on the New project page and fixed after (D-173),
// shown on the Rules tab's Consent page. A signed paper form is photographed at the session
// (D-175).
import type { ConsentMode } from "../../api/projects";

export const CONSENT_MODES: readonly { value: ConsentMode; label: string }[] = [
  { value: "ONLINE", label: "Online (participant agrees on their personal page)" },
  { value: "UPLOAD", label: "Signed paper form (photographed at the session)" },
];

/** What each way means, said under it. */
export const CONSENT_HINTS: Record<ConsentMode, string> = {
  ONLINE:
    "Everyone who joins the project is emailed the consent form (its text is on the Overview page) and agrees on their personal page.",
  UPLOAD:
    "No consent form is emailed. When a session starts, the moderator takes a photo of each person's signed consent form and address proof on the task page; calling and recording wait for them. Someone who already agreed online needs no paper form.",
};
