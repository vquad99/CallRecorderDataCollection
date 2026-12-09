// What the Practice page and the practice bar need (D-198): the roles' names, where each role's
// practice starts, who may practise what, and starting. Not in the first screen: mode.ts is.
import { load, PRACTICE_KEY, PRACTICE_ROLES, type Go, type PracticeRole } from "./mode";

/** Where each role's practice starts. The participant's page takes its link secret after "#". */
export const PRACTICE_START: Record<PracticeRole, string> = {
  MODERATOR: "/tasks",
  QC_EXECUTIVE: "/tasks",
  SQC: "/tasks",
  PARTICIPANT: "/portal#practice",
};

export const PRACTICE_LABELS: Record<PracticeRole, string> = {
  MODERATOR: "Moderator",
  QC_EXECUTIVE: "QC Executive",
  SQC: "SQC",
  PARTICIPANT: "Participant",
};

/** The roles this person may practise: admins any; others their own, and the participant's page,
 * which every member of staff explains to participants. */
export function practiceRolesFor(roles: readonly string[]): PracticeRole[] {
  if (roles.includes("SUPER_ADMIN") || roles.includes("PROJECT_ADMIN")) return [...PRACTICE_ROLES];
  return PRACTICE_ROLES.filter((r) => r === "PARTICIPANT" || roles.includes(r));
}

/** Starts practising `role`: the page loads again as that role's first page. */
export function startPractice(role: PracticeRole, go: Go = load): void {
  window.sessionStorage.setItem(PRACTICE_KEY, role);
  go(PRACTICE_START[role]);
}
