// A moderator's own participants and tasks (D-174): they list and add the people they added, and
// make tasks from them for themself; the work on many at once, the documents, the edits and the
// choice of moderator stay with the people who manage participants and tasks.
// Requirements: PART-001, TASK-001, ROLE-008
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeApi, renderAt, signedInAs } from "../../test/fakeApi";
import { PARTICIPANT, PARTICIPANT_B, PROJECT } from "../../test/world";

const MODERATOR = [
  "projects.view",
  "participants.view",
  "participants.add_own",
  "tasks.view",
  "tasks.create_own",
  "dashboard.view",
];
const wait = { timeout: 5000 };
const page = <T,>(items: T[]) => ({ items, total: items.length, page: 1, page_size: 100 });

describe("a moderator's own participants (D-174)", () => {
  it("lists the people they added and adds more, without the admins' tools", async () => {
    const { calls } = fakeApi(
      signedInAs(MODERATOR, {
        "GET /api/v1/projects": () => [200, page([PROJECT])],
        "GET /api/v1/projects/p1": () => [200, PROJECT],
        // An admin of the project allowed this moderator to add people (D-183).
        "GET /api/v1/projects/p1/participants": () => [
          200,
          { ...page([PARTICIPANT]), can_add: true },
        ],
      }),
    );
    renderAt("/participants");
    const nav = await screen.findByRole("navigation", { name: "Main" }, wait);
    expect(within(nav).getByRole("link", { name: "Participants" })).toBeInTheDocument();
    await userEvent.selectOptions(await screen.findByLabelText("Project"), "p1");
    expect(
      screen.getByText(
        "The people you added, project by project. Only you and the project's admins see them.",
      ),
    ).toBeInTheDocument();
    const row = (await screen.findByText(PARTICIPANT.participant_code)).closest(
      "tr",
    ) as HTMLElement;
    expect(within(row).getByRole("button", { name: "View" })).toBeInTheDocument();
    for (const name of ["Edit", "Documents", "Consent history", "Email consent form again"])
      expect(within(row).queryByRole("button", { name })).toBeNull();
    expect(within(row).queryByRole("checkbox")).toBeNull();
    expect(screen.queryByRole("button", { name: "Add many" })).toBeNull();
    // Adding someone asks no scans: those come with the task (D-174).
    await userEvent.click(screen.getByRole("button", { name: "Add participant" }));
    const form = await screen.findByRole("dialog", { name: "Add participant" });
    expect(within(form).queryByText("Documents")).toBeNull();
    expect(within(form).queryByLabelText(/Signed consent form/)).toBeNull();
    expect(calls.some((c) => c.path.includes("/documents"))).toBe(false);
  });

  it("adds nobody where an admin has not allowed it (D-183)", async () => {
    fakeApi(
      signedInAs(MODERATOR, {
        "GET /api/v1/projects": () => [200, page([PROJECT])],
        "GET /api/v1/projects/p1": () => [200, PROJECT],
        "GET /api/v1/projects/p1/participants": () => [
          200,
          { ...page([PARTICIPANT]), can_add: false },
        ],
      }),
    );
    renderAt("/participants");
    await userEvent.selectOptions(await screen.findByLabelText("Project", {}, wait), "p1");
    expect(
      await screen.findByText(/An admin of this project has not allowed you to add participants/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add participant" })).toBeNull();
    // The people they added before are still theirs.
    expect(screen.getByText(PARTICIPANT.participant_code)).toBeInTheDocument();
  });

  it("keeps the page from someone with neither permission", async () => {
    fakeApi(signedInAs(["projects.view", "tasks.view"]));
    renderAt("/participants");
    expect(await screen.findByText("No access", {}, wait)).toBeInTheDocument();
  });
});

describe("a moderator's own tasks (D-174)", () => {
  it("makes a task from their own people, theirs at once: no moderator to choose", async () => {
    const proj = { ...PROJECT, allows_telephony: false, allows_face_to_face: true };
    const people = [
      { ...PARTICIPANT, consent_status: "GIVEN" },
      { ...PARTICIPANT_B, consent_status: "GIVEN" },
    ];
    const { calls } = fakeApi(
      signedInAs(MODERATOR, {
        "GET /api/v1/projects": () => [200, page([proj])],
        "GET /api/v1/projects/p1": () => [200, proj],
        // An admin of the project lets this moderator create tasks (D-184).
        "GET /api/v1/projects/p1/participants": () => [
          200,
          { ...page(people), can_create_task: true },
        ],
        "POST /api/v1/tasks": () => [201, { id: "t9", task_code: "T000009" }],
        "GET /api/v1/tasks/t9": () => [404, { error: { code: "NOT_FOUND", message: "" } }],
      }),
    );
    renderAt("/tasks/new");
    await userEvent.selectOptions(
      await screen.findByLabelText("Project (active projects)", {}, wait),
      "p1",
    );
    expect(
      await screen.findByText(
        "The task is yours: it is assigned to you as soon as it is made. Only your own people can be chosen: those you added and those an admin gave you.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Moderator")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Add many tasks" })).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText(/^Participant A/), PARTICIPANT.id);
    await userEvent.selectOptions(screen.getByLabelText(/^Participant B/), PARTICIPANT_B.id);
    await userEvent.click(screen.getByRole("button", { name: "Create task" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const sent = calls.find((c) => c.method === "POST")?.body as Record<string, unknown>;
    expect(sent).toMatchObject({
      project_id: "p1",
      participant_a_id: PARTICIPANT.id,
      participant_b_id: PARTICIPANT_B.id,
    });
    expect(sent).not.toHaveProperty("moderator_id");
    // The project's team is for the people who assign tasks: never asked here.
    expect(calls.some((c) => c.path.endsWith("/members"))).toBe(false);
  });

  it("creates nothing where an admin has not allowed it (D-184)", async () => {
    const proj = { ...PROJECT, allows_telephony: false, allows_face_to_face: true };
    const people = [
      { ...PARTICIPANT, consent_status: "GIVEN" },
      { ...PARTICIPANT_B, consent_status: "GIVEN" },
    ];
    fakeApi(
      signedInAs(MODERATOR, {
        "GET /api/v1/projects": () => [200, page([proj])],
        "GET /api/v1/projects/p1": () => [200, proj],
        "GET /api/v1/projects/p1/participants": () => [
          200,
          { ...page(people), can_create_task: false },
        ],
      }),
    );
    renderAt("/tasks/new");
    await userEvent.selectOptions(
      await screen.findByLabelText("Project (active projects)", {}, wait),
      "p1",
    );
    expect(
      await screen.findByText(/An admin of this project has not allowed you to create tasks/),
    ).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText(/^Participant A/), PARTICIPANT.id);
    await userEvent.selectOptions(screen.getByLabelText(/^Participant B/), PARTICIPANT_B.id);
    expect(screen.getByRole("button", { name: "Create task" })).toBeDisabled();
  });

  it("sends a moderator with too few people to their own Participants page", async () => {
    const proj = { ...PROJECT, allows_telephony: false, allows_face_to_face: true };
    fakeApi(
      signedInAs(MODERATOR, {
        "GET /api/v1/projects": () => [200, page([proj])],
        "GET /api/v1/projects/p1": () => [200, proj],
        "GET /api/v1/projects/p1/participants": () => [
          200,
          page([{ ...PARTICIPANT, consent_status: "GIVEN" }]),
        ],
      }),
    );
    renderAt("/tasks/new");
    await userEvent.selectOptions(
      await screen.findByLabelText("Project (active projects)", {}, wait),
      "p1",
    );
    expect(
      await screen.findByText(/You have only 1 participant in this project\. A task needs two\./),
    ).toBeInTheDocument();
    // The project's own Participants tab is for the people who manage participants.
    expect(screen.getByRole("link", { name: "Add your participants" })).toHaveAttribute(
      "href",
      "/participants",
    );
  });
});
