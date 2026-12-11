// Puts practice mode's answers in place of the server (D-198), before the page makes its first
// request (main.tsx). From then on, for this page:
// - every request to the platform's API or health addresses, on any site, is answered by the
//   practice answers (backend.ts) and never leaves the browser;
// - a request to any other site is refused, so nothing is sent anywhere else either;
// - only the page's own files (scripts, styles, the sample recording, the guide) still load, read
//   only and without the person's cookies; any other request to this site is refused, so practice
//   never reaches the real server whatever address the API is given (D-202);
// - no live connection can open (the phone system's line is the only one the platform uses).
import type { PracticeRole } from "./mode";
import { PracticeBackend } from "./backend";

// What else only practice shows, loaded with the answers so the first screen stays as it was: the
// bar across every page (PracticeBarSlot.tsx) and the pretend phone line (PhoneLine.tsx).
export { PracticeBar } from "./PracticeBar";
export { startPracticeLine } from "./line";

/** The practice answers of this page, for tests that walk the screens. */
export let practiceBackend: PracticeBackend | null = null;

const API = /^\/(api|health)(\/|$)/;
// The page's own files on this site that practice still loads (D-202).
const OWN_FILES = /^\/(assets|guide|practice)\//;

function requestUrl(input: RequestInfo | URL): URL {
  if (input instanceof URL) return input;
  if (typeof input === "string") return new URL(input, window.location.href);
  return new URL(input.url, window.location.href);
}

async function bodyOf(input: RequestInfo | URL, init?: RequestInit) {
  const body = init?.body ?? (input instanceof Request ? await input.clone().arrayBuffer() : null);
  if (body === null || body === undefined) return { json: undefined, bytes: null };
  if (typeof body === "string") {
    try {
      return { json: JSON.parse(body) as unknown, bytes: null };
    } catch {
      return { json: body, bytes: null };
    }
  }
  if (body instanceof ArrayBuffer) return { json: undefined, bytes: body };
  if (ArrayBuffer.isView(body))
    return {
      json: undefined,
      bytes: body.buffer.slice(body.byteOffset, body.byteOffset + body.byteLength) as ArrayBuffer,
    };
  if (body instanceof Blob) return { json: undefined, bytes: await body.arrayBuffer() };
  return { json: undefined, bytes: null };
}

export function installPractice(role: PracticeRole): PracticeBackend {
  const backend = new PracticeBackend(role);
  practiceBackend = backend;
  const ownFetch = window.fetch.bind(window);

  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = requestUrl(input);
    const method = (
      init?.method ?? (input instanceof Request ? input.method : "GET")
    ).toUpperCase();
    if (API.test(url.pathname)) {
      const { json, bytes } = await bodyOf(input, init);
      const headers = new Headers(
        init?.headers ?? (input instanceof Request ? input.headers : undefined),
      );
      // A moment's wait, as a server takes: buttons show they are busy, as they do for real.
      await new Promise((resolve) => setTimeout(resolve, 60));
      return backend.answer({ method, url, json, bytes, headers });
    }
    if (url.origin !== window.location.origin)
      throw new TypeError("Practice mode sends nothing to other sites");
    if ((method !== "GET" && method !== "HEAD") || !OWN_FILES.test(url.pathname))
      throw new TypeError("Practice mode loads only the page's own files");
    return ownFetch(input, { ...init, credentials: "omit" });
  };

  // The phone line's connection to the phone system: never in practice (practice/line.ts
  // pretends instead).
  const NoSocket = function NoSocket() {
    throw new Error("Practice mode opens no live connection");
  };
  Object.defineProperty(window, "WebSocket", {
    value: NoSocket,
    configurable: true,
    writable: true,
  });
  if ("EventSource" in window)
    Object.defineProperty(window, "EventSource", {
      value: NoSocket,
      configurable: true,
      writable: true,
    });
  if (typeof navigator.sendBeacon === "function")
    Object.defineProperty(navigator, "sendBeacon", { value: () => false, configurable: true });

  // For the screen tests (journeys): what was refused as not available in practice.
  (window as unknown as { __practice?: { refused: string[] } }).__practice = backend;
  return backend;
}
