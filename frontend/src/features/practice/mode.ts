// Practice mode (D-198): the real screens of a role, on sample data, with nothing saved. While it
// is on, every request the page makes to the server is answered inside the browser instead
// (install.ts), so practice cannot change or read real data. It is on for one browser tab, from a
// full page load to the next: starting or ending it loads the page again, so a page is either all
// practice or all real, never half of each. This file is small and loads with the first screen;
// what only the Practice page needs is in roles.ts, and the sample data and the answers load only
// in practice.

/** The roles one can practise: the staff who do the work, and the participant's private page. */
export const PRACTICE_ROLES = ["MODERATOR", "QC_EXECUTIVE", "SQC", "PARTICIPANT"] as const;
export type PracticeRole = (typeof PRACTICE_ROLES)[number];

/** Where the role being practised is kept: this browser tab's session storage. */
export const PRACTICE_KEY = "ccp-practice";

const isRole = (value: unknown): value is PracticeRole =>
  typeof value === "string" && (PRACTICE_ROLES as readonly string[]).includes(value);

function stored(): PracticeRole | null {
  try {
    const value = window.sessionStorage.getItem(PRACTICE_KEY);
    return isRole(value) ? value : null;
  } catch {
    return null; // storage blocked: no practice
  }
}

// Read once, when the page loads: the answers are put in place before the first request
// (main.tsx), and this page stays as it started even if another script changes the storage.
let active: PracticeRole | null = typeof window === "undefined" ? null : stored();

/** The role being practised on this page, or null on the real platform. */
export const practiceRole = (): PracticeRole | null => active;

/** Tests only: practise as `role` (or not) without loading a page. */
export function setPracticeRoleForTests(role: PracticeRole | null): void {
  active = role;
}

export type Go = (url: string) => void;
export const load: Go = (url) => window.location.assign(url);

/** Ends practice: everything done in it is gone, and the real platform loads again. */
export function endPractice(go: Go = load): void {
  try {
    window.sessionStorage.removeItem(PRACTICE_KEY);
  } catch {
    // storage blocked: practice could not have started
  }
  go("/practice");
}
