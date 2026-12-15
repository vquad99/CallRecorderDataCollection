// Participant personal page (D-067). Requirements: PART-013, PART-014
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, renderAt, signedInAs } from "../../test/fakeApi";
import { PORTAL } from "../../test/world";

afterEach(() => vi.unstubAllGlobals());

const PORTAL_AT = "2026-11-09T06:00:00Z";
/** `a` comes before `b` in the page. */
const before = (a: HTMLElement, b: HTMLElement) =>
  Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
const anonymous = {
  "GET /api/v1/auth/csrf": () => [204, null] as [number, unknown],
  "GET /api/v1/auth/me": () =>
    [401, { error: { code: "UNAUTHENTICATED", message: "Sign in" } }] as [number, unknown],
};

describe("participant page", () => {
  it("shows the consent form and sessions, and sends the link secret in a header only", async () => {
    const { fetchMock } = fakeApi({
      ...anonymous,
      "GET /api/v1/portal/me": () => [200, PORTAL],
    });
    renderAt("/portal#secret-link-token-0123456789");
    expect(await screen.findByText("I agree that my voice is recorded.")).toBeInTheDocument();
    expect(screen.getByText("Waiting for your answer")).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "T000001" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Main" })).not.toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([url]) => String(url).includes("/portal/me"));
    expect(String(call?.[0])).not.toContain("secret-link-token");
    expect((call?.[1] as RequestInit).headers).toMatchObject({
      "X-Portal-Token": "secret-link-token-0123456789",
    });
  });

  it("needs the form to be read before agreeing, then shows the date and nothing to change (D-129)", async () => {
    const { calls } = fakeApi({
      ...anonymous,
      "GET /api/v1/portal/me": () => [200, PORTAL],
      "POST /api/v1/portal/consent": () => [
        200,
        { ...PORTAL, consent_status: "GIVEN", consent_at: "2026-11-10T06:00:00Z" },
      ],
    });
    renderAt("/portal#secret-link-token-0123456789");
    const agree = await screen.findByRole("button", { name: "I agree" });
    expect(agree).toBeDisabled();
    expect(screen.getByText(/your answer is final/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("I have read and understood this form"));
    await userEvent.click(agree);
    expect(await screen.findByText("You agreed on 10 Nov 2026.")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByText(/withdraw/i)).not.toBeInTheDocument();
    await waitFor(() =>
      expect(calls.find((c) => c.path === "/api/v1/portal/consent")?.body).toEqual({
        decision: "GIVEN",
      }),
    );
  });

  it("lets someone who did not agree agree later", async () => {
    const refused = { ...PORTAL, consent_status: "REFUSED" as const, consent_at: PORTAL_AT };
    const { calls } = fakeApi({
      ...anonymous,
      "GET /api/v1/portal/me": () => [200, refused],
      "POST /api/v1/portal/consent": () => [200, { ...refused, consent_status: "GIVEN" }],
    });
    renderAt("/portal#secret-link-token-0123456789");
    expect(await screen.findByText("You did not agree")).toBeInTheDocument();
    expect(screen.getByText(/You can still agree\./)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "I do not agree" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("I have read and understood this form"));
    await userEvent.click(screen.getByRole("button", { name: "I agree" }));
    expect(await screen.findByText(/^You agreed on /)).toBeInTheDocument();
    expect(calls.filter((c) => c.path === "/api/v1/portal/consent").map((c) => c.body)).toEqual([
      { decision: "GIVEN" },
    ]);
  });

  it("says a signed form staff uploaded is on file and asks nothing (D-144)", async () => {
    fakeApi({
      ...anonymous,
      "GET /api/v1/portal/me": () => [
        200,
        { ...PORTAL, consent_status: "UPLOADED", consent_at: "2026-11-21T05:00:00Z" },
      ],
    });
    renderAt("/portal#secret-link-token-0123456789");
    expect(
      await screen.findByText(
        "The project team has your signed consent form (received on 21 Nov 2026).",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Signed form received")).toBeInTheDocument();
    expect(screen.queryByText("Waiting for your answer")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByLabelText("I have read and understood this form")).toBeNull();
  });

  it("puts a form still to answer first, where a phone shows it at once (UXW-07)", async () => {
    fakeApi({ ...anonymous, "GET /api/v1/portal/me": () => [200, PORTAL] });
    renderAt("/portal#secret-link-token-0123456789");
    const consent = await screen.findByRole("heading", { name: "Consent form" });
    expect(before(consent, screen.getByRole("heading", { name: "Your details" }))).toBe(true);
    // No picture tiles: the page reads as a document (D-154).
    expect(document.querySelector(".tile")).toBeNull();
  });

  it("puts an answered form after the figures", async () => {
    fakeApi({
      ...anonymous,
      "GET /api/v1/portal/me": () => [
        200,
        { ...PORTAL, consent_status: "GIVEN", consent_at: "2026-11-10T06:00:00Z" },
      ],
    });
    renderAt("/portal#secret-link-token-0123456789");
    const agreed = await screen.findByRole("heading", { name: "Consent form" });
    expect(before(screen.getByRole("heading", { name: "Your details" }), agreed)).toBe(true);
    expect(before(screen.getByText("Your share for payment"), agreed)).toBe(true);
    expect(before(agreed, screen.getByRole("heading", { name: "Your sessions" }))).toBe(true);
  });

  it("explains a link without its secret and asks nothing of the server", async () => {
    const { calls } = fakeApi(anonymous);
    renderAt("/portal");
    expect(await screen.findByRole("alert")).toHaveTextContent("This link is incomplete");
    expect(calls.some((c) => c.path.includes("/portal/"))).toBe(false);
    // The page that cannot open still has its title (UI audit 2026-12-15).
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Not found");
  });

  it("shows the participant their own details and minutes, read-only (D-100)", async () => {
    fakeApi({ ...anonymous, "GET /api/v1/portal/me": () => [200, PORTAL] });
    renderAt("/portal#secret-link-token-0123456789");
    expect(await screen.findByRole("heading", { name: "Your details" })).toBeInTheDocument();
    expect(screen.getByText("Asha")).toBeInTheDocument();
    expect(screen.getByText("ending in 21")).toBeInTheDocument();
    expect(screen.getByText("30 min")).toBeInTheDocument();
    expect(screen.getByText("11.3 min")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("gives a Super Admin the participant's page without answer buttons (D-100)", async () => {
    const { calls } = fakeApi(
      signedInAs(["projects.view"], {
        "GET /api/v1/projects/p1/participants/a1/page": () => [
          200,
          { ...PORTAL, link_expires_at: null },
        ],
      }),
    );
    renderAt("/projects/p1/participants/a1/page");
    expect(await screen.findByText("I agree that my voice is recorded.")).toBeInTheDocument();
    expect(screen.getByText(/as they see it. Read-only/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "I agree" })).not.toBeInTheDocument();
    expect(screen.queryByText(/This private link works until/)).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/v1/projects/p1/participants/a1/page")).toBe(true);
  });

  it("titles the Super Admin's preview with h1 when the page cannot open", async () => {
    fakeApi(
      signedInAs(["projects.view"], {
        "GET /api/v1/projects/p1/participants/a1/page": () => [
          404,
          { error: { code: "NOT_FOUND", message: "Participant not found" } },
        ],
      }),
    );
    renderAt("/projects/p1/participants/a1/page");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Not found");
  });
});
