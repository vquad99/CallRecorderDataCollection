// Requirements: TASK-005, PART-008, USER-006, SEC-001
// The Tasks, Participants and user pages as files (D-216, the owner's request): Excel or CSV,
// made by the server under the page's filters; only for the people the server lets download.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, renderAt, signedInAs, type Handler } from "../../test/fakeApi";
import { ALL_PERMISSIONS, worldHandlers } from "../../test/world";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const wait = { timeout: 5000 };

/** Downloads land here (the names the files are saved under) instead of the browser. */
function catchDownloads(): string[] {
  vi.stubGlobal(
    "URL",
    Object.assign(URL, { createObjectURL: () => "blob:file", revokeObjectURL: () => {} }),
  );
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(this.download);
  });
  return saved;
}

const file =
  (name: string): Handler =>
  () => [200, "x", { "content-disposition": `attachment; filename="${name}"` }];

const TASK = {
  id: "t1",
  task_code: "T000001",
  project_id: "p1",
  recording_mode: "TELEPHONY",
  status: "ASSIGNED",
  priority: "HIGH",
  due_at: null,
  participant_a_code: "P000001",
  participant_b_code: "P000002",
  moderator_name: "Mona",
};
const tasksPage = (items: object[] = [TASK]): Record<string, Handler> => ({
  "GET /api/v1/projects": () => [
    200,
    { items: [{ id: "p1", code: "VOICE" }], total: 1, page: 1, page_size: 100 },
  ],
  "GET /api/v1/tasks": () => [200, { items, total: items.length, page: 1, page_size: 25 }],
});

describe("the task list as a file (D-216)", () => {
  it("downloads every task under the page's filters, before New task", async () => {
    const saved = catchDownloads();
    const { calls } = fakeApi(
      signedInAs(["tasks.view", "tasks.assign"], {
        ...tasksPage(),
        "GET /api/v1/tasks/export": file("tasks_20261221.xlsx"),
      }),
    );
    renderAt("/tasks?status=ASSIGNED&project=p1");
    await screen.findByRole("link", { name: "T000001" });
    const header = screen.getByRole("heading", { level: 1, name: "Tasks" }).closest(".page-header");
    // The main button last (D-159).
    expect(
      within(header as HTMLElement)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Export Excel", "Export CSV"]);
    expect(within(header as HTMLElement).getByRole("link", { name: "New task" })).toBeVisible();

    await userEvent.click(screen.getByRole("button", { name: "Export Excel" }));
    await waitFor(() => expect(saved).toEqual(["tasks_20261221.xlsx"]));
    await userEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saved).toHaveLength(2));
    expect(
      calls.filter((c) => c.path.startsWith("/api/v1/tasks/export")).map((c) => c.path),
    ).toEqual([
      "/api/v1/tasks/export?project_id=p1&status=ASSIGNED&format=xlsx",
      "/api/v1/tasks/export?project_id=p1&status=ASSIGNED&format=csv",
    ]);
  });

  it("says why a download failed", async () => {
    catchDownloads();
    fakeApi(
      signedInAs(["tasks.view", "tasks.assign"], {
        ...tasksPage(),
        "GET /api/v1/tasks/export": () => [
          403,
          { error: { code: "FORBIDDEN", message: "Not allowed here", request_id: "r1" } },
        ],
      }),
    );
    renderAt("/tasks");
    await userEvent.click(await screen.findByRole("button", { name: "Export CSV" }));
    expect(await screen.findByText(/Not allowed here/)).toBeInTheDocument();
  });

  it("offers nothing to a moderator, whose list holds only their own tasks", async () => {
    fakeApi(signedInAs(["tasks.view"], tasksPage()));
    renderAt("/tasks");
    await screen.findByRole("link", { name: "T000001" });
    expect(screen.queryByRole("button", { name: "Export Excel" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Export CSV" })).toBeNull();
  });
});

describe("a project's participants as a file (D-216)", () => {
  it("waits for a project, then downloads its participants' details", async () => {
    const saved = catchDownloads();
    const { calls } = fakeApi(
      signedInAs(ALL_PERMISSIONS, {
        ...worldHandlers(),
        "GET /api/v1/projects/p1/participants/export/details": file(
          "participants_HINDI_20261221.csv",
        ),
      }),
    );
    renderAt("/participants");
    const csv = await screen.findByRole("button", { name: "Export CSV" }, wait);
    expect(csv).toBeDisabled();
    expect(screen.getByRole("button", { name: "Export Excel" })).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Project"), "p1");
    await waitFor(() => expect(csv).toBeEnabled());
    await userEvent.click(csv);
    await waitFor(() => expect(saved).toEqual(["participants_HINDI_20261221.csv"]));
    expect(calls.map((c) => c.path)).toContain(
      "/api/v1/projects/p1/participants/export/details?format=csv",
    );
  });

  it("offers nothing to a moderator", async () => {
    fakeApi(
      signedInAs(
        ALL_PERMISSIONS.filter((p) => p !== "participants.manage"),
        worldHandlers(),
      ),
    );
    renderAt("/participants");
    await screen.findByLabelText("Project", {}, wait);
    expect(screen.queryByRole("button", { name: "Export CSV" })).toBeNull();
  });
});

const PERSON = {
  id: "u1",
  email: "sona@example.org",
  display_name: "Sona",
  status: "ACTIVE",
  roles: ["MODERATOR"],
  mfa_enabled: false,
  password_set: true,
  last_login_at: null,
  created_at: "2026-11-09T00:00:00Z",
};
const WORKED = {
  task_id: "t1",
  task_code: "T000001",
  project_id: "p1",
  project_code: "PRJ0011",
  project_name: "Konkani",
  recording_mode: "FACE_TO_FACE",
  status: "APPROVED",
  parts: ["MODERATOR"],
  assigned_now: true,
  last_at: "2026-12-18T10:00:00Z",
};
const ENTRY = {
  id: "a1",
  created_at: "2026-12-18T10:00:00Z",
  actor_email: PERSON.email,
  action: "auth.login",
  entity_type: "user",
  entity_id: "u1",
  project_id: null,
  before: null,
  after: null,
  ip: null,
  request_id: null,
};
/** A list of one item, or none. */
const one =
  (item: object): Handler =>
  () => [200, { items: [item], total: 1, page: 1, page_size: 25 }];
const none: Handler = () => [200, { items: [], total: 0, page: 1, page_size: 25 }];

describe("a person's tasks and activity as files (D-216)", () => {
  it("downloads all their tasks and all their activity, each from its own card", async () => {
    const saved = catchDownloads();
    const { calls } = fakeApi(
      signedInAs(["users.manage", "audit.view"], {
        "GET /api/v1/users/u1": () => [200, PERSON],
        "GET /api/v1/users/u1/tasks": one(WORKED),
        "GET /api/v1/audit-logs": one(ENTRY),
        "GET /api/v1/users/u1/tasks/export": file("tasks_Sona_20261221.xlsx"),
        "GET /api/v1/audit-logs/export": file("activity_20261221.csv"),
      }),
    );
    renderAt("/admin/users/u1");
    const tasks = await screen.findByRole("region", { name: "Tasks" });
    // Two pairs on one page: each button says which list it downloads.
    await userEvent.click(
      await within(tasks).findByRole("button", { name: "Export Excel of their tasks" }),
    );
    await waitFor(() => expect(saved).toEqual(["tasks_Sona_20261221.xlsx"]));
    const activity = screen.getByRole("region", { name: "Activity" });
    await userEvent.click(
      await within(activity).findByRole("button", { name: "Export CSV of their activity" }),
    );
    await waitFor(() => expect(saved).toHaveLength(2));
    const paths = calls.map((c) => c.path);
    expect(paths).toContain("/api/v1/users/u1/tasks/export?format=xlsx");
    expect(paths).toContain("/api/v1/audit-logs/export?actor_id=u1&format=csv");
  });

  it("offers no file of an empty list", async () => {
    fakeApi(
      signedInAs(["users.manage", "audit.view"], {
        "GET /api/v1/users/u1": () => [200, PERSON],
        "GET /api/v1/users/u1/tasks": none,
        "GET /api/v1/audit-logs": none,
      }),
    );
    renderAt("/admin/users/u1");
    expect(await screen.findByText("No tasks yet.")).toBeInTheDocument();
    expect(await screen.findByText("No activity yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Export/ })).toBeNull();
  });
});
