// The photos of a paper's pages joined into one PDF (D-196): a signed consent form of several
// pages, photographed with the camera page by page or chosen as photos. Each photo is drawn on a
// canvas (turned the right way up, a transparent PNG on white), made at most 2000 px on its longer
// side, and put on a page of its own (lib/pdf.ts).
import { photosToPdf, safeInPdf, type PagePhoto } from "../../lib/pdf";

// Sharp enough to read a form, and two pages stay well under the upload limit (as Camera.tsx).
const LONGEST = 2000;
// The first quality, then two more for the rare photo whose bytes the server would refuse.
const QUALITIES = [0.85, 0.83, 0.81];
/** The most pages one document may have. */
export const MAX_PAGES = 10;

const toBlob = (canvas: HTMLCanvasElement, quality: number) =>
  new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));

/** One photo as a page: a JPEG of it and its size. */
async function pagePhoto(photo: Blob): Promise<PagePhoto> {
  const picture = await createImageBitmap(photo, { imageOrientation: "from-image" });
  try {
    const scale = Math.min(1, LONGEST / Math.max(picture.width, picture.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(picture.width * scale));
    canvas.height = Math.max(1, Math.round(picture.height * scale));
    const pen = canvas.getContext("2d");
    if (!pen) throw new Error("no canvas");
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, canvas.width, canvas.height);
    pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
    for (const quality of QUALITIES) {
      const blob = await toBlob(canvas, quality);
      if (!blob) break;
      const jpeg = new Uint8Array(await blob.arrayBuffer());
      if (safeInPdf(jpeg)) return { jpeg, width: canvas.width, height: canvas.height };
    }
    throw new Error("no photo");
  } finally {
    picture.close();
  }
}

/** The photos, in order, as one PDF named `name`; a page each. */
export async function joinPages(photos: readonly Blob[], name: string): Promise<File> {
  const pages: PagePhoto[] = [];
  for (const photo of photos) pages.push(await pagePhoto(photo));
  return new File([photosToPdf(pages)], name, { type: "application/pdf" });
}
