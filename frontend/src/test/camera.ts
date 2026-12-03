// A camera for the tests (D-175). jsdom has none: the camera window gets a stream that does
// nothing, a video 1600 x 1200 and a canvas that gives a few JPEG bytes. Undo with
// vi.unstubAllGlobals() and vi.restoreAllMocks().
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

export function fakeCamera() {
  const stop = vi.fn();
  const getUserMedia = vi.fn().mockResolvedValue({ getTracks: () => [{ stop }] });
  vi.stubGlobal("navigator", { ...navigator, mediaDevices: { getUserMedia } });
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLVideoElement.prototype, "videoWidth", "get").mockReturnValue(1600);
  vi.spyOn(HTMLVideoElement.prototype, "videoHeight", "get").mockReturnValue(1200);
  const drawImage = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage,
  } as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) =>
    done(new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], { type: "image/jpeg" })),
  );
  return { getUserMedia, stop, drawImage };
}

/** Opens the camera with the button, takes the photo and sends it. */
export async function takePhoto(button: HTMLElement, title: string) {
  await userEvent.click(button);
  const window = await screen.findByRole("dialog", { name: title });
  await userEvent.click(await within(window).findByRole("button", { name: "Take photo" }));
  await userEvent.click(within(window).getByRole("button", { name: "Use photo" }));
}
