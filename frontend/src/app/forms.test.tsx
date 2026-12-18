// Every form (owner's test list, Option C).
// Requirements: FND-016, FND-018, FND-019, SEC-006
//
// For each form: what was entered reaches the server in exactly one request; a second click while
// waiting sends nothing more; and a validation error (naming the field), a conflict, a server error
// (with its reference) and a lost connection are each shown without losing what was typed. A guard
// counts the <form> elements in the source so a new form cannot ship without an entry here. The
// confirmation window (components/ConfirmDialog) is one form used by many actions: each of those
// has its own entry, and the window stays open with what was typed until its action has worked.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, ME, renderAt, signedInAs, type Handler } from "../test/fakeApi";
import {
  ALL_PERMISSIONS,
  DEVICE_DETAILS,
  DOCUMENT,
  PROJECT,
  QC_CHECKLIST,
  RATES,
  SPEAKER_DETAILS,
  SPEAKER_INPUT,
  TASK,
  USER,
  worldHandlers,
} from "../test/world";

afterEach(() => vi.unstubAllGlobals());

type Step = () => Promise<void>;
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const field = (label: string) =>
  screen.getByLabelText(new RegExp(`^${escape(label)}( \\*)?$`)) as HTMLInputElement;
const type =
  (label: string, value: string): Step =>
  async () => {
    await userEvent.clear(field(label));
    await userEvent.type(field(label), value);
  };
const choose =
  (label: string, value: string): Step =>
  async () => {
    // Options can arrive after the page (e.g. the project's moderators): wait for this one.
    await waitFor(() =>
      expect(
        Array.from((field(label) as unknown as HTMLSelectElement).options).map((o) => o.value),
      ).toContain(value),
    );
    await userEvent.selectOptions(field(label), value);
  };
const click =
  (name: string | RegExp): Step =>
  async () => {
    await userEvent.click((await screen.findAllByRole("button", { name }))[0] as HTMLElement);
  };
const tick =
  (label: string): Step =>
  async () => {
    await userEvent.click(screen.getByRole("checkbox", { name: label }));
  };
const pick =
  (label: string): Step =>
  async () => {
    await userEvent.click(screen.getByRole("radio", { name: label }));
  };

// A phone call in progress on task t1 (D-101).
const LIVE_CALL = {
  id: "c1",
  task_id: "t1",
  provider: "TXCONTACT",
  state: "DIALLING",
  agent_id: "70001",
  phone_hint: "10",
  moderator_id: "m1",
  moderator_name: "Mona Moderator",
  dialled_at: "2026-11-13T10:00:00Z",
  closed_at: null,
  cancel_reason: null,
  note: "",
  provider_session_id: null,
  recording_id: null,
  fetch_attempts: 0,
  next_fetch_at: null,
  failure_code: null,
  failure_detail: null,
  checklist: {},
  candidates: [],
  events: [],
};

interface FormSpec {
  source: string; // file holding the <form>
  url: string;
  ready: RegExp; // text present once the page has loaded
  open?: Step[]; // steps that reveal the form
  fill: Step[];
  submit: string;
  write: string; // "METHOD /path" of the request the form sends
  reply: [number, unknown];
  body?: Record<string, unknown>; // part of the request body that must match
  kept: string; // a text field whose value must survive an error
  keptField?: () => HTMLInputElement; // that field, when its label is not unique on the page
  anonymous?: boolean;
  handlers?: Record<string, Handler>;
}

const MFA_ME = { ...ME, permissions: ALL_PERMISSIONS, mfa_enabled: true };

const QC_VIEW = {
  task_status: "AUDIO_QC",
  qc_user_id: "q8",
  qc_name: "Old QC",
  can_decide: true,
  can_assign: true,
  can_recheck: true,
  reasons: { FAIL: ["AUDIO_QUALITY", "OTHER"] },
  results: [],
};
/** Presses Yes or No for every question with this name (a speaker question is asked twice). */
/** Every Yes / No group of a QC question: once, or for each speaker ("… – Participant A"). */
const answer =
  (question: string, said: "Yes" | "No"): Step =>
  async () => {
    const name = new RegExp(`^${escape(question)}( – Participant [AB])?$`);
    for (const group of await screen.findAllByRole("radiogroup", { name }))
      await userEvent.click(within(group).getByRole("radio", { name: said }));
  };

const QC_PAGE: Record<string, Handler> = {
  "GET /api/v1/tasks/t1": () => [200, { ...TASK, status: "AUDIO_QC", can_reassign: false }],
  "GET /api/v1/tasks/t1/recordings": () => [200, []],
  "GET /api/v1/tasks/t1/audio-qc": () => [200, QC_VIEW],
  "GET /api/v1/projects/p1/members": () => [
    200,
    [
      {
        user_id: "q9",
        email: "quinn@example.org",
        display_name: "Quinn QC",
        roles: ["QC_EXECUTIVE"],
        status: "ACTIVE",
        added_at: "2026-11-09T00:00:00Z",
      },
    ],
  ],
};

const FORMS: Record<string, FormSpec> = {
  "sign in": {
    source: "src/auth/LoginPage.tsx",
    url: "/login",
    ready: /^Sign in$/,
    fill: [type("Email", "ada@example.org"), type("Password", "a-long-password")],
    submit: "Sign in",
    write: "POST /api/v1/auth/login",
    reply: [200, ME],
    body: { email: "ada@example.org", password: "a-long-password" },
    kept: "Email",
    anonymous: true,
  },
  "forgot password": {
    source: "src/auth/ForgotPasswordPage.tsx",
    url: "/forgot-password",
    ready: /Reset your password/,
    fill: [type("Email", "ada@example.org")],
    submit: "Send reset link",
    write: "POST /api/v1/auth/password/forgot",
    reply: [202, { status: "sent" }],
    body: { email: "ada@example.org" },
    kept: "Email",
    anonymous: true,
  },
  "reset password": {
    source: "src/auth/ResetPasswordPage.tsx",
    url: "/reset-password?token=tok123",
    ready: /Set a new password/,
    fill: [
      type("New password", "brand-new-passphrase"),
      type("Repeat new password", "brand-new-passphrase"),
    ],
    submit: "Set password",
    write: "POST /api/v1/auth/password/reset",
    reply: [204, null],
    body: { token: "tok123" },
    kept: "New password",
    anonymous: true,
  },
  "change password": {
    source: "src/features/account/AccountPage.tsx",
    url: "/account",
    ready: /Signed-in devices/,
    fill: [
      type("Current password", "old-password-123"),
      type("New password", "new-password-456789"),
    ],
    submit: "Change password",
    write: "POST /api/v1/auth/password/change",
    reply: [204, null],
    kept: "Current password",
  },
  "confirm two-step sign-in": {
    source: "src/auth/TwoStepEnrol.tsx",
    url: "/account",
    ready: /Signed-in devices/,
    open: [type("Your password", "a-long-password"), click("Turn on two-step sign-in")],
    fill: [type("Authenticator code", "123456")],
    submit: "Confirm",
    write: "POST /api/v1/auth/mfa/confirm",
    reply: [204, null],
    body: { code: "123456" },
    kept: "Authenticator code",
    handlers: {
      "POST /api/v1/auth/mfa/enroll": () => [200, { secret: "ABC", otpauth_uri: "otpauth://x" }],
    },
  },
  "start two-step sign-in": {
    source: "src/auth/TwoStepEnrol.tsx",
    url: "/account",
    ready: /Signed-in devices/,
    fill: [type("Your password", "a-long-password")],
    submit: "Turn on two-step sign-in",
    write: "POST /api/v1/auth/mfa/enroll",
    reply: [200, { secret: "ABC", otpauth_uri: "otpauth://x" }],
    body: { password: "a-long-password" },
    kept: "Your password",
  },
  "turn off two-step sign-in": {
    source: "src/features/account/AccountPage.tsx",
    url: "/account",
    ready: /Signed-in devices/,
    fill: [type("Password", "a-long-password"), type("Authenticator code", "654321")],
    submit: "Turn off two-step sign-in",
    write: "POST /api/v1/auth/mfa/disable",
    reply: [204, null],
    kept: "Password",
    handlers: { "GET /api/v1/auth/me": () => [200, MFA_ME] },
  },
  "add user": {
    source: "src/features/users/UserCreatePage.tsx",
    url: "/admin/users/new",
    ready: /Add user/,
    fill: [type("Email", "new@example.org"), type("Name", "New Person"), tick("Moderator")],
    submit: "Add and send invitation",
    write: "POST /api/v1/users",
    reply: [201, { user: USER, invite_sent: true }],
    body: { email: "new@example.org", display_name: "New Person", roles: ["MODERATOR"] },
    kept: "Email",
  },
  "edit user": {
    source: "src/features/users/UserDetailPage.tsx",
    url: "/admin/users/u2",
    ready: /Disable account/,
    fill: [type("Name", "Mona M")],
    submit: "Save changes",
    write: "PATCH /api/v1/users/u2",
    reply: [200, USER],
    body: { display_name: "Mona M" },
    kept: "Name",
  },
  "capacity targets": {
    source: "src/features/settings/SettingsPage.tsx",
    url: "/admin/settings",
    ready: /Allowed: 1 to 100,000/,
    fill: [type("Staff accounts", "60")],
    submit: "Save targets",
    write: "PATCH /api/v1/settings",
    reply: [200, []],
    body: { values: { "capacity.staff_accounts": 60 } },
    kept: "Staff accounts",
  },
  "new project": {
    source: "src/features/projects/ProjectForm.tsx",
    url: "/projects/new",
    ready: /New project/,
    // One recording type per project, chosen by the admin (D-153).
    // And how participants give consent, fixed once made (D-173).
    fill: [
      type("Name", "Tamil talk"),
      pick("Face-to-face"),
      pick("Online (participant agrees on their personal page)"),
    ],
    submit: "Create project",
    write: "POST /api/v1/projects",
    reply: [201, PROJECT],
    body: {
      name: "Tamil talk",
      allows_face_to_face: true,
      allows_telephony: false,
      consent_mode: "ONLINE",
    },
    kept: "Name",
  },
  "edit project": {
    source: "src/features/projects/ProjectForm.tsx",
    url: "/projects/p1",
    ready: /This project accepts new work/, // the Overview tab itself has loaded
    // The world's project allows both types (made before D-153): saving chooses one.
    fill: [type("Name", "Renamed"), pick("Phone call")],
    submit: "Save project",
    write: "PATCH /api/v1/projects/p1",
    reply: [200, PROJECT],
    body: { name: "Renamed", allows_telephony: true, allows_face_to_face: false },
    kept: "Name",
  },
  "project status": {
    source: "src/components/ConfirmDialog.tsx",
    url: "/projects/p1",
    ready: /This project accepts new work/, // the Overview tab itself has loaded
    open: [click("Archive")],
    fill: [type("Reason", "Client stopped the work")],
    submit: "Archive",
    write: "POST /api/v1/projects/p1/status",
    reply: [200, PROJECT],
    body: { status: "ARCHIVED", reason: "Client stopped the work" },
    kept: "Reason",
  },
  "find people to add": {
    source: "src/features/projects/tabs.tsx",
    url: "/projects/p1/team",
    ready: /ravi@example\.org/,
    fill: [type("Find by name or email", "tara")],
    submit: "Search",
    write: "GET /api/v1/projects/p1/member-candidates",
    reply: [200, []],
    kept: "Find by name or email",
  },
  "audio rules": {
    source: "src/features/projects/tabs.tsx",
    url: "/projects/p1/audio",
    ready: /^Face-to-face$/,
    fill: [type("Sample rate (Hz)", "22050")],
    submit: "Save audio rules",
    write: "PUT /api/v1/projects/p1/audio-rules",
    reply: [200, PROJECT],
    kept: "Sample rate (Hz)",
  },
  "project rules": {
    source: "src/features/projects/RulesTab.tsx",
    url: "/projects/p1/rules",
    ready: /Speaker details needed before a task/,
    fill: [type("Youngest speaker age", "18"), tick("Gender")],
    submit: "Save rules",
    write: "PATCH /api/v1/projects/p1",
    reply: [200, PROJECT],
    body: {
      name: "Hindi conversations",
      speaker_min_age: 18,
      speaker_max_age: 60,
      required_speaker_details: PROJECT.required_speaker_details.filter((k) => k !== "gender"),
    },
    kept: "Youngest speaker age",
  },
  languages: {
    source: "src/features/projects/tabs.tsx",
    url: "/projects/p1/languages",
    ready: /^Add language$/,
    fill: [choose("Language", "ta")],
    submit: "Add language",
    write: "PUT /api/v1/projects/p1/languages",
    reply: [200, PROJECT],
    kept: "Language",
  },
  retention: {
    source: "src/features/projects/tabs.tsx",
    url: "/projects/p1/retention",
    ready: /Days to keep files/,
    fill: [type("Face-to-face 16 kHz WAV", "30")],
    submit: "Save retention",
    write: "PUT /api/v1/projects/p1/retention",
    reply: [200, PROJECT],
    kept: "Face-to-face 16 kHz WAV",
  },
  "add participant": {
    source: "src/features/participants/ParticipantEditor.tsx",
    url: "/projects/p1/participants",
    ready: /P000002/,
    open: [click("Add participant")],
    fill: [
      type("Name or label", "Chandra"),
      type("Email address", "chandra@example.org"),
      choose("Language", "hi"),
      // Every speaker detail for someone new (D-143).
      ...SPEAKER_INPUT.map((f) => (f.list ? choose : type)(f.label, f.value)),
    ],
    submit: "Add participant",
    write: "POST /api/v1/projects/p1/participants",
    reply: [201, { ...PROJECT, id: "c1" }],
    body: {
      display_label: "Chandra",
      email: "chandra@example.org",
      language_code: "hi",
      ...SPEAKER_DETAILS,
    },
    kept: "Name or label",
  },
  "edit participant": {
    source: "src/features/participants/ParticipantEditor.tsx",
    url: "/projects/p1/participants",
    ready: /P000002/,
    open: [click("Edit")],
    fill: [type("Name or label", "Asha K")],
    submit: "Save changes",
    write: "PATCH /api/v1/projects/p1/participants/a1",
    reply: [200, {}],
    body: { display_label: "Asha K" },
    kept: "Name or label",
  },
  "new task": {
    source: "src/features/tasks/TaskCreatePage.tsx",
    url: "/tasks/new",
    ready: /HINDI Hindi conversations/,
    fill: [
      choose("Project (active projects)", "p1"),
      choose("Recording type", "FACE_TO_FACE"),
      choose("Participant A", "a1"),
      choose("Participant B", "b1"),
      choose("Moderator", "m1"),
    ],
    submit: "Create task",
    write: "POST /api/v1/tasks",
    reply: [201, TASK],
    body: { project_id: "p1", participant_a_id: "a1", participant_b_id: "b1", moderator_id: "m1" },
    kept: "Due date",
  },
  "task status": {
    source: "src/components/ConfirmDialog.tsx",
    url: "/tasks/t1",
    ready: /Task T000001/,
    open: [click("Put on hold")],
    fill: [choose("Reason", "OTHER"), type("Comment", "Waiting")],
    submit: "Put on hold",
    write: "POST /api/v1/tasks/t1/transition",
    reply: [200, TASK],
    body: { to: "ON_HOLD", reason_code: "OTHER", comment: "Waiting" },
    kept: "Comment",
  },
  "assign moderator": {
    source: "src/features/tasks/TaskSide.tsx",
    url: "/tasks/t1",
    ready: /Task T000001/,
    fill: [choose("Moderator", "u4"), type("Reason for reassigning", "Mona is away")],
    submit: "Reassign",
    write: "POST /api/v1/tasks/t1/assign",
    reply: [200, TASK],
    body: { user_id: "u4", reason: "Mona is away" },
    kept: "Reason for reassigning",
  },
  "take task back": {
    source: "src/features/tasks/TaskSide.tsx",
    url: "/tasks/t1",
    ready: /Task T000001/,
    fill: [type("Reason for taking it back", "On leave")],
    submit: "Take task back",
    write: "POST /api/v1/tasks/t1/unassign",
    reply: [200, TASK],
    body: { reason: "On leave" },
    kept: "Reason for taking it back",
    handlers: { "GET /api/v1/tasks/t1": () => [200, { ...TASK, can_take_back: true }] },
  },
  "assign qc executive": {
    source: "src/features/tasks/AudioQcPanel.tsx",
    url: "/tasks/t1",
    ready: /Audio quality/,
    fill: [
      choose("Hand to another QC Executive", "q9"),
      type("Reason for reassigning", "On leave"),
    ],
    submit: "Reassign QC",
    write: "POST /api/v1/tasks/t1/assign-qc",
    reply: [200, QC_VIEW],
    body: { user_id: "q9", reason: "On leave" },
    kept: "Reason for reassigning",
    handlers: QC_PAGE,
  },
  "audio qc decision": {
    source: "src/components/ConfirmDialog.tsx",
    url: "/tasks/t1",
    ready: /Your decision/,
    open: [click("Reject")],
    fill: [choose("Reason", "AUDIO_QUALITY"), type("Comment", "Traffic")],
    submit: "Reject",
    write: "POST /api/v1/tasks/t1/audio-qc/decision",
    reply: [200, QC_VIEW],
    body: { outcome: "FAIL", reason_code: "AUDIO_QUALITY", comment: "Traffic" },
    kept: "Comment",
    handlers: QC_PAGE,
  },
  "send back for consent": {
    source: "src/components/ConfirmDialog.tsx",
    url: "/tasks/t1",
    ready: /Signed consent forms/,
    open: [
      answer("The conversation is between exactly two speakers", "Yes"),
      answer("Is echo present?", "No"),
      answer("Consent form of P000001 checked", "No"),
      answer("Consent form of P000002 checked", "Yes"),
      click("Send back for consent"),
    ],
    fill: [type("What is wrong with the form", "Not signed")],
    submit: "Send back",
    write: "POST /api/v1/tasks/t1/audio-qc/decision",
    reply: [200, QC_VIEW],
    body: {
      outcome: "SEND_BACK_CONSENT",
      comment: "Not signed",
      answers: { consent: { A: "no", B: "yes" } },
    },
    kept: "What is wrong with the form",
    handlers: {
      ...QC_PAGE,
      "GET /api/v1/tasks/t1": () => [
        200,
        {
          ...TASK,
          status: "AUDIO_QC",
          can_reassign: false,
          consent_mode: "UPLOAD",
          participant_a: { ...TASK.participant_a, consent_form: DOCUMENT },
        },
      ],
      "GET /api/v1/tasks/t1/audio-qc/checklist": () => [
        200,
        { ...QC_CHECKLIST, consent_check: true },
      ],
    },
  },
  "phone seat": {
    source: "src/features/users/UserDetailPage.tsx",
    url: "/admin/users/u2",
    ready: /Disable account/,
    fill: [type("Seat number", "70001")],
    submit: "Save phone seat",
    write: "PUT /api/v1/users/u2/telephony-agent",
    reply: [200, { user_id: "u2", telephony_agent_id: "70001", has_password: false }],
    body: { agent_id: "70001" },
    kept: "Seat number",
  },
  "cancel phone call": {
    source: "src/components/ConfirmDialog.tsx",
    url: "/tasks/t1",
    ready: /On the call/,
    open: [click("Cancel this call")],
    fill: [choose("Reason", "OTHER"), type("Note", "Line kept dropping")],
    submit: "Cancel the call",
    write: "POST /api/v1/calls/c1/cancel",
    reply: [200, { ...LIVE_CALL, state: "CANCELLED" }],
    body: { reason: "OTHER", note: "Line kept dropping" },
    kept: "Note",
    handlers: {
      "GET /api/v1/tasks/t1": () => [
        200,
        { ...TASK, recording_mode: "TELEPHONY", status: "IN_PROGRESS" },
      ],
      "GET /api/v1/tasks/t1/calls": () => [200, [LIVE_CALL]],
    },
  },
  "payment rates": {
    source: "src/features/payments/PaymentsPage.tsx",
    url: "/payments",
    ready: /Mona Moderator/,
    open: [click("Change rates of HINDI")],
    fill: [type("Moderators (₹ per approved minute)", "3")],
    submit: "Save rates",
    write: "PUT /api/v1/payments/rates/p1",
    reply: [200, RATES],
    body: { moderator_rate: "3", participant_rate: null },
    kept: "Moderators (₹ per approved minute)",
  },
  "device details": {
    source: "src/features/tasks/DeviceDetails.tsx",
    url: "/tasks/t1",
    ready: /Still to fill/,
    handlers: {
      "GET /api/v1/tasks/t1": () => [
        200,
        { ...TASK, status: "IN_PROGRESS", device_details_missing: ["P000001", "P000002"] },
      ],
    },
    // D-152: one matrix; each box and switch is named "<detail> – Participant <side>". D-211:
    // face to face, one device records both, so only A's are filled and B is sent the same.
    fill: [
      type("Device make – Participant A", "Samsung"),
      async () => {
        const wired = screen.getByRole("radiogroup", {
          name: "Wired earphones used – Participant A",
        });
        await userEvent.click(within(wired).getByRole("radio", { name: "Yes" }));
      },
    ],
    submit: "Save device details",
    write: "PUT /api/v1/tasks/t1/device-details",
    reply: [200, DEVICE_DETAILS],
    body: {
      participants: (["A", "B"] as const).map((side) => ({
        ...DEVICE_DETAILS.participants[0]?.details,
        side,
        device_make: "Samsung",
        wired_earphones: true,
      })),
    },
    kept: "Device make – Participant A",
  },
  "task comment": {
    source: "src/features/tasks/TaskSide.tsx",
    url: "/tasks/t1",
    ready: /Task T000001/,
    fill: [type("Add a comment", "Called twice, no answer")],
    submit: "Add comment",
    write: "POST /api/v1/tasks/t1/comments",
    reply: [201, { at: "", kind: "comment", actor: "Ada", text: "x" }],
    body: { body: "Called twice, no answer" },
    kept: "Add a comment",
  },
};

const SOURCES = import.meta.glob("../**/*.tsx", {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

const SIGNED_OUT: Record<string, Handler> = {
  "GET /api/v1/auth/csrf": () => [204, null],
  "GET /api/v1/auth/me": () => [401, { error: { code: "UNAUTHENTICATED", message: "Sign in" } }],
};

async function openForm(spec: FormSpec, write: Handler) {
  const handlers = { ...worldHandlers(), ...spec.handlers, [spec.write]: write };
  const api = fakeApi(
    spec.anonymous ? { ...handlers, ...SIGNED_OUT } : signedInAs(ALL_PERMISSIONS, handlers),
  );
  renderAt(spec.url);
  await screen.findAllByText(spec.ready, {}, { timeout: 3000 });
  for (const step of spec.open ?? []) await step();
  for (const step of spec.fill) await step();
  const writes = () =>
    api.calls.filter((c) => `${c.method} ${c.path.split("?")[0]}` === spec.write);
  return { writes, submit: () => scope().getByRole("button", { name: spec.submit }) };
}

/** Inside the open window when there is one (its confirm button), the page otherwise. */
const scope = () => within(screen.queryByRole("dialog") ?? document.body);

describe("form inventory", () => {
  it("has an entry for every <form> in the source", () => {
    const missing: string[] = [];
    for (const [path, text] of Object.entries(SOURCES)) {
      if (path.includes(".test.")) continue;
      const forms = (text.match(/<form\b/g) ?? []).length;
      const file = `src/${path.replace(/^\.\.\//, "")}`;
      const specs = Object.values(FORMS).filter((f) => f.source === file).length;
      if (specs < forms) missing.push(`${file}: ${forms} form(s), ${specs} entr(y/ies)`);
    }
    expect(missing).toEqual([]);
  });
});

const FAILURES: [string, Handler, RegExp][] = [
  [
    "a validation error naming the field",
    () => [
      422,
      {
        error: {
          code: "VALIDATION_ERROR",
          message: "Request validation failed",
          details: [{ loc: ["body", "display_name"], msg: "Field required", type: "missing" }],
        },
      },
    ],
    /Display name: Field required/,
  ],
  [
    "a conflict",
    () => [409, { error: { code: "CONFLICT", message: "Someone changed this first" } }],
    /Someone changed this first/,
  ],
  [
    "a server error with its reference",
    () => [
      500,
      {
        error: { code: "INTERNAL_ERROR", message: "Internal server error", request_id: "req-form" },
      },
    ],
    /req-form/,
  ],
  ["a lost connection", () => "NETWORK", /Cannot reach the server/],
];

const alertsText = () =>
  screen
    .queryAllByRole("alert")
    .map((a) => a.textContent ?? "")
    .join(" | ");

describe.each(Object.entries(FORMS))("%s form", (_, spec) => {
  it("sends what was entered in exactly one request", async () => {
    const { writes, submit } = await openForm(spec, () => spec.reply);
    await userEvent.click(submit());
    await waitFor(() => expect(writes()).toHaveLength(1));
    if (spec.body) expect(writes()[0]?.body).toMatchObject(spec.body);
  });

  it("sends nothing more when clicked again while waiting", async () => {
    let release: (() => void) | null = null;
    const { writes, submit } = await openForm(
      spec,
      () =>
        new Promise((resolve) => {
          release = () => resolve(spec.reply);
        }) as ReturnType<Handler>,
    );
    await userEvent.click(submit());
    await waitFor(() => expect(writes()).toHaveLength(1));
    const button = scope().queryByRole("button", { name: spec.submit });
    if (button) {
      expect(button).toBeDisabled();
      await userEvent.click(button);
    }
    expect(writes()).toHaveLength(1);
    (release as unknown as () => void)();
    await waitFor(() => expect(screen.queryByRole("button", { busy: true })).toBeNull());
  });

  it("shows each kind of failure and keeps what was typed", async () => {
    let failure: Handler = () => [500, {}];
    const { writes, submit } = await openForm(spec, (b, u) => failure(b, u));
    const kept = () => spec.keptField?.() ?? field(spec.kept);
    const typed = kept().value;
    for (const [kind, fail, says] of FAILURES) {
      failure = fail;
      const before = writes().length;
      await userEvent.click(submit());
      await waitFor(() => expect(writes()).toHaveLength(before + 1));
      await waitFor(() => expect(alertsText()).toMatch(says), { timeout: 2000 }).catch(() => {
        throw new Error(`${kind}: alerts read "${alertsText()}"`);
      });
      expect(kept().value).toBe(typed);
    }
  });
});
