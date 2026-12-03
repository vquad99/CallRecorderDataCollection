// An admin approves the people a moderator adds, where the project asks it (D-177): such a person
// is marked as waiting, the admins list only them and approve them, the moderator is told at Add,
// and New task greys them out until then.
// Requirements: PART-001, PART-016, TASK-001, ROLE-008
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeApi, renderAt, signedInAs } from "../../test/fakeApi";
import {
  ALL_PERMISSIONS,
  PARTICIPANT,
  PARTICIPANT_B,
  PROJECT,
  worldHandlers,
} from "../../test/world";

const ASKS = { ...PROJECT, moderator_participants_need_approval: true };
const WAITING = { ...PARTICIPANT_B, waiting_approval: true };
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

describe("approving a moderator's people (D-177)", () => {
  it("marks who waits, lists only them, and approves them", async () => {
    const { calls } = fakeApi(
      signedInAs(ALL_PERMISSIONS, {
        "GET /api/v1/projects": () => [200, page([ASKS])],
        "GET /api/v1/projects/p1": () => [200, ASKS],
        "GET /api/v1/projects/p1/participants": () => [200, page([PARTICIPANT, WAITING])],
        "POST /api/v1/projects/p1/participants/b1/approve": () => [
          200,
          { ...WAITING, waiting_approval: false },
        ],
      }),
    );
    renderAt("/participants");
    await userEvent.selectOptions(await screen.findByLabelText("Project", {}, wait), "p1");
    const row = (await screen.findByText(WAITING.participant_code)).closest("tr") as HTMLElement;
    expect(within(row).getByText("Waiting for approval")).toBeInTheDocument();
    const other = screen.getByText(PARTICIPANT.participant_code).closest("tr") as HTMLElement;
    expect(within(other).queryByText("Waiting for approval")).toBeNull();
    expect(within(other).queryByRole("button", { name: "Approve" })).toBeNull();
    await userEvent.click(screen.getByLabelText("Waiting for approval only"));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.path.startsWith("/api/v1/projects/p1/participants?") &&
            c.path.includes("waiting=true"),
        ),
      ).toBe(true),
    );
    // The list is drawn again with only them.
    const shown = (await screen.findByText(WAITING.participant_code)).closest("tr") as HTMLElement;
    await userEvent.click(within(shown).getByRole("button", { name: "Approve" }));
    expect(
      await screen.findByText(`${WAITING.participant_code} approved: tasks can be made with them.`),
    ).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/b1/approve"))).toBe(true);
  }, 20000);

  it("approves them on the project's Participants tab too", async () => {
    const { calls } = fakeApi(
      signedInAs(ALL_PERMISSIONS, {
        ...worldHandlers(),
        "GET /api/v1/projects/p1": () => [200, ASKS],
        "GET /api/v1/projects/p1/participants": () => [200, page([PARTICIPANT, WAITING])],
        "POST /api/v1/projects/p1/participants/b1/approve": () => [
          200,
          { ...WAITING, waiting_approval: false },
        ],
      }),
    );
    renderAt("/projects/p1/participants");
    const row = (await screen.findByText(WAITING.participant_code, {}, wait)).closest(
      "tr",
    ) as HTMLElement;
    expect(within(row).getByText("Waiting for approval")).toBeInTheDocument();
    await userEvent.click(within(row).getByRole("button", { name: "Approve" }));
    expect(
      await screen.findByText(`${WAITING.participant_code} approved: tasks can be made with them.`),
    ).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/b1/approve"))).toBe(true);
  }, 20000);

  it("offers no filter where the project does not ask", async () => {
    fakeApi(
      signedInAs(ALL_PERMISSIONS, {
        "GET /api/v1/projects": () => [200, page([PROJECT])],
        "GET /api/v1/projects/p1": () => [200, PROJECT],
        "GET /api/v1/projects/p1/participants": () => [200, page([PARTICIPANT])],
      }),
    );
    renderAt("/participants");
    await userEvent.selectOptions(await screen.findByLabelText("Project", {}, wait), "p1");
    expect(await screen.findByText(PARTICIPANT.participant_code)).toBeInTheDocument();
    expect(screen.queryByLabelText("Waiting for approval only")).toBeNull();
  });

  it("shows the moderator who waits, with no Approve and no filter", async () => {
    fakeApi(
      signedInAs(MODERATOR, {
        "GET /api/v1/projects": () => [200, page([ASKS])],
        "GET /api/v1/projects/p1": () => [200, ASKS],
        "GET /api/v1/projects/p1/participants": () => [200, page([WAITING])],
      }),
    );
    renderAt("/participants");
    await userEvent.selectOptions(await screen.findByLabelText("Project", {}, wait), "p1");
    const row = (await screen.findByText(WAITING.participant_code)).closest("tr") as HTMLElement;
    expect(within(row).getByText("Waiting for approval")).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByLabelText("Waiting for approval only")).toBeNull();
  });

  it("greys out on New task someone who waits", async () => {
    const proj = { ...ASKS, allows_telephony: false, allows_face_to_face: true };
    const people = [
      { ...PARTICIPANT, consent_status: "GIVEN" },
      { ...WAITING, consent_status: "GIVEN" },
    ];
    fakeApi(
      signedInAs(MODERATOR, {
        "GET /api/v1/projects": () => [200, page([proj])],
        "GET /api/v1/projects/p1": () => [200, proj],
        "GET /api/v1/projects/p1/participants": () => [200, page(people)],
      }),
    );
    renderAt("/tasks/new");
    await userEvent.selectOptions(
      await screen.findByLabelText("Project (active projects)", {}, wait),
      "p1",
    );
    await screen.findByText("(the project's type)");
    const options = within(screen.getByLabelText("Participant A"))
      .getAllByRole("option")
      .slice(1)
      .map((o) => [o.textContent, (o as HTMLOptionElement).disabled]);
    const label = (p: typeof PARTICIPANT) => `${p.participant_code} ${p.display_label}`;
    expect(options).toEqual([
      [label(PARTICIPANT), false],
      [`${label(WAITING)} – waiting for an admin's approval`, true],
    ]);
  });
});
