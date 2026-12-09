// The in-app Guide page (D-197): docs/USER_GUIDE.md read at run time and shown by role. A person
// sees their own roles' guides (admins every role's, helpers the participant's page too), the
// chosen one in the address, a search that keeps the sections holding every word, and a link to
// try the work on the Practice page.
// Requirements: ROLE-011, FND-018, FND-020
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../../auth/AuthContext";
import { fakeApi, ME, signedInAs } from "../../test/fakeApi";
import { GUIDE_URL, GuidePage } from "./GuidePage";

const GUIDE = readFileSync("public/guide/user-guide.md", "utf8");

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** Signed in with these roles; the guide's file answers as `guide` says. */
function serve(roles: string[], guide: () => Response = () => new Response(GUIDE)) {
  const api = fakeApi(
    signedInAs([], { "GET /api/v1/auth/me": () => [200, { ...ME, roles, permissions: [] }] }),
  );
  const guideFile = vi.fn(guide);
  vi.stubGlobal("fetch", (input: string, init?: RequestInit) =>
    new URL(input, "http://localhost").pathname === GUIDE_URL
      ? Promise.resolve(guideFile())
      : api.fetchMock(input, init),
  );
  return guideFile;
}

function renderGuide(path = "/guide") {
  const router = createMemoryRouter(
    [
      { path: "/guide", element: <GuidePage /> },
      { path: "/practice", element: <p>Practice page</p> },
    ],
    { initialEntries: [path] },
  );
  render(
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>,
  );
  return router;
}

const heading = (name: string, level = 2) => screen.queryByRole("heading", { level, name });
const roleTabs = () =>
  within(screen.getByRole("navigation", { name: "Guide for" }))
    .getAllByRole("link")
    .map((l) => l.textContent);
const currentTab = () =>
  within(screen.getByRole("navigation", { name: "Guide for" }))
    .getAllByRole("link")
    .find((l) => l.getAttribute("aria-current") === "page")?.textContent;

describe("the guide by role", () => {
  it("shows a moderator the moderator's sections and not the Super Admin's", async () => {
    serve(["MODERATOR"]);
    renderGuide();
    expect(await screen.findByRole("heading", { level: 1, name: "Guide" })).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "7. Moderator: recording" }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(heading("7a. Moderator: phone calls")).toBeInTheDocument();
    expect(heading("1. Who does what")).toBeInTheDocument();
    expect(heading("12. Problems and fixes")).toBeInTheDocument();
    expect(heading("4. Super Admin")).toBeNull();
    expect(heading("Users", 3)).toBeNull();
    expect(heading("6. Project Admin: tasks")).toBeNull();
    expect(heading("10. Participant: the private page")).toBeNull();
    // Their own guide and the participant's page, which they help with.
    expect(roleTabs()).toEqual(["Moderator", "Participant"]);
    expect(currentTab()).toBe("Moderator");
    // The contents list the same sections, as links to them.
    const contents = screen.getByRole("navigation", { name: "Contents" });
    const link = within(contents).getByRole("link", { name: "7. Moderator: recording" });
    expect(link).toHaveAttribute("href", "#guide-7-moderator-recording");
    expect(document.getElementById("guide-7-moderator-recording")).toHaveTextContent(
      "7. Moderator: recording",
    );
    expect(within(contents).queryByRole("link", { name: "Users" })).toBeNull();
    // The steps a recording goes through, drawn from the guide's diagram.
    expect(screen.getByRole("list", { name: "Steps in order" })).toHaveTextContent(
      /Draft.*Approved/,
    );
  });

  it("lets a Super Admin switch to the participant's guide, kept in the address", async () => {
    serve(["SUPER_ADMIN"]);
    const router = renderGuide();
    expect(await screen.findByRole("heading", { name: "Users", level: 3 })).toBeInTheDocument();
    expect(roleTabs()).toEqual([
      "Super Admin",
      "Project Admin",
      "Moderator",
      "QC Executive",
      "SQC",
      "Client Viewer",
      "Participant",
    ]);
    expect(currentTab()).toBe("Super Admin");
    expect(screen.queryByRole("link", { name: /Try it in Practice/ })).toBeNull();

    await userEvent.click(screen.getByRole("link", { name: "Participant" }));
    expect(
      await screen.findByRole("heading", { name: "10. Participant: the private page" }),
    ).toBeInTheDocument();
    expect(router.state.location.search).toBe("?role=PARTICIPANT");
    expect(currentTab()).toBe("Participant");
    expect(heading("Users", 3)).toBeNull();
    expect(heading("Check your camera and microphone", 3)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Try it in Practice/ })).toHaveAttribute(
      "href",
      "/practice?role=PARTICIPANT",
    );
  });

  it("opens the role named in the address, and ignores one the person may not read", async () => {
    serve(["SUPER_ADMIN"]);
    renderGuide("/guide?role=QC_EXECUTIVE");
    expect(
      await screen.findByRole("heading", { name: "8. QC Executive: checking a recording" }),
    ).toBeInTheDocument();
    expect(currentTab()).toBe("QC Executive");
    expect(heading("Users", 3)).toBeNull();
  });

  it("does not let a moderator open the Super Admin's guide from the address", async () => {
    serve(["MODERATOR"]);
    renderGuide("/guide?role=SUPER_ADMIN");
    expect(
      await screen.findByRole("heading", { name: "7. Moderator: recording" }),
    ).toBeInTheDocument();
    expect(currentTab()).toBe("Moderator");
    expect(heading("Users", 3)).toBeNull();
  });

  it("shows no tabs to someone with one guide to read", async () => {
    serve(["CLIENT_VIEWER"]);
    renderGuide();
    expect(
      await screen.findByRole("heading", { name: "9. Client Viewer: progress" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Guide for" })).toBeNull();
    expect(screen.queryByRole("link", { name: /Try it in Practice/ })).toBeNull();
  });
});

describe("find in guide and Practice", () => {
  it("keeps only the sections holding every word, and says when none does", async () => {
    serve(["MODERATOR"]);
    renderGuide();
    await screen.findByRole("heading", { name: "7. Moderator: recording" });
    const find = screen.getByRole("searchbox", { name: "Find in guide" });

    await userEvent.type(find, "FETCHING the  Recording");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("1 section matches."));
    expect(heading("7a. Moderator: phone calls")).toBeInTheDocument();
    expect(heading("7. Moderator: recording")).toBeNull();
    expect(heading("1. Who does what")).toBeNull();

    await userEvent.clear(find);
    await userEvent.type(find, "speaker ID digit");
    await waitFor(() => expect(heading("7. Moderator: recording")).toBeInTheDocument());
    expect(heading("7a. Moderator: phone calls")).toBeInTheDocument();
    expect(heading("12. Problems and fixes")).toBeNull();

    await userEvent.type(find, " zzqx");
    expect(await screen.findByRole("heading", { name: "No section matches" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Contents" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Clear the search" }));
    expect(find).toHaveValue("");
    expect(
      await screen.findByRole("heading", { name: "12. Problems and fixes" }),
    ).toBeInTheDocument();
  });

  it("links the moderator, QC, SQC and participant guides to the Practice page for that role", async () => {
    serve(["QC_EXECUTIVE", "SQC"]);
    renderGuide();
    const practice = await screen.findByRole("link", { name: /Try it in Practice/ });
    expect(practice).toHaveAttribute("href", "/practice?role=QC_EXECUTIVE");
    await userEvent.click(screen.getByRole("link", { name: "SQC" }));
    await waitFor(() =>
      expect(screen.getByRole("link", { name: /Try it in Practice/ })).toHaveAttribute(
        "href",
        "/practice?role=SQC",
      ),
    );
    await userEvent.click(screen.getByRole("link", { name: /Try it in Practice/ }));
    expect(await screen.findByText("Practice page")).toBeInTheDocument();
  });
});

describe("loading the guide", () => {
  it("says when the guide could not be loaded, and Try again loads it", async () => {
    let fail = true;
    const guideFile = serve(["MODERATOR"], () =>
      fail ? new Response("Not found", { status: 404 }) : new Response(GUIDE),
    );
    renderGuide();
    expect(
      await screen.findByRole("heading", { name: "The guide could not be loaded" }),
    ).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("heading", { name: "7. Moderator: recording" }),
    ).toBeInTheDocument();
    expect(guideFile).toHaveBeenCalledTimes(2);
  });

  it("does not take the application's own page for the guide", async () => {
    serve(
      ["MODERATOR"],
      () =>
        new Response("<!doctype html><title>App</title>", {
          headers: { "content-type": "text/html" },
        }),
    );
    renderGuide();
    expect(
      await screen.findByRole("heading", { name: "The guide could not be loaded" }),
    ).toBeInTheDocument();
  });
});
