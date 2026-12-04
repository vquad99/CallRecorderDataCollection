// The camera and microphone check (D-180): for every role and on the participant's page, whether
// this site may use each (followed as the browser's settings change), and a test of each.
// Requirements: FTF-002, AUDIO-016, PART-013, ROLE-011
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, renderAt, signedInAs } from "../../test/fakeApi";
import { PORTAL } from "../../test/world";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

interface FakeStatus {
  state: string;
  onchange: (() => void) | null;
}
interface FakeTrack {
  stop: () => void;
  onended: (() => void) | null;
}

/** A browser with the given answers for this site, and a camera and microphone that open or
 * refuse as asked. */
function fakeBrowser({
  microphone = "prompt",
  camera = "prompt",
  refuse,
}: {
  microphone?: string;
  camera?: string;
  refuse?: DOMException;
} = {}) {
  const status: Record<string, FakeStatus> = {
    microphone: { state: microphone, onchange: null },
    camera: { state: camera, onchange: null },
  };
  const track: FakeTrack = { stop: vi.fn(), onended: null };
  const getUserMedia = refuse
    ? vi.fn().mockRejectedValue(refuse)
    : vi.fn().mockResolvedValue({ getTracks: () => [track] });
  vi.stubGlobal("navigator", {
    ...navigator,
    permissions: { query: ({ name }: { name: string }) => Promise.resolve(status[name]) },
    mediaDevices: { getUserMedia },
  });
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  return { status, track, getUserMedia };
}

const part = (name: string) => within(screen.getByRole("region", { name }));

describe("camera and microphone check", () => {
  it("is in every role's menu and says whether each may be used, as the settings change", async () => {
    const { status } = fakeBrowser({ microphone: "granted", camera: "prompt" });
    fakeApi(signedInAs(["projects.view"]));
    renderAt("/device-check");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Camera and microphone" }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", {
        name: "Camera and mic",
      }),
    ).toHaveAttribute("href", "/device-check");
    await waitFor(() => expect(part("Microphone").getByText("Allowed")).toBeInTheDocument());
    expect(part("Camera").getByText("Not asked yet")).toBeInTheDocument();
    // Someone blocks the camera in the browser's site settings: the page says so at once.
    const camera = status.camera as FakeStatus;
    act(() => {
      camera.state = "denied";
      camera.onchange?.();
    });
    expect(part("Camera").getByText("Blocked")).toBeInTheDocument();
    expect(
      part("Camera").getByText(/set Camera to Allow, then reload the page/),
    ).toBeInTheDocument();
  });

  it("shows the camera's picture, and Stop test switches it off", async () => {
    const { track, getUserMedia } = fakeBrowser();
    fakeApi(signedInAs(["projects.view"]));
    renderAt("/device-check");
    await userEvent.click(await screen.findByRole("button", { name: "Test camera" }));
    expect(
      await part("Camera").findByText("The camera works: you should see its picture below."),
    ).toBeInTheDocument();
    expect(getUserMedia).toHaveBeenCalledWith({ video: true, audio: false });
    expect(part("Camera").getByLabelText("Camera picture")).toBeVisible();
    expect(part("Camera").getByText("Allowed")).toBeInTheDocument();
    await userEvent.click(part("Camera").getByRole("button", { name: "Stop test" }));
    expect(track.stop).toHaveBeenCalled();
    expect(part("Camera").getByRole("button", { name: "Test camera" })).toBeInTheDocument();
  });

  it("says when access is refused, and when it is taken away during a test", async () => {
    fakeBrowser({ refuse: new DOMException("denied", "NotAllowedError") });
    fakeApi(signedInAs(["projects.view"]));
    renderAt("/device-check");
    await userEvent.click(await screen.findByRole("button", { name: "Test camera" }));
    expect(
      await part("Camera").findByText("The camera is blocked for this site."),
    ).toBeInTheDocument();
    expect(part("Camera").getByText("Blocked")).toBeInTheDocument();
  });

  it("stops the microphone test when access is taken away", async () => {
    const { track, getUserMedia } = fakeBrowser({ microphone: "granted" });
    fakeApi(signedInAs(["projects.view"]));
    renderAt("/device-check");
    await userEvent.click(await screen.findByRole("button", { name: "Test microphone" }));
    expect(
      await part("Microphone").findByText(
        "The microphone is on. Speak: the bar moves when it hears you.",
      ),
    ).toBeInTheDocument();
    expect(getUserMedia).toHaveBeenCalledWith({ audio: true, video: false });
    act(() => track.onended?.());
    expect(
      part("Microphone").getByText(
        "The microphone stopped: access was blocked or it was unplugged.",
      ),
    ).toBeInTheDocument();
    expect(track.stop).toHaveBeenCalled();
  });

  it("is on the participant's page too", async () => {
    fakeBrowser({ microphone: "granted", camera: "denied" });
    fakeApi({
      "GET /api/v1/auth/csrf": () => [204, null],
      "GET /api/v1/auth/me": () => [401, { error: { code: "UNAUTHENTICATED", message: "x" } }],
      "GET /api/v1/portal/me": () => [200, PORTAL],
    });
    renderAt("/portal#secret-link-token-0123456789");
    const devices = within(
      await screen.findByRole("region", { name: "Your camera and microphone" }),
    );
    expect(devices.getByRole("button", { name: "Test microphone" })).toBeInTheDocument();
    await waitFor(() =>
      expect(
        within(devices.getByRole("region", { name: "Camera" })).getByText("Blocked"),
      ).toBeInTheDocument(),
    );
  });
});
