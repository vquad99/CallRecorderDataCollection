// Photos joined into one PDF, a page per photo (D-196): the pages of a signed consent form,
// photographed one by one or chosen as photos, go to the server as one document, so QC, the
// documents panel and the client's delivery keep one file per form. Written here rather than
// with a library: a JPEG goes into a PDF as it is (DCTDecode), so the file is a few lines of
// text around the photos. The server checks it like any uploaded PDF (backend core/filecheck.py).

/** A page: a JPEG (RGB, as a canvas makes it) and its size in pixels. */
export interface PagePhoto {
  jpeg: Uint8Array;
  width: number;
  height: number;
}

/** The longer side of a page in points (A4's, 842 pt = 297 mm). */
const PAGE_LONG_SIDE = 842;

const encoder = new TextEncoder();

/** A PDF with each photo on a page of its own, filling it, in the order given. */
export function photosToPdf(pages: readonly PagePhoto[]): Uint8Array<ArrayBuffer> {
  if (pages.length === 0) throw new Error("A PDF needs at least one page.");
  const parts: Uint8Array[] = [];
  const offsets: number[] = [];
  let size = 0;
  const add = (part: Uint8Array | string) => {
    const bytes = typeof part === "string" ? encoder.encode(part) : part;
    parts.push(bytes);
    size += bytes.length;
  };
  const object = (number: number, body: string) => {
    offsets[number] = size;
    add(`${number} 0 obj\n${body}\nendobj\n`);
  };

  // A binary comment on the second line tells programs that the file holds binary data.
  add("%PDF-1.4\n%âã\n");
  // Objects: 1 the catalogue, 2 the page tree, then for each page its page, picture and drawing.
  const first = (i: number) => 3 + i * 3;
  object(1, "<< /Type /Catalog /Pages 2 0 R >>");
  const kids = pages.map((_, i) => `${first(i)} 0 R`).join(" ");
  object(2, `<< /Type /Pages /Kids [${kids}] /Count ${pages.length} >>`);
  pages.forEach((page, i) => {
    const [pageNo, imageNo, drawNo] = [first(i), first(i) + 1, first(i) + 2];
    const scale = PAGE_LONG_SIDE / Math.max(page.width, page.height);
    const w = Math.round(page.width * scale);
    const h = Math.round(page.height * scale);
    object(
      pageNo,
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${w} ${h}] ` +
        `/Resources << /XObject << /Im0 ${imageNo} 0 R >> >> /Contents ${drawNo} 0 R >>`,
    );
    offsets[imageNo] = size;
    add(
      `${imageNo} 0 obj\n<< /Type /XObject /Subtype /Image /Width ${page.width} ` +
        `/Height ${page.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 ` +
        `/Filter /DCTDecode /Length ${page.jpeg.length} >>\nstream\n`,
    );
    add(page.jpeg);
    add("\nendstream\nendobj\n");
    const draw = `q ${w} 0 0 ${h} 0 0 cm /Im0 Do Q`;
    object(drawNo, `<< /Length ${draw.length} >>\nstream\n${draw}\nendstream`);
  });

  const count = 3 + pages.length * 3;
  const table = size;
  add(`xref\n0 ${count}\n0000000000 65535 f \n`);
  for (let n = 1; n < count; n++) add(`${String(offsets[n]).padStart(10, "0")} 00000 n \n`);
  add(`trailer\n<< /Size ${count} /Root 1 0 R >>\nstartxref\n${table}\n%%EOF\n`);

  const out = new Uint8Array(size);
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

// What the server refuses inside a picture's data (core/filecheck.py, D-187): the start of an
// object ("12 0 obj") a reader could open, or the stream's end word. A photo's bytes hold one by
// chance about once in ten thousand photos; such a photo is made again at another quality.
const OBJECT_START = /[\0\t\n\f\r ]obj(?=[\0\t\n\f\r ()<>[\]{}/%]|$)/;

/** False when the picture's bytes would make the server refuse the PDF. */
export function safeInPdf(jpeg: Uint8Array): boolean {
  let text = "";
  for (let i = 0; i < jpeg.length; i += 0x8000) {
    text += String.fromCharCode(...jpeg.subarray(i, i + 0x8000));
  }
  return !OBJECT_START.test(text) && !text.includes("endstream");
}
