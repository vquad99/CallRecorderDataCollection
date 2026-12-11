// Practice mode on the page (D-198): every request to the server is answered inside the browser,
// nothing else leaves it, the real screens show the sample work with the practice bar, and the
// Practice page offers each person the roles they may practise.
// Requirements: ROLE-011, SEC-007, FND-021
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fakeApi, renderAt, signedInAs } from "../../test/fakeApi";
import { installPractice } from "./install";
import { endPractice, setPracticeRoleForTests, type PracticeRole } from "./mode";
import { practiceRolesFor, startPractice } from "./roles";

const realFetch = window.fetch;
const realSocket = window.WebSocket;

afterEach(() => {
  setPracticeRoleForTests(null);
  window.fetch = realFetch;
  Object.defineProperty(window, "WebSocket", {
    value: realSocket,
    configurable: true,
    writable: true,
  });
  window.sessionStorage.clear();
});

/** Practice as `role` on this page, with a stand-in for the network that must stay unused for
 * the platform's addresses. */
function practising(role: PracticeRole) {
  const network = vi.fn(async () => new Response("static file"));
  window.fetch = network as unknown as typeof fetch;
  setPracticeRoleForTests(role);
  const backend = installPractice(role);
  return { network, backend };
}

describe("while practising", () => {
  it("answers the platform's requests inside the browser and sends nothing to the server", async () => {
    const { network } = practising("MODERATOR");
    const me = await fetch("/api/v1/auth/me");
    expect(((await me.json()) as { roles: string[] }).roles).toEqual(["MODERATOR"]);
    await fetch("https://dubdesk.live/api/v1/tasks", { method: "POST", body: "{}" });
    await fetch("/health/ready");
    expect(network).not.toHaveBeenCalled();
  });

  it("refuses other sites and opens no live connection", async () => {
    const { network } = practising("MODERATOR");
    await expect(fetch("https://example.org/anything")).rejects.toThrow(/nothing to other sites/);
    expect(() => new WebSocket("wss://amber.txcontact.com/agent")).toThrow(/no live connection/);
    // The page's own files still load, without the person's cookies.
    await fetch("/practice/sample-conversation.wav");
    expect(network).toHaveBeenCalledTimes(1);
    expect(network).toHaveBeenCalledWith(
      "/practice/sample-conversation.wav",
      expect.objectContaining({ credentials: "omit" }),
    );
    // D-202: nothing else on the site, whatever address the API might be given.
    await expect(fetch("/backend/api/v1/tasks")).rejects.toThrow(/only the page's own files/);
    await expect(fetch("/guide/user-guide.md", { method: "POST" })).rejects.toThrow(
      /only the page's own files/,
    );
    expect(network).toHaveBeenCalledTimes(1);
  });

  it("shows the practice bar on the sign-in page too (D-202)", async () => {
    const { network } = practising("PARTICIPANT");
    renderAt("/login");
    expect(await screen.findByText(/sample data, nothing is saved or sent/)).toBeInTheDocument();
    expect(network).not.toHaveBeenCalled();
  });

  it("shows the role's real screens with the sample work and the practice bar", async () => {
    const { network } = practising("MODERATOR");
    renderAt("/tasks");
    expect(await screen.findByText("T000211")).toBeInTheDocument();
    expect(screen.getByText("T000212")).toBeInTheDocument();
    const bar = (await screen.findByText(/sample data, nothing is saved or sent/)).closest("div");
    expect(bar).not.toBeNull();
    expect(
      within(bar as HTMLElement).getByRole("button", { name: "Exit practice" }),
    ).toBeInTheDocument();
    // Leaving is ending practice, not signing out.
    expect(screen.getByTitle("Exit practice")).toBeInTheDocument();
    const menu = screen.getByRole("navigation", { name: "Main" });
    expect(within(menu).getByRole("link", { name: /Guide/ })).toBeInTheDocument();
    expect(within(menu).getByRole("link", { name: /Practice/ })).toBeInTheDocument();
    expect(within(menu).queryByRole("link", { name: /Users/ })).toBeNull();
    expect(network).not.toHaveBeenCalled();
  });

  it("opens a task with its people's speaker IDs and the steps still to do", async () => {
    const { backend } = practising("MODERATOR");
    const task = [...backend.world.tasks.values()].find((t) => t.code === "T000211");
    renderAt(`/tasks/${task?.id ?? ""}`);
    expect(await screen.findByRole("heading", { name: /T000211/ })).toBeInTheDocument();
    expect((await screen.findAllByText(/Anita Naik/)).length).toBeGreaterThan(0);
    expect(backend.refused).toEqual([]);
  });
});

describe("the Practice page", () => {
  const signedIn = (roles: string[]) =>
    fakeApi(
      signedInAs([], {
        "GET /api/v1/auth/me": () => [
          200,
          {
            id: "u1",
            email: "a@example.org",
            display_name: "Ada",
            roles,
            permissions: [],
            project_ids: [],
            mfa_enabled: false,
            session_idle_minutes: 10,
          },
        ],
      }),
    );

  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("offers an admin every role, and a moderator theirs and the participant's page", async () => {
    signedIn(["SUPER_ADMIN"]);
    renderAt("/practice");
    expect(
      await screen.findByRole("button", { name: "Practise as Moderator" }),
    ).toBeInTheDocument();
    for (const name of ["QC Executive", "SQC", "Participant"])
      expect(screen.getByRole("button", { name: `Practise as ${name}` })).toBeInTheDocument();
    expect(practiceRolesFor(["MODERATOR"])).toEqual(["MODERATOR", "PARTICIPANT"]);
    expect(practiceRolesFor(["CLIENT_VIEWER"])).toEqual(["PARTICIPANT"]);
  });

  it("starts practice by loading the role's first page, and ends it the same way", async () => {
    const user = userEvent.setup();
    signedIn(["MODERATOR"]);
    const go = vi.fn();
    renderAt("/practice");
    expect(
      await screen.findByRole("button", { name: "Practise as Moderator" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Practise as SQC" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Practise as Moderator" }));
    expect(window.sessionStorage.getItem("ccp-practice")).toBe("MODERATOR");
    startPractice("QC_EXECUTIVE", go);
    expect(go).toHaveBeenLastCalledWith("/tasks");
    startPractice("PARTICIPANT", go);
    expect(go).toHaveBeenLastCalledWith("/portal#practice");
    endPractice(go);
    expect(window.sessionStorage.getItem("ccp-practice")).toBeNull();
    expect(go).toHaveBeenLastCalledWith("/practice");
  });
});
