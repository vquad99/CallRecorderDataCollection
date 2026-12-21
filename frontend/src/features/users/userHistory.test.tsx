// Requirements: USER-001, SEC-001
// A person's tasks and activity on their page under Users (D-214).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, renderAt, signedInAs } from "../../test/fakeApi";
import { partWords } from "./UserHistory";

afterEach(() => vi.unstubAllGlobals());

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

const task = (i: number, more: object = {}) => ({
  task_id: `t${i}`,
  task_code: `T00000${i}`,
  project_id: "p1",
  project_code: "PRJ0011",
  project_name: "Konkani",
  recording_mode: "FACE_TO_FACE",
  status: "APPROVED",
  parts: ["MODERATOR", "STATUS_CHANGED"],
  assigned_now: true,
  last_at: "2026-12-18T10:00:00Z",
  ...more,
});

const entry = (i: number, action: string, entity_type: string, entity_id: string | null) => ({
  id: `a${i}`,
  created_at: "2026-12-18T10:00:00Z",
  actor_email: PERSON.email,
  action,
  entity_type,
  entity_id,
  project_id: null,
  before: null,
  after: null,
  ip: null,
  request_id: null,
});

describe("a person's tasks and activity (D-214)", () => {
  it("lists the tasks they worked on and what they did, a page at a time", async () => {
    const { calls } = fakeApi(
      signedInAs(["users.manage", "audit.view"], {
        "GET /api/v1/users/u1": () => [200, PERSON],
        "GET /api/v1/users/u1/tasks": (_b, url) => {
          const page = Number(url.searchParams.get("page"));
          const items =
            page === 1 ? [task(1)] : [task(2, { assigned_now: false, parts: ["MODERATOR"] })];
          return [200, { items, total: 26, page, page_size: 25 }];
        },
        "GET /api/v1/audit-logs": () => [
          200,
          {
            items: [
              entry(1, "auth.login", "user", "u1"),
              entry(2, "recording.started", "task", "t1"),
            ],
            total: 2,
            page: 1,
            page_size: 25,
          },
        ],
      }),
    );
    renderAt("/admin/users/u1");

    const tasks = await screen.findByRole("region", { name: "Tasks" });
    const link = await within(tasks).findByRole("link", { name: "T000001" });
    expect(link).toHaveAttribute("href", "/tasks/t1");
    expect(within(tasks).getByText("Konkani")).toBeInTheDocument();
    expect(within(tasks).getByText("Moderator (now) · Changed the status")).toBeInTheDocument();
    expect(within(tasks).getByText("Approved")).toBeInTheDocument();
    // Two lists on one page: each paging bar has its own name.
    const pages = within(tasks).getByRole("navigation", { name: "Pages of tasks" });
    await userEvent.click(within(pages).getByRole("button", { name: "Next" }));
    expect(await within(tasks).findByText("Moderator (before)")).toBeInTheDocument();

    const activity = screen.getByRole("region", { name: "Activity" });
    expect(await within(activity).findByText("Signed in")).toBeInTheDocument();
    expect(
      within(activity).getByRole("navigation", { name: "Pages of activity" }),
    ).toBeInTheDocument();
    expect(within(activity).getByText("Recordings: Started")).toBeInTheDocument();
    expect(within(activity).getByRole("link", { name: "Task" })).toHaveAttribute(
      "href",
      "/tasks/t1",
    );
    // Only this person's entries are asked for.
    await waitFor(() =>
      expect(calls.some((c) => c.path.startsWith("/api/v1/audit-logs?actor_id=u1"))).toBe(true),
    );
  });

  it("says so when they have done nothing yet", async () => {
    fakeApi(
      signedInAs(["users.manage", "audit.view"], {
        "GET /api/v1/users/u1": () => [200, PERSON],
        "GET /api/v1/users/u1/tasks": () => [200, { items: [], total: 0, page: 1, page_size: 25 }],
        "GET /api/v1/audit-logs": () => [200, { items: [], total: 0, page: 1, page_size: 25 }],
      }),
    );
    renderAt("/admin/users/u1");
    expect(await screen.findByText("No tasks yet.")).toBeInTheDocument();
    expect(await screen.findByText("No activity yet.")).toBeInTheDocument();
  });

  it("puts their part in words", () => {
    expect(partWords({ parts: ["CREATED"], assigned_now: false })).toBe("Created");
    expect(
      partWords({ parts: ["CREATED", "MODERATOR", "STATUS_CHANGED"], assigned_now: true }),
    ).toBe("Created · Moderator (now) · Changed the status");
    expect(partWords({ parts: ["QC_EXECUTIVE"], assigned_now: false })).toBe(
      "QC executive (before)",
    );
    expect(partWords({ parts: ["STATUS_CHANGED"], assigned_now: false })).toBe(
      "Changed the status",
    );
  });
});
