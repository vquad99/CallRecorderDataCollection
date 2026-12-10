// A photo of a paper - a signed consent form, an address proof - taken with the device's camera
// inside the page (D-175). The picture goes straight to the server: no file is chosen and nothing
// is saved on the device. The camera opens in a window; Take photo shows the picture, Use photo
// sends it, Take again goes back to the camera. The camera is switched off once the photo is taken
// or the window closes. A paper of several pages (a signed consent form, D-196) is photographed
// page by page in the same window ("Page 1 of 2"); the photos then go as one PDF, a page each.
// Pages after the required ones may be skipped (an address proof's back, D-200): one photo then
// goes as it is, several as one PDF.
import { useEffect, useRef, useState, type RefObject } from "react";

import { Button, IconButton } from "../../components/form/Button";
import { Modal } from "../../components/Modal";

import { joinPages } from "./pages";

import "./participants.css";

// The longest side of the photo sent: sharp enough to read a form, well under the upload limit.
const LONGEST = 2000;
const QUALITY = 0.85;

/** Why the camera did not open, in words the person can act on. */
function cameraProblem(error: unknown): string {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return "The camera is blocked for this site. Allow the camera in the browser's site settings, then try again.";
  if (name === "NotFoundError" || name === "OverconstrainedError")
    return "No camera was found on this device. Use a phone or a computer with a camera.";
  if (name === "NotReadableError")
    return "The camera is busy. Close other apps that use it, then try again.";
  return "The camera could not be opened. Try again.";
}

/** Switches the camera off. */
function stopCamera(stream: RefObject<MediaStream | null>) {
  stream.current?.getTracks().forEach((t) => t.stop());
  stream.current = null;
}

export function CameraButton({
  label,
  title,
  fileName,
  busy,
  disabled = false,
  compact = false,
  pages = 1,
  required = pages,
  onPhoto,
}: {
  /** The button's words, e.g. "Photograph consent form of P000001". */
  label: string;
  /** The window's title, e.g. "Signed consent form of P000001". */
  title: string;
  /** The photo's name on the server, e.g. "consent-form.jpg". */
  fileName: string;
  busy: boolean;
  disabled?: boolean;
  /** The icon only (a table cell, D-141): the words shown on hover and read by screen readers. */
  compact?: boolean;
  /** The paper's pages (D-196): more than one, a photo of each, sent as one PDF. */
  pages?: number;
  /** How many pages must be photographed (D-200); the rest may be skipped. All at the start. */
  required?: number;
  onPhoto: (photo: File) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {compact ? (
        <IconButton
          icon="camera"
          label={label}
          busy={busy}
          disabled={disabled}
          onClick={() => setOpen(true)}
        />
      ) : (
        <Button
          variant="secondary"
          icon="camera"
          busy={busy}
          disabled={disabled}
          onClick={() => setOpen(true)}
        >
          {label}
        </Button>
      )}
      {open ? (
        <CameraWindow
          title={title}
          fileName={fileName}
          pages={Math.max(1, pages)}
          required={Math.min(Math.max(1, required), Math.max(1, pages))}
          onClose={() => setOpen(false)}
          onPhoto={(photo) => {
            setOpen(false);
            onPhoto(photo);
          }}
        />
      ) : null}
    </>
  );
}

type Stage = "starting" | "live" | "taken" | "failed";

function CameraWindow({
  title,
  fileName,
  pages,
  required,
  onClose,
  onPhoto,
}: {
  title: string;
  fileName: string;
  pages: number;
  required: number;
  onClose: () => void;
  onPhoto: (photo: File) => void;
}) {
  // The pages photographed so far (D-196), kept here only until the last one is taken.
  const [shots, setShots] = useState<File[]>([]);
  const [joining, setJoining] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stream = useRef<MediaStream | null>(null);
  // A browser without a camera here (an old one, or a page not on HTTPS) is told so at once.
  const supported = Boolean(navigator.mediaDevices?.getUserMedia);
  const [problem, setProblem] = useState(
    supported ? "" : "This browser cannot open the camera here. Use the latest Chrome or Edge.",
  );
  const [stage, setStage] = useState<Stage>(supported ? "starting" : "failed");

  // The camera opens on "starting"; one that opens after the window closed is switched off.
  useEffect(() => {
    if (stage !== "starting" || !navigator.mediaDevices?.getUserMedia) return;
    let gone = false;
    navigator.mediaDevices
      .getUserMedia({
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
        audio: false,
      })
      .then(async (s) => {
        if (gone) {
          s.getTracks().forEach((t) => t.stop());
          return;
        }
        stream.current = s;
        if (video.current) {
          video.current.srcObject = s;
          await video.current.play().catch(() => undefined);
        }
        setStage("live");
      })
      .catch((error: unknown) => {
        if (gone) return;
        setProblem(cameraProblem(error));
        setStage("failed");
      });
    return () => {
      gone = true;
    };
  }, [stage]);

  // The camera goes off when the window closes, however it closes.
  useEffect(() => () => stopCamera(stream), []);

  const take = () => {
    const v = video.current;
    const c = canvas.current;
    if (!v || !c || !v.videoWidth || !v.videoHeight) return;
    const scale = Math.min(1, LONGEST / Math.max(v.videoWidth, v.videoHeight));
    c.width = Math.round(v.videoWidth * scale);
    c.height = Math.round(v.videoHeight * scale);
    c.getContext("2d")?.drawImage(v, 0, 0, c.width, c.height);
    stopCamera(stream);
    v.srcObject = null;
    setStage("taken");
  };

  const again = () => {
    setProblem("");
    setStage("starting");
  };

  // The last page joins the photos into one PDF (D-196); before it, the camera opens again for
  // the next page. One photo (the others skipped, D-200) goes as it is.
  const finish = (photos: File[]) => {
    if (photos.length === 1 && photos[0]) {
      onPhoto(photos[0]);
      return;
    }
    setJoining(true);
    joinPages(photos, fileName.replace(/\.[a-z]+$/i, "") + ".pdf").then(onPhoto, () => {
      setJoining(false);
      setShots([]);
      setProblem("The pages could not be joined into one PDF. Take them again.");
      setStage("failed");
    });
  };

  const use = () =>
    canvas.current?.toBlob(
      (blob) => {
        if (!blob) {
          setProblem("The photo could not be made. Take it again.");
          setStage("failed");
          return;
        }
        const photo = new File([blob], fileName, { type: "image/jpeg" });
        if (pages === 1) {
          onPhoto(photo);
          return;
        }
        const taken = [...shots, photo];
        if (taken.length < pages) {
          setShots(taken);
          again();
        } else {
          finish(taken);
        }
      },
      "image/jpeg",
      QUALITY,
    );
  // The page being photographed now, counted from 1; from `required` on the rest may be skipped
  // (D-200), sending the pages taken so far.
  const page = Math.min(shots.length + 1, pages);
  const optional = page > required;
  const skip = optional && shots.length > 0 && stage !== "taken";

  return (
    <Modal title={title} onClose={onClose} size="medium">
      <div className="camera stack">
        {pages > 1 ? (
          <p aria-live="polite">
            <strong>
              Page {page} of {pages}
              {optional ? " (optional)" : ""}
            </strong>
            {shots.length > 0 ? ` (${shots.length} taken)` : ""}
          </p>
        ) : null}
        <p className="muted">
          {pages > 1
            ? `Photograph each page in turn: hold it flat and in the light. The pages go to the server as one PDF once the last one is taken; nothing is saved on this device.${required < pages ? ` Only ${required === 1 ? "page 1 is" : `the first ${required} pages are`} needed: skip a page the paper does not have.` : ""}`
            : "Hold the whole page flat and in the light. The photo goes straight to the server; nothing is saved on this device."}
        </p>
        <video
          ref={video}
          className="camera__view"
          aria-label="Camera"
          autoPlay
          muted
          playsInline
          hidden={stage !== "live" && stage !== "starting"}
        />
        <canvas
          ref={canvas}
          className="camera__view"
          role="img"
          aria-label="The photo taken"
          hidden={stage !== "taken"}
        />
        {stage === "starting" ? <p className="muted">Opening the camera…</p> : null}
        {stage === "failed" ? (
          <p className="notice notice--error" role="alert">
            {problem}
          </p>
        ) : null}
        <div className="camera__actions">
          {stage === "live" ? (
            <Button icon="camera" onClick={take}>
              Take photo
            </Button>
          ) : null}
          {stage === "taken" ? (
            <>
              <Button icon="upload" busy={joining} onClick={use}>
                {pages > 1 && page < pages ? `Use photo, next page` : "Use photo"}
              </Button>
              <Button variant="secondary" icon="refresh" disabled={joining} onClick={again}>
                Take again
              </Button>
            </>
          ) : null}
          {stage === "failed" && supported ? (
            <Button variant="secondary" icon="refresh" onClick={again}>
              Try again
            </Button>
          ) : null}
          {skip ? (
            <Button variant="secondary" icon="upload" busy={joining} onClick={() => finish(shots)}>
              {`Skip page ${page} and send`}
            </Button>
          ) : null}
        </div>
      </div>
    </Modal>
  );
}
