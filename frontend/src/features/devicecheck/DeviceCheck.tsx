// Testing the camera and the microphone (D-180), for every signed-in person and for a participant
// on their private page. For each: whether the browser lets this site use it now (Allowed,
// Blocked, Not asked yet), followed live, so a change in the browser's site settings shows at
// once; and a test that opens it: the microphone shows the sound it hears, the camera its
// picture. Nothing is recorded or sent; each is switched off when its test stops, when access is
// taken away, or when the page closes.
import { useCallback, useEffect, useId, useRef, useState, type RefObject } from "react";

import { Button } from "../../components/form/Button";
import { StatusBadge, type Tone } from "../../components/StatusBadge";

import "./devicecheck.css";

export type Kind = "microphone" | "camera";
type Access = "granted" | "denied" | "prompt" | "unknown";
type Result = { ok: boolean; text: string } | null;

const TITLE: Record<Kind, string> = { microphone: "Microphone", camera: "Camera" };

const ACCESS: Record<Access, { label: string; tone: Tone }> = {
  granted: { label: "Allowed", tone: "success" },
  denied: { label: "Blocked", tone: "danger" },
  prompt: { label: "Not asked yet", tone: "neutral" },
  unknown: { label: "Not known yet", tone: "neutral" },
};

/** What to do about the access, in words the person can act on. */
function accessHint(kind: Kind, access: Access): string {
  const word = kind;
  if (access === "denied")
    return `This site may not use the ${word}. To allow it: click the lock or settings icon at the left of the web address, set ${TITLE[kind]} to Allow, then reload the page. On a phone, also check that the browser may use the ${word} in the phone's settings.`;
  if (access === "granted") return `This site may use the ${word}.`;
  if (access === "prompt") return `The browser will ask when you test the ${word}: choose Allow.`;
  return `Test the ${word} to find out whether this site may use it.`;
}

/** Why the device did not open; `blocked` when the browser or the person refused access. */
function problem(kind: Kind, error: unknown): { text: string; blocked: boolean } {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return { blocked: true, text: `The ${kind} is blocked for this site.` };
  if (name === "NotFoundError" || name === "OverconstrainedError")
    return { blocked: false, text: `No ${kind} was found on this device.` };
  if (name === "NotReadableError" || name === "AbortError")
    return {
      blocked: false,
      text: `The ${kind} is in use by another app or cannot start. Close the other app, then test again.`,
    };
  return { blocked: false, text: `The ${kind} could not be opened. Test again.` };
}

/** The browser's answer for this site, followed as it changes; "unknown" where the browser does
 * not say (some browsers do not for the camera and microphone): the test finds out. `onDenied`
 * runs when access is taken away. */
function useAccess(kind: Kind, onDenied: () => void): [Access, (a: Access) => void] {
  const [access, setAccess] = useState<Access>("unknown");
  useEffect(() => {
    const permissions = typeof navigator === "undefined" ? undefined : navigator.permissions;
    if (!permissions?.query) return;
    let status: PermissionStatus | null = null;
    let gone = false;
    const follow = () => {
      if (!status || gone) return;
      setAccess(status.state as Access);
      if (status.state === "denied") onDenied();
    };
    permissions
      .query({ name: kind as PermissionName })
      .then((s) => {
        if (gone) return;
        status = s;
        setAccess(s.state as Access);
        s.onchange = follow;
      })
      .catch(() => undefined); // a name this browser does not know: stays "unknown"
    return () => {
      gone = true;
      if (status) status.onchange = null;
    };
  }, [kind, onDenied]);
  return [access, setAccess];
}

/** Switches the device off. */
function stopTracks(stream: RefObject<MediaStream | null>) {
  stream.current?.getTracks().forEach((t) => t.stop());
  stream.current = null;
}

/** The bar's value when the sound reaches the top of its range, where it clips (D-185); the bar
 * shows the square root of the peak. */
const LOUD_LEVEL = Math.sqrt(0.99);

/** The sound the microphone hears, 0 to 1, about 60 times a second; null where the browser has
 * no audio processing. Returns the function that stops it. */
function listen(media: MediaStream, onLevel: (n: number) => void): (() => void) | null {
  if (typeof window.AudioContext !== "function") return null;
  const audio = new AudioContext();
  const analyser = audio.createAnalyser();
  analyser.fftSize = 1024;
  audio.createMediaStreamSource(media).connect(analyser);
  const data = new Float32Array(analyser.fftSize);
  let frame = 0;
  const tick = () => {
    analyser.getFloatTimeDomainData(data);
    let peak = 0;
    for (const v of data) peak = Math.max(peak, Math.abs(v));
    // Quiet speech peaks low: the square root makes it visible on the bar.
    onLevel(Math.min(1, Math.sqrt(peak)));
    frame = requestAnimationFrame(tick);
  };
  tick();
  return () => {
    cancelAnimationFrame(frame);
    void audio.close();
  };
}

/** One device: its access, its test and what the test found. A section of its own (`h2`), or a
 * part of a section that names them both (`h3`, the participant's page). */
export function DeviceTest({ kind, heading = "h2" }: { kind: Kind; heading?: "h2" | "h3" }) {
  const titleId = useId();
  const Heading = heading;
  const supported =
    typeof navigator !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);
  const [stage, setStage] = useState<"idle" | "opening" | "live">("idle");
  const [result, setResult] = useState<Result>(null);
  const [level, setLevel] = useState(0);
  const [heard, setHeard] = useState(false);
  // The microphone reached the top of its range during this test (D-185).
  const [tooLoud, setTooLoud] = useState(false);
  const stream = useRef<MediaStream | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const stopLevel = useRef<(() => void) | null>(null);

  /** Ends the test: the device off, with what to say about it (nothing when the person stopped). */
  const end = useCallback((said: Result) => {
    stopLevel.current?.();
    stopLevel.current = null;
    stopTracks(stream);
    if (video.current) video.current.srcObject = null;
    setLevel(0);
    setStage("idle");
    setResult(said);
  }, []);
  const taken = useCallback(
    () =>
      stream.current
        ? end({ ok: false, text: `The ${kind} stopped: access to it was blocked.` })
        : undefined,
    [end, kind],
  );
  const [access, setAccess] = useAccess(kind, taken);

  // The device goes off when the page closes, however it closes.
  useEffect(
    () => () => {
      stopLevel.current?.();
      stopTracks(stream);
    },
    [],
  );

  const start = async () => {
    setResult(null);
    setHeard(false);
    setTooLoud(false);
    setStage("opening");
    try {
      const media = await navigator.mediaDevices.getUserMedia(
        kind === "camera" ? { video: true, audio: false } : { audio: true, video: false },
      );
      stream.current = media;
      setAccess("granted");
      // Access taken away in the browser's settings, or the device unplugged, ends the track.
      for (const track of media.getTracks()) {
        track.onended = () =>
          end({ ok: false, text: `The ${kind} stopped: access was blocked or it was unplugged.` });
      }
      if (kind === "camera" && video.current) {
        video.current.srcObject = media;
        await video.current.play().catch(() => undefined);
      }
      if (kind === "microphone") {
        stopLevel.current = listen(media, (n) => {
          setLevel(n);
          if (n > 0.2) setHeard(true);
          if (n >= LOUD_LEVEL) setTooLoud(true);
        });
      }
      setStage("live");
    } catch (error) {
      const found = problem(kind, error);
      if (found.blocked) setAccess("denied");
      setResult({ ok: false, text: found.text });
      setStage("idle");
    }
  };

  const shown = ACCESS[access];
  return (
    <section
      className={heading === "h2" ? "card stack stack--tight" : "stack stack--tight"}
      aria-labelledby={titleId}
    >
      <div className={heading === "h2" ? "card__head" : "devcheck__head"}>
        <Heading id={titleId}>{TITLE[kind]}</Heading>
        <StatusBadge tone={shown.tone} label={shown.label} />
      </div>
      <p className="muted">{accessHint(kind, access)}</p>
      {!supported ? (
        <p className="notice notice--error" role="alert">
          This browser cannot use the {kind} on this page. Use the latest Chrome or Edge.
        </p>
      ) : null}
      {stage === "live" ? (
        <p className="notice notice--success" role="status">
          {kind === "camera"
            ? "The camera works: you should see its picture below."
            : heard
              ? "The microphone works: it hears you."
              : "The microphone is on. Speak: the bar moves when it hears you."}
        </p>
      ) : null}
      {result ? (
        <p className={`notice ${result.ok ? "notice--success" : "notice--error"}`} role="alert">
          {result.text}
        </p>
      ) : null}
      {kind === "microphone" && stage === "live" && tooLoud ? (
        <p className="notice notice--warning" role="status">
          Too loud at times: the sound clipped. In a recording, keep the microphone a little further
          away or speak a little more softly.
        </p>
      ) : null}
      {kind === "microphone" && stage === "live" ? (
        <meter
          className="devcheck__meter"
          aria-label="Microphone level"
          min={0}
          max={1}
          value={level}
        />
      ) : null}
      {kind === "camera" ? (
        <video
          ref={video}
          className="devcheck__video"
          aria-label="Camera picture"
          autoPlay
          muted
          playsInline
          hidden={stage !== "live"}
        />
      ) : null}
      {supported ? (
        <div className="actions">
          {stage === "live" ? (
            <Button variant="secondary" icon="stop" onClick={() => end(null)}>
              Stop test
            </Button>
          ) : (
            <Button
              variant="secondary"
              icon={kind === "camera" ? "camera" : "mic"}
              busy={stage === "opening"}
              onClick={() => void start()}
            >
              Test {kind}
            </Button>
          )}
        </div>
      ) : null}
    </section>
  );
}

/** The microphone and the camera side by side on a wide screen. */
export function DeviceCheck({ heading = "h2" }: { heading?: "h2" | "h3" }) {
  return (
    <div className="section-pair devcheck">
      <DeviceTest kind="microphone" heading={heading} />
      <DeviceTest kind="camera" heading={heading} />
    </div>
  );
}
