// A signed consent form of several pages (D-196): the photos joined into one PDF (lib/pdf.ts),
// which files are taken as the form, and the camera that asks for each page in turn. An address
// proof of 2 pages, page 2 optional (D-200): one photo or two, and the camera's Skip.
// Requirements: PART-008, PART-016, SEC-010
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { photosToPdf, safeInPdf } from "../../lib/pdf";
import { fakeCamera } from "../../test/camera";
import { CameraButton } from "./Camera";
import { documentFile } from "./Documents";
import { joinPages } from "./pages";

vi.mock("./pages", async (original) => ({
  ...(await original<typeof import("./pages")>()),
  joinPages: vi.fn(
    async (_photos: readonly Blob[], name: string) =>
      new File(["%PDF-1.4 joined"], name, { type: "application/pdf" }),
  ),
}));

const latin1 = (bytes: Uint8Array) => String.fromCharCode(...bytes);
const jpeg = (fill: number, length = 64) =>
  new Uint8Array([0xff, 0xd8, ...new Array<number>(length).fill(fill), 0xff, 0xd9]);

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.mocked(joinPages).mockClear();
});

describe("photosToPdf", () => {
  it("puts each photo on a page of its own, and the table points at every object", () => {
    const one = jpeg(0x41);
    const two = jpeg(0x42, 100);
    const pdf = photosToPdf([
      { jpeg: one, width: 1500, height: 2000 },
      { jpeg: two, width: 2000, height: 1500 },
    ]);
    const text = latin1(pdf);
    expect(text.startsWith("%PDF-1.4\n")).toBe(true);
    expect(text.endsWith("%%EOF\n")).toBe(true);
    expect(text).toContain("/Type /Pages /Kids [3 0 R 6 0 R] /Count 2");
    // A portrait page and a landscape one, their longer side A4's.
    expect(text).toContain("/MediaBox [0 0 632 842]");
    expect(text).toContain("/MediaBox [0 0 842 632]");
    expect(text).toContain("/Width 1500 /Height 2000");
    expect(text).toContain(`/Filter /DCTDecode /Length ${two.length} >>`);
    // The photos go in as they are.
    expect(text).toContain(latin1(one));
    expect(text).toContain(latin1(two));
    // Every offset in the table is where its object starts; the table's own is after startxref.
    const table = text.slice(text.indexOf("xref\n"));
    const offsets = [...table.matchAll(/^(\d{10}) 00000 n $/gm)].map((m) => Number(m[1]));
    expect(offsets).toHaveLength(8);
    offsets.forEach((at, i) => expect(text.slice(at)).toMatch(new RegExp(`^${i + 1} 0 obj\n`)));
    const start = Number(/startxref\n(\d+)\n/.exec(text)?.[1]);
    expect(text.slice(start).startsWith("xref\n0 9\n")).toBe(true);
  });

  it("needs a page", () => {
    expect(() => photosToPdf([])).toThrow();
  });

  it("finds the bytes the server would refuse inside a picture", () => {
    expect(safeInPdf(jpeg(0x41))).toBe(true);
    const enc = new TextEncoder();
    expect(safeInPdf(new Uint8Array([0xff, 0xd8, ...enc.encode(" obj "), 0xff]))).toBe(false);
    expect(safeInPdf(new Uint8Array([...enc.encode("xxendstreamxx")]))).toBe(false);
    expect(safeInPdf(new Uint8Array([...enc.encode("object")]))).toBe(true);
  });
});

describe("documentFile", () => {
  const photo = (name: string) => new File([jpeg(1)], name, { type: "image/jpeg" });
  const pdf = new File(["%PDF-1.7"], "form.pdf", { type: "application/pdf" });
  const form = (pages: number) => ({ pages, required: pages });
  const proof = { pages: 2, required: 1 };

  it("takes a PDF as it is, whatever the pages", async () => {
    await expect(documentFile("CONSENT_FORM", [pdf], form(2))).resolves.toBe(pdf);
    expect(joinPages).not.toHaveBeenCalled();
  });

  it("takes one photo as it is for a form of one page and for the address proof", async () => {
    const one = photo("a.jpg");
    await expect(documentFile("CONSENT_FORM", [one], form(1))).resolves.toBe(one);
    await expect(documentFile("ADDRESS_PROOF", [one], proof)).resolves.toBe(one);
  });

  it("joins a photo of each page into one PDF", async () => {
    const pages = [photo("1.jpg"), photo("2.jpg")];
    const file = await documentFile("CONSENT_FORM", pages, form(2));
    expect(file.name).toBe("consent-form.pdf");
    expect(file.type).toBe("application/pdf");
    expect(joinPages).toHaveBeenCalledWith(pages, "consent-form.pdf");
  });

  it("asks for a photo of every page", async () => {
    await expect(documentFile("CONSENT_FORM", [photo("1.jpg")], form(2))).rejects.toThrow(
      "The signed consent form has 2 pages: choose a photo of each page (2 photos), or one PDF with every page.",
    );
    await expect(
      documentFile("CONSENT_FORM", [photo("1.jpg"), photo("2.jpg"), photo("3.jpg")], form(2)),
    ).rejects.toThrow(/has 2 pages/);
    await expect(documentFile("CONSENT_FORM", [pdf, photo("2.jpg")], form(2))).rejects.toThrow(
      "Choose one PDF, or photos only.",
    );
    expect(joinPages).not.toHaveBeenCalled();
  });

  it("takes an address proof's front alone, or both sides as one PDF (D-200)", async () => {
    const front = photo("front.jpg");
    await expect(documentFile("ADDRESS_PROOF", [front], proof)).resolves.toBe(front);
    const both = [front, photo("back.jpg")];
    const file = await documentFile("ADDRESS_PROOF", both, proof);
    expect(file.name).toBe("address-proof.pdf");
    expect(joinPages).toHaveBeenCalledWith(both, "address-proof.pdf");
    await expect(
      documentFile("ADDRESS_PROOF", [front, photo("2.jpg"), photo("3.jpg")], proof),
    ).rejects.toThrow(
      "The address proof has at most 2 pages: choose at most 2 photos, or one PDF.",
    );
    // A project that needs both sides takes no single photo.
    await expect(documentFile("ADDRESS_PROOF", [front], { pages: 2, required: 2 })).rejects.toThrow(
      "The address proof needs 2 pages: choose a photo of each page (2 to 2 photos), or one PDF with every page.",
    );
    await expect(documentFile("ADDRESS_PROOF", [pdf], { pages: 2, required: 2 })).resolves.toBe(
      pdf,
    );
  });
});

describe("the camera for a form of several pages", () => {
  it("asks for each page in turn and sends one PDF", async () => {
    fakeCamera();
    const onPhoto = vi.fn();
    render(
      <CameraButton
        label="Photograph the consent form of P000001"
        title="Signed consent form of P000001"
        fileName="consent-form.jpg"
        busy={false}
        pages={2}
        onPhoto={onPhoto}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /Photograph the consent form/ }));
    const window = await screen.findByRole("dialog", { name: "Signed consent form of P000001" });
    expect(within(window).getByText("Page 1 of 2")).toBeInTheDocument();
    await userEvent.click(await within(window).findByRole("button", { name: "Take photo" }));
    await userEvent.click(within(window).getByRole("button", { name: "Use photo, next page" }));
    expect(onPhoto).not.toHaveBeenCalled();
    expect(await within(window).findByText("Page 2 of 2")).toBeInTheDocument();
    await userEvent.click(await within(window).findByRole("button", { name: "Take photo" }));
    await userEvent.click(within(window).getByRole("button", { name: "Use photo" }));
    await vi.waitFor(() => expect(onPhoto).toHaveBeenCalledTimes(1));
    const [sent] = onPhoto.mock.calls[0] as [File];
    expect(sent.name).toBe("consent-form.pdf");
    const [photos, name] = vi.mocked(joinPages).mock.calls[0] ?? [];
    expect(photos).toHaveLength(2);
    expect(name).toBe("consent-form.pdf");
  });

  it("lets an optional page be skipped and sends the one photo as it is (D-200)", async () => {
    fakeCamera();
    const onPhoto = vi.fn();
    render(
      <CameraButton
        label="Photograph address proof of P000001"
        title="Address proof of P000001"
        fileName="address-proof.jpg"
        busy={false}
        pages={2}
        required={1}
        onPhoto={onPhoto}
      />,
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Photograph address proof of P000001" }),
    );
    const window = await screen.findByRole("dialog", { name: "Address proof of P000001" });
    expect(within(window).getByText("Page 1 of 2")).toBeInTheDocument();
    expect(within(window).getByText(/Only page 1 is needed/)).toBeInTheDocument();
    // Page 1 is needed: no Skip before it is taken.
    expect(within(window).queryByRole("button", { name: /Skip/ })).toBeNull();
    await userEvent.click(await within(window).findByRole("button", { name: "Take photo" }));
    await userEvent.click(within(window).getByRole("button", { name: "Use photo, next page" }));
    expect(await within(window).findByText("Page 2 of 2 (optional)")).toBeInTheDocument();
    await userEvent.click(within(window).getByRole("button", { name: "Skip page 2 and send" }));
    expect(onPhoto).toHaveBeenCalledTimes(1);
    expect((onPhoto.mock.calls[0] as [File])[0].name).toBe("address-proof.jpg");
    expect(joinPages).not.toHaveBeenCalled();
  });

  it("sends both sides of an address proof as one PDF when page 2 is taken", async () => {
    fakeCamera();
    const onPhoto = vi.fn();
    render(
      <CameraButton
        label="Photograph address proof of P000001"
        title="Address proof of P000001"
        fileName="address-proof.jpg"
        busy={false}
        pages={2}
        required={1}
        onPhoto={onPhoto}
      />,
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Photograph address proof of P000001" }),
    );
    const window = await screen.findByRole("dialog", { name: "Address proof of P000001" });
    await userEvent.click(await within(window).findByRole("button", { name: "Take photo" }));
    await userEvent.click(within(window).getByRole("button", { name: "Use photo, next page" }));
    await userEvent.click(await within(window).findByRole("button", { name: "Take photo" }));
    // While the photo of page 2 is shown, it is used or taken again: no Skip.
    expect(within(window).queryByRole("button", { name: /Skip/ })).toBeNull();
    await userEvent.click(within(window).getByRole("button", { name: "Use photo" }));
    await vi.waitFor(() => expect(onPhoto).toHaveBeenCalledTimes(1));
    expect((onPhoto.mock.calls[0] as [File])[0].name).toBe("address-proof.pdf");
    expect(vi.mocked(joinPages).mock.calls[0]?.[0]).toHaveLength(2);
  });

  it("sends the photo itself for a paper of one page", async () => {
    fakeCamera();
    const onPhoto = vi.fn();
    render(
      <CameraButton
        label="Photograph the address proof"
        title="Address proof"
        fileName="address-proof.jpg"
        busy={false}
        onPhoto={onPhoto}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Photograph the address proof" }));
    const window = await screen.findByRole("dialog", { name: "Address proof" });
    expect(within(window).queryByText(/Page 1 of/)).toBeNull();
    await userEvent.click(await within(window).findByRole("button", { name: "Take photo" }));
    await userEvent.click(within(window).getByRole("button", { name: "Use photo" }));
    expect(onPhoto).toHaveBeenCalledTimes(1);
    expect((onPhoto.mock.calls[0] as [File])[0].name).toBe("address-proof.jpg");
    expect(joinPages).not.toHaveBeenCalled();
  });
});
