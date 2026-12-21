// Practice mode's answers (D-198): every request the page makes to the platform's server while
// practising comes here instead (install.ts) and is answered from the sample platform in this
// page's memory (world.ts). A request it has no answer for is refused with "not available in
// practice"; it is never passed on to the server. Answers follow the server's rules for the steps
// a person practises, with its words, so mistakes show as they would for real.
import type { Answers } from "../../api/audioQc";
import type { DeviceValues } from "../../api/devices";
import type { CancelReason, ChecklistItem } from "../../api/telephony";
import type { ParticipantDocuments, TaskStatus } from "../../api/work";
import type { PracticeRole } from "./mode";
import {
  entry,
  failingAnswers,
  measure,
  newId,
  now,
  PROJECT,
  PROJECT_ID,
  unanswered,
  valuesOf,
  World,
  type Measured,
  type Person,
  type Side,
  type Task,
} from "./world";

/** The recording a practice Listen plays: a short sample conversation served with the site. */
export const SAMPLE_AUDIO = "/practice/sample-conversation.wav";
/** What a practice "open the file" shows for an uploaded form or proof. */
export const SAMPLE_DOCUMENT = "/practice/sample-document.svg";

interface Request {
  method: string;
  url: URL;
  /** The JSON body, or the file sent as it is. */
  json: unknown;
  bytes: ArrayBuffer | null;
  headers: Headers;
}

type Reply = { status: number; body?: unknown };
type Handler = (req: Request, params: string[]) => Reply | Promise<Reply>;

const ok = (body: unknown): Reply => ({ status: 200, body });
const created = (body: unknown): Reply => ({ status: 201, body });
const empty = (): Reply => ({ status: 204 });

class Refusal extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}
/** "10 min 12 s", "45 s", "2 min", as the server says a length (audio_qc/listening.say). */
const lengthWords = (seconds: number) => {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m && s ? `${m} min ${s} s` : m ? `${m} min` : `${s} s`;
};

const refuse = (status: number, code: string, message: string): never => {
  throw new Refusal(status, code, message);
};
const notFound = (): never => refuse(404, "NOT_FOUND", "Not found");
/** A real feature this practice does not copy: said plainly, nothing sent anywhere. */
const notInPractice = (what = "This"): never =>
  refuse(
    409,
    "NOT_IN_PRACTICE",
    `${what} is not available in practice. Nothing was sent; exit practice to do it for real.`,
  );

const ID = "([0-9a-f-]{36})";

const obj = (value: unknown): Record<string, unknown> =>
  value && typeof value === "object" ? (value as Record<string, unknown>) : {};
const text = (value: unknown): string => (typeof value === "string" ? value : "");

/** The pages of a list the way the server pages it. */
function paged<T>(items: T[], url: URL) {
  const size = Math.max(1, Number(url.searchParams.get("page_size") ?? 25) || 25);
  const page = Math.max(1, Number(url.searchParams.get("page") ?? 1) || 1);
  return {
    items: items.slice((page - 1) * size, page * size),
    total: items.length,
    page,
    page_size: size,
  };
}

export class PracticeBackend {
  readonly world: World;
  /** Requests answered "not available in practice", for the tests that walk every screen. */
  readonly refused: string[] = [];
  /** Sound sent from the microphone, per practice recording. */
  private sound = new Map<string, { rate: number; channels: number; parts: Float32Array[] }>();
  private routes: [string, RegExp, Handler][] = [];

  constructor(role: PracticeRole) {
    this.world = new World(role);
    this.register();
  }

  /** Answers one request the page made, as the server would. */
  async answer(req: Request): Promise<Response> {
    const path = req.url.pathname;
    for (const [method, pattern, handler] of this.routes) {
      if (method !== req.method) continue;
      const match = pattern.exec(path);
      if (!match) continue;
      try {
        const reply = await handler(req, match.slice(1));
        return respond(reply);
      } catch (error) {
        if (error instanceof Refusal) {
          if (error.code === "NOT_IN_PRACTICE") this.refused.push(`${req.method} ${path}`);
          return respond({
            status: error.status,
            body: { error: { code: error.code, message: error.message, request_id: "practice" } },
          });
        }
        throw error;
      }
    }
    this.refused.push(`${req.method} ${path}`);
    return respond({
      status: 409,
      body: {
        error: {
          code: "NOT_IN_PRACTICE",
          message: "This is not available in practice. Nothing was sent.",
          request_id: "practice",
        },
      },
    });
  }

  private on(method: string, path: string, handler: Handler): void {
    this.routes.push([method, new RegExp(`^${path}$`), handler]);
  }

  private task(id: string | undefined): Task {
    const task = this.world.task(id ?? "");
    return task ?? notFound();
  }

  private person(id: string | undefined): Person {
    const person = this.world.personOf(id ?? "");
    if (!person || !this.world.visiblePeople().includes(person)) return notFound();
    return person;
  }

  private moderatorOnly(
    task: Task,
    message = "Only the assigned moderator records this task",
  ): void {
    if (!this.world.isModerator(task)) refuse(403, "FORBIDDEN", message);
  }

  private move(
    task: Task,
    to: TaskStatus,
    actor: string | null,
    comment: string | null = null,
  ): void {
    task.timeline.push(
      entry("status", actor, `${task.status} -> ${to}`, task.status, to, now(), comment),
    );
    task.status = to;
  }

  private me(): string {
    return this.world.me?.display_name ?? "";
  }

  /** Recording and calling wait for both people's signed forms and address proofs (D-119, D-175). */
  private papers(task: Task): void {
    const sides = this.world.sides(task);
    const forms = sides.filter((s) => !s.person.consentForm).map((s) => s.side);
    if (forms.length)
      refuse(
        409,
        "CONSENT_MISSING",
        `Participant ${forms.join(" and ")} ${forms.length === 1 ? "has" : "have"} not agreed on the consent form yet. Calling and recording wait until both have agreed.`,
      );
    const proofs = sides.filter((s) => !s.person.addressProof).map((s) => s.side);
    if (proofs.length)
      refuse(
        409,
        "ADDRESS_PROOF_MISSING",
        `Participant ${proofs.join(" and ")} ${proofs.length === 1 ? "has" : "have"} no address proof on file yet. Take a photo of it on the task page first.`,
      );
  }

  private register(): void {
    const w = this.world;

    // ------------------------------------------------------------ session
    this.on("GET", "/api/v1/auth/csrf", () => empty());
    this.on("GET", "/api/v1/auth/me", () =>
      w.me ? ok(w.me) : refuse(401, "UNAUTHENTICATED", "Not signed in"),
    );
    this.on("POST", "/api/v1/auth/logout", () => empty());
    this.on("GET", "/api/v1/auth/sessions", () =>
      ok([
        {
          id: newId(),
          created_at: now(),
          last_seen_at: now(),
          expires_at: now(),
          ip: null,
          user_agent: "Practice",
          current: true,
        },
      ]),
    );
    this.on("GET", "/api/v1/version", () =>
      ok({ name: "ccp", version: "practice", environment: "practice" }),
    );
    this.on("GET", "/health/live", () => ok({ status: "ok" }));
    this.on("GET", "/health/ready", () => ok({ status: "ready", checks: {} }));

    // ------------------------------------------------------------ project
    const summary = {
      id: PROJECT.id,
      code: PROJECT.code,
      name: PROJECT.name,
      status: PROJECT.status,
      allows_telephony: PROJECT.allows_telephony,
      allows_face_to_face: PROJECT.allows_face_to_face,
      target_telephony_hours_per_day: PROJECT.target_telephony_hours_per_day,
      target_face_to_face_hours_per_day: PROJECT.target_face_to_face_hours_per_day,
      created_at: PROJECT.created_at,
    };
    this.on("GET", "/api/v1/projects", (req) => ok(paged([summary], req.url)));
    this.on("GET", `/api/v1/projects/${ID}`, (_r, [id]) =>
      id === PROJECT_ID ? ok(PROJECT) : notFound(),
    );
    this.on("GET", "/api/v1/dashboard", () => ok(this.dashboard()));

    // ------------------------------------------------------------ participants
    const pp = `/api/v1/projects/${ID}/participants`;
    const inProject = (id: string | undefined) => (id === PROJECT_ID ? undefined : notFound());
    this.on("GET", pp, (req, [id]) => {
      inProject(id);
      const search = (req.url.searchParams.get("search") ?? "").trim().toLowerCase();
      const people = w
        .visiblePeople()
        .filter(
          (p) =>
            !search ||
            p.code.toLowerCase().includes(search) ||
            p.name.toLowerCase().includes(search),
        )
        .map((p) => w.participant(p));
      const moderator = w.role === "MODERATOR";
      return ok({ ...paged(people, req.url), can_add: moderator, can_create_task: moderator });
    });
    this.on("POST", pp, (req, [id]) => {
      inProject(id);
      if (w.role !== "MODERATOR") refuse(403, "FORBIDDEN", "You may not add participants here");
      const body = obj(req.json);
      const name = text(body.display_label).trim();
      if (!name) refuse(422, "VALIDATION_ERROR", "Enter the participant's name.");
      const age = Number(body.age);
      if (!Number.isInteger(age) || age < PROJECT.speaker_min_age || age > PROJECT.speaker_max_age)
        refuse(
          422,
          "AGE_NOT_ALLOWED",
          `This project takes speakers aged ${PROJECT.speaker_min_age} to ${PROJECT.speaker_max_age}.`,
        );
      const gender = body.gender === "MALE" ? "MALE" : "FEMALE";
      const person = w.addPerson(name, gender, age, text(body.phone));
      return created({
        ...w.participant(person),
        consent_email: "No email address: nothing was emailed.",
      });
    });
    this.on("PATCH", `${pp}/${ID}`, (req, [id, pid]) => {
      inProject(id);
      const person = this.person(pid);
      if (!person.mine) refuse(403, "FORBIDDEN", "You may not change this participant");
      const name = text(obj(req.json).display_label).trim();
      if (name) person.name = name;
      return ok(w.participant(person));
    });
    this.on("GET", `${pp}/link-candidates`, () => ok([]));
    this.on("GET", `${pp}/${ID}/consent`, (_r, [id, pid]) => {
      inProject(id);
      const person = this.person(pid);
      return ok(
        person.consentForm
          ? [
              {
                id: newId(),
                task_id: null,
                status: "GIVEN",
                method: "UPLOAD",
                policy_version: "1",
                captured_by: person.consentForm.uploaded_by,
                note: "",
                created_at: person.consentForm.uploaded_at,
              },
            ]
          : [],
      );
    });
    this.on("GET", `${pp}/${ID}/documents`, (_r, [id, pid]) => {
      inProject(id);
      return ok(this.documents(this.person(pid)));
    });
    this.on(
      "POST",
      `${pp}/${ID}/documents/(consent-form|address-proof)`,
      (req, [id, pid, kind]) => {
        inProject(id);
        const person = this.person(pid);
        if (w.role !== "MODERATOR") refuse(403, "FORBIDDEN", "You may not upload documents here");
        const bytes = req.bytes?.byteLength ?? 0;
        if (bytes === 0) refuse(422, "EMPTY_FILE", "This file is empty.");
        const type = req.headers.get("Content-Type") ?? "";
        if (kind === "consent-form" && PROJECT.consent_form_pages > 1 && type !== "application/pdf")
          refuse(
            422,
            "CONSENT_FORM_PAGES",
            `The signed consent form has ${PROJECT.consent_form_pages} pages. Photograph each page, or upload one PDF with every page.`,
          );
        // As participants/documents.py (D-200): a single photo only while one page is needed.
        const needed = PROJECT.address_proof_pages_required;
        if (kind === "address-proof" && needed > 1 && type !== "application/pdf")
          refuse(
            422,
            "ADDRESS_PROOF_PAGES",
            `The address proof needs ${needed} pages in this project. Photograph each page, or upload one PDF with every page.`,
          );
        const name = decodeURIComponent(req.headers.get("X-File-Name") ?? "") || "document";
        const doc = {
          ...w.document(
            kind === "consent-form" ? "CONSENT_FORM" : "ADDRESS_PROOF",
            name,
            this.me(),
            bytes,
          ),
          content_type: type || "application/octet-stream",
          uploaded_at: now(),
        };
        const field = kind === "consent-form" ? "consentForm" : "addressProof";
        const before = person[field];
        if (before)
          person.earlier.unshift({ ...before, replaced_by: this.me(), replaced_at: now() });
        person[field] = doc;
        return created(doc);
      },
    );
    this.on("POST", `${pp}/${ID}/documents/${ID}/url`, (_r, [id, pid]) => {
      inProject(id);
      this.person(pid);
      return ok({ url: SAMPLE_DOCUMENT, expires_in: 300 });
    });
    this.on("GET", `${pp}/${ID}/details`, (_r, [id, pid]) => {
      inProject(id);
      return ok(this.details(this.person(pid)));
    });
    this.on("POST", `${pp}/${ID}/portal-link/email`, () => notInPractice("Emailing a participant"));

    // ------------------------------------------------------------ tasks
    this.on("GET", "/api/v1/tasks", (req) => {
      const q = req.url.searchParams;
      const term = (q.get("search") ?? "").trim().toUpperCase();
      const rows = w
        .visibleTasks()
        .filter((t) => !q.get("status") || t.status === q.get("status"))
        .filter((t) => !q.get("mode") || t.mode === q.get("mode"))
        .filter(() => !q.get("project_id") || q.get("project_id") === PROJECT_ID)
        .filter((t) => {
          if (!term) return true;
          const codes = [t.code, w.personOf(t.a)?.code ?? "", w.personOf(t.b)?.code ?? ""];
          return codes.some((c) => c.includes(term));
        })
        .map((t) => w.summary(t));
      return ok(paged(rows, req.url));
    });
    this.on("POST", "/api/v1/tasks", (req) => {
      if (w.role !== "MODERATOR") refuse(403, "FORBIDDEN", "You may not make tasks here");
      const body = obj(req.json);
      const a = this.person(text(body.participant_a_id));
      const b = this.person(text(body.participant_b_id));
      if (a.id === b.id) refuse(422, "SAME_PARTICIPANT", "Choose two different participants.");
      // D-206 (tasks/pairing.check_order): Speaker 1 has the lower speaker ID.
      if (PROJECT.speakers_in_id_order && Number(a.code.slice(1)) > Number(b.code.slice(1)))
        refuse(
          422,
          "SPEAKER_ORDER",
          `Speaker 1 must have the lower speaker ID. Swap them: ${b.code} (speaker ID ${b.speakerId}) as participant A (Speaker 1), ${a.code} (speaker ID ${a.speakerId}) as participant B (Speaker 2).`,
        );
      const mode = body.recording_mode === "TELEPHONY" ? "TELEPHONY" : "FACE_TO_FACE";
      const priority = ["LOW", "NORMAL", "HIGH", "URGENT"].includes(text(body.priority))
        ? (text(body.priority) as Task["priority"])
        : "NORMAL";
      const task = w.addTask(mode, a.id, b.id, priority, text(body.due_at) || null);
      return created(w.detail(task));
    });
    this.on("GET", `/api/v1/tasks/${ID}`, (_r, [id]) => ok(w.detail(this.task(id))));
    this.on("GET", `/api/v1/tasks/${ID}/timeline`, (_r, [id]) =>
      ok([...this.task(id).timeline].reverse()),
    );
    this.on("POST", `/api/v1/tasks/${ID}/comments`, (req, [id]) => {
      const task = this.task(id);
      const body = text(obj(req.json).body).trim();
      if (!body) refuse(422, "VALIDATION_ERROR", "Write a comment first.");
      const note = { ...entry("comment", this.me(), body, null, null), comment: body };
      task.timeline.push(note);
      return created(note);
    });
    this.on("POST", `/api/v1/tasks/${ID}/transition`, (req, [id]) =>
      this.transition(this.task(id), obj(req.json)),
    );
    this.on("POST", `/api/v1/tasks/${ID}/consent-fix/send-to-qc`, (_r, [id]) => {
      const task = this.task(id);
      if (task.status !== "CONSENT_FIX")
        refuse(409, "TASK_NOT_IN_CONSENT_FIX", "This task is not waiting for a consent form.");
      this.moderatorOnly(task, "Only the task's moderator sends it back to QC");
      const detail = w.detail(task);
      if (!detail.consent_fix?.forms_replaced)
        refuse(
          409,
          "CONSENT_FORM_NOT_REPLACED",
          "Upload a new signed consent form for each person QC named before sending the task back.",
        );
      task.consentFix = null;
      this.move(task, "AUDIO_QC", this.me());
      return ok(w.detail(task));
    });
    this.on("POST", `/api/v1/tasks/${ID}/delete`, () => notInPractice("Deleting a task"));
    this.on("GET", `/api/v1/tasks/${ID}/device-details`, (_r, [id]) =>
      ok(w.devices(this.task(id))),
    );
    this.on("PUT", `/api/v1/tasks/${ID}/device-details`, (req, [id]) => {
      const task = this.task(id);
      this.moderatorOnly(
        task,
        "Only the task's moderator or a project admin fills the device details",
      );
      if (!["IN_PROGRESS", "RECORDED"].includes(task.status))
        refuse(
          409,
          "DEVICE_DETAILS_LOCKED",
          "Device details are filled while the task is in progress or recorded; after it went to QC they stay as they were sent.",
        );
      const given = Array.isArray(obj(req.json).participants)
        ? (obj(req.json).participants as (DeviceValues & { side: Side })[])
        : [];
      const sides = new Set(given.map((g) => g.side));
      if (!sides.has("A") || !sides.has("B"))
        refuse(
          422,
          "INVALID_DEVICE_DETAILS",
          "Give the device details of both participants (A and B).",
        );
      for (const g of given) {
        // Face to face, one device records both: B's details are A's (D-211).
        const a = given.find((x) => x.side === "A") ?? g;
        const from = task.mode === "FACE_TO_FACE" ? a : g;
        task.devices[g.side] = { ...valuesOf(from), filled_by: this.me(), filled_at: now() };
      }
      return ok(w.devices(task));
    });

    // ------------------------------------------------------------ face-to-face recording
    this.on("GET", `/api/v1/tasks/${ID}/recordings`, (_r, [id]) => ok(this.task(id).recordings));
    this.on("POST", `/api/v1/tasks/${ID}/recordings`, (req, [id]) => {
      const task = this.task(id);
      this.moderatorOnly(task);
      if (task.mode !== "FACE_TO_FACE")
        refuse(422, "MODE_NOT_ALLOWED", "This is not a face-to-face task");
      if (task.status !== "IN_PROGRESS")
        refuse(409, "TASK_NOT_IN_PROGRESS", "Start the task before recording");
      const info = obj(req.json);
      const rate = Number(info.native_sample_rate);
      const required =
        PROJECT.audio_rules.find((r) => r.mode === "FACE_TO_FACE")?.sample_rate ?? 16000;
      if (rate !== required)
        refuse(
          422,
          "SAMPLE_RATE_NOT_ALLOWED",
          `Record at ${required} Hz: use the latest Chrome or Edge.`,
        );
      this.papers(task);
      if (task.recordings.some((r) => r.state === "RECORDING"))
        refuse(409, "RECORDING_OPEN", "A recording of this task is still open.");
      const channels = Math.max(1, Number(info.channel_count) || 1);
      const recording = {
        id: newId(),
        task_id: task.id,
        state: "RECORDING" as const,
        native_sample_rate: rate,
        channel_count: channels,
        device_channel_count:
          typeof info.device_channel_count === "number" ? info.device_channel_count : null,
        channel_handling: channels === 1 ? "mono" : "first channel",
        echo_cancellation:
          typeof info.echo_cancellation === "boolean" ? info.echo_cancellation : null,
        noise_suppression:
          typeof info.noise_suppression === "boolean" ? info.noise_suppression : null,
        auto_gain_control:
          typeof info.auto_gain_control === "boolean" ? info.auto_gain_control : null,
        chunks_received: 0,
        saved_seconds: 0,
        interrupted: false,
        failure_reason: null,
        current: false,
        assets: [],
      };
      task.recordings.unshift(recording);
      this.sound.set(recording.id, { rate, channels, parts: [] });
      return created(recording);
    });
    this.on("PUT", `/api/v1/recordings/${ID}/chunks/(\\d+)`, (req, [id]) => {
      const { recording } = this.recording(id);
      if (recording.state !== "RECORDING")
        refuse(409, "RECORDING_CLOSED", "This recording is closed.");
      const sound = this.sound.get(recording.id);
      if (sound && req.bytes) sound.parts.push(new Float32Array(req.bytes.slice(0)));
      recording.chunks_received += 1;
      recording.saved_seconds = sound
        ? sound.parts.reduce((n, p) => n + p.length, 0) / sound.channels / sound.rate
        : recording.saved_seconds;
      return empty();
    });
    this.on("POST", `/api/v1/recordings/${ID}/complete`, (_r, [id]) => {
      const { task, recording } = this.recording(id);
      if (!["RECORDING", "INTERRUPTED"].includes(recording.state))
        refuse(409, "RECORDING_CLOSED", "This recording is closed.");
      const sound = this.sound.get(recording.id);
      const samples = joined(sound?.parts ?? []);
      const m: Measured = sound
        ? measure(samples, sound.rate, sound.channels)
        : measure(samples, 16000, 1);
      this.sound.delete(recording.id);
      const done = w.finishedRecording(task, m.seconds, m);
      Object.assign(recording, { ...done, id: recording.id, state: "PROCESSING", assets: [] });
      // The server prepares the file and checks it in a moment; here, a second.
      setTimeout(() => {
        Object.assign(recording, { state: "READY", assets: done.assets, current: true });
        for (const r of task.recordings) if (r !== recording) r.current = false;
        task.results.unshift(w.automatic(task, recording, "PASS", now()));
        if (task.status === "IN_PROGRESS") this.move(task, "RECORDED", null);
      }, 1000);
      return ok(recording);
    });
    this.on("GET", `/api/v1/recordings/${ID}`, (_r, [id]) => ok(this.recording(id).recording));
    this.on("POST", `/api/v1/recordings/${ID}/interrupted`, (_r, [id]) => {
      const { recording } = this.recording(id);
      if (recording.state === "RECORDING")
        Object.assign(recording, { state: "INTERRUPTED", interrupted: true });
      return ok(recording);
    });
    this.on("POST", `/api/v1/recordings/${ID}/discard`, (_r, [id]) => {
      const { task, recording } = this.recording(id);
      recording.state = "DISCARDED";
      this.sound.delete(recording.id);
      task.recordings = task.recordings.filter((r) => r !== recording);
      return ok(recording);
    });
    this.on("POST", `/api/v1/assets/${ID}/url`, (req, [id]) => {
      if (!this.asset(id)) notFound();
      if (text(obj(req.json).purpose) === "download") notInPractice("Downloading a recording");
      return ok({ url: SAMPLE_AUDIO, expires_in: 300 });
    });

    // ------------------------------------------------------------ phone calls (pretend)
    this.on("GET", "/api/v1/telephony/status", () =>
      // No seat to sign in: the line in practice is pretend (practice/line.ts).
      ok({ configured: true, provider: "TXCONTACT", seat_login: null }),
    );
    this.on("GET", `/api/v1/tasks/${ID}/calls`, (_r, [id]) => {
      const task = this.task(id);
      this.settleCalls(task);
      return ok(task.calls);
    });
    this.on("POST", `/api/v1/tasks/${ID}/calls`, (_r, [id]) => {
      const task = this.task(id);
      if (!this.world.isModerator(task))
        refuse(403, "FORBIDDEN", "Only the assigned moderator calls");
      if (task.mode !== "TELEPHONY")
        refuse(422, "MODE_NOT_ALLOWED", "This is not a telephony task");
      if (task.status !== "IN_PROGRESS")
        refuse(409, "TASK_NOT_IN_PROGRESS", "Start the task before calling");
      this.papers(task);
      if (task.calls.some((c) => c.state === "DIALLING"))
        refuse(409, "CALL_OPEN", "A call of this task is still open.");
      const [a, b] = w.sides(task);
      const call = {
        id: newId(),
        task_id: task.id,
        provider: "TXCONTACT",
        state: "DIALLING" as const,
        agent_id: "80001",
        phone_hint: a?.person.phoneEnd ?? "",
        moderator_id: w.me?.id ?? "",
        moderator_name: this.me(),
        dialled_at: now(),
        closed_at: null,
        cancel_reason: null,
        note: "",
        provider_reference: null,
        provider_session_id: null,
        recording_id: null,
        fetch_attempts: 0,
        next_fetch_at: null,
        failure_code: null,
        failure_detail: null,
        checklist: {},
        b_dial_attempts: 0,
        b_dialled_at: null,
        b_dial_status: null,
        b_phone_hint: b?.person.phoneEnd ?? null,
        record_started_at: null,
        record_stopped_at: null,
        candidates: [],
        events: [{ at: now(), kind: "dialled", actor: this.me(), text: "Called participant A" }],
      };
      task.calls.unshift(call);
      return created(call);
    });
    this.on("POST", `/api/v1/calls/${ID}/checklist`, (req, [id]) => {
      const call = this.call(id);
      const item = text(obj(req.json).item) as ChecklistItem;
      const done = Boolean(obj(req.json).done);
      call.checklist = Object.fromEntries(
        Object.entries({ ...call.checklist, [item]: now() }).filter(
          ([key]) => done || key !== item,
        ),
      );
      return ok(call);
    });
    this.on("POST", `/api/v1/calls/${ID}/call-b`, (_r, [id]) => {
      const call = this.call(id);
      if ((call.b_dial_attempts ?? 0) >= 3)
        refuse(409, "B_DIAL_LIMIT", "Participant B was rung 3 times already.");
      call.b_dial_attempts = (call.b_dial_attempts ?? 0) + 1;
      call.b_dialled_at = now();
      call.b_dial_status = "ACCEPTED";
      call.events.push({
        at: now(),
        kind: "b_dialled",
        actor: this.me(),
        text: "Called participant B",
      });
      return ok(call);
    });
    this.on("POST", `/api/v1/calls/${ID}/recording/(start|stop)`, (_r, [id, step]) => {
      const call = this.call(id);
      if (step === "start") call.record_started_at = now();
      else {
        if (!call.record_started_at) refuse(409, "NOT_STARTED", "Start recording first.");
        call.record_stopped_at = now();
      }
      return ok(call);
    });
    this.on("POST", `/api/v1/calls/${ID}/close`, (_r, [id]) => {
      const call = this.call(id);
      if (call.state !== "DIALLING") refuse(409, "CALL_NOT_OPEN", "This call is not open.");
      if (!call.checklist.A_JOINED || !call.checklist.B_JOINED)
        refuse(
          409,
          "CHECKLIST_INCOMPLETE",
          "Confirm that participant A and participant B joined before closing the call. If the conversation did not happen, cancel the call instead.",
        );
      if (!call.record_started_at)
        refuse(
          409,
          "NOT_RECORDED",
          "Click Start recording when both people are on the line, and Stop recording when they have finished, before closing the call.",
        );
      call.record_stopped_at ??= now();
      call.state = "WAITING_FOR_RECORDING";
      call.closed_at = now();
      // The phone system's recording arrives a little later; here, in a few seconds.
      call.next_fetch_at = new Date(Date.now() + 3000).toISOString();
      call.events.push({ at: now(), kind: "closed", actor: this.me(), text: "Call closed" });
      return ok(call);
    });
    this.on("POST", `/api/v1/calls/${ID}/cancel`, (req, [id]) => {
      const call = this.call(id);
      call.state = "CANCELLED";
      call.cancel_reason = (text(obj(req.json).reason) || "OTHER") as CancelReason;
      call.note = text(obj(req.json).note);
      call.closed_at = now();
      return ok(call);
    });
    this.on("POST", `/api/v1/calls/${ID}/(match|retry)`, () =>
      notInPractice("Fixing a call's recording"),
    );
    this.on("GET", "/api/v1/calls", (req) => {
      const rows = [...w.tasks.values()]
        .filter((t) => w.isModerator(t))
        .flatMap((t) =>
          t.calls.map((c) => ({
            ...c,
            task_code: t.code,
            project_code: PROJECT.code,
            participant_a_code: w.personOf(t.a)?.code ?? "",
            participant_b_code: w.personOf(t.b)?.code ?? "",
          })),
        );
      const state = req.url.searchParams.get("state");
      return ok(paged(state ? rows.filter((r) => r.state === state) : rows, req.url));
    });

    // ------------------------------------------------------------ audio QC
    this.on("GET", `/api/v1/tasks/${ID}/audio-qc`, (_r, [id]) => ok(w.audioQc(this.task(id))));
    this.on("GET", `/api/v1/tasks/${ID}/audio-qc/checklist`, (_r, [id]) =>
      ok(w.checklist(this.task(id))),
    );
    this.on("PUT", `/api/v1/tasks/${ID}/audio-qc/draft`, (req, [id]) => {
      const task = this.task(id);
      if (!w.checklist(task).can_answer)
        refuse(403, "FORBIDDEN", "You do not decide this task's QC");
      task.answers.draft = answersOf(req.json);
      task.answers.draftAt = now();
      return ok({
        answers: task.answers.draft,
        saved_at: task.answers.draftAt,
        saved_by_name: this.me(),
      });
    });
    this.on("POST", `/api/v1/tasks/${ID}/audio-qc/recheck`, (_r, [id]) => {
      const task = this.task(id);
      const recording = task.recordings.find((r) => r.current);
      if (recording) task.results.unshift(w.automatic(task, recording, "PASS", now()));
      return ok(w.audioQc(task));
    });
    this.on("POST", `/api/v1/tasks/${ID}/audio-qc/decision`, (req, [id]) =>
      this.decide(this.task(id), obj(req.json)),
    );
    this.on("POST", `/api/v1/tasks/${ID}/assign-qc`, () =>
      notInPractice("Choosing a QC Executive"),
    );

    // ------------------------------------------------------------ the participant's page
    this.on("GET", "/api/v1/portal/me", () => ok(this.portal()));
    this.on("POST", "/api/v1/portal/consent", () => ok(this.portal()));

    // ------------------------------------------------------------ downloads and the rest
    for (const path of [
      `/api/v1/tasks/${ID}/export`,
      `/api/v1/recordings/${ID}/consent-form`,
      `/api/v1/recordings/${ID}/metadata`,
      "/api/v1/calls/export",
      // The task list and a project's participants as a file (D-216).
      "/api/v1/tasks/export",
      `/api/v1/projects/${ID}/participants/export/details`,
    ])
      this.on("GET", path, () => notInPractice("Downloading"));
  }

  // ---------------------------------------------------------------- pieces

  private recording(id: string | undefined) {
    for (const task of this.world.visibleTasks()) {
      const recording = task.recordings.find((r) => r.id === id);
      if (recording) return { task, recording };
    }
    return notFound();
  }

  private asset(id: string | undefined) {
    for (const task of this.world.visibleTasks())
      for (const r of task.recordings) if (r.assets.some((a) => a.id === id)) return true;
    return false;
  }

  private call(id: string | undefined) {
    for (const task of this.world.visibleTasks()) {
      const call = task.calls.find((c) => c.id === id);
      if (call) {
        if (!this.world.isModerator(task))
          refuse(403, "FORBIDDEN", "Only the task's moderator works the call");
        return call;
      }
    }
    return notFound();
  }

  /** A closed call's recording arrives once its time has come: stored, and the task Recorded. */
  private settleCalls(task: Task): void {
    for (const call of task.calls) {
      if (call.state !== "WAITING_FOR_RECORDING" || !call.next_fetch_at) continue;
      if (Date.parse(call.next_fetch_at) > Date.now()) continue;
      const started = Date.parse(call.record_started_at ?? call.dialled_at);
      const stopped = Date.parse(call.record_stopped_at ?? now());
      const seconds = Math.max(5, Math.round((stopped - started) / 1000));
      const recording = this.world.finishedRecording(task, seconds);
      task.recordings.unshift(recording);
      task.results.unshift(this.world.automatic(task, recording, "PASS", now()));
      call.state = "RECORDED";
      call.recording_id = recording.id;
      call.next_fetch_at = null;
      call.fetch_attempts = 1;
      call.events.push({ at: now(), kind: "recorded", actor: null, text: "Recording stored" });
      if (task.status === "IN_PROGRESS") this.move(task, "RECORDED", null);
    }
  }

  private transition(task: Task, body: Record<string, unknown>): Reply {
    const to = text(body.to) as TaskStatus;
    const reason = text(body.reason_code) || null;
    const comment = text(body.comment).trim();
    if (!this.world.allowed(task).includes(to))
      refuse(409, "INVALID_TRANSITION", `A task cannot move from ${task.status} to ${to}`);
    if (to === "AUDIO_QC" && task.status === "RECORDED") {
      const missing = this.world.deviceMissing(task);
      if (missing.length)
        refuse(
          422,
          "DEVICE_DETAILS_MISSING",
          `Fill in the device details before sending the task to QC. Missing: ${missing.join("; ")}.`,
        );
      const current = task.recordings.find((r) => r.current)?.assets[0];
      if (current && current.clip_pct > 0)
        refuse(422, "RECORDING_CLIPPED", "The recording is clipped (too loud): record it again.");
      // A QC Executive is chosen for it (here, a sample one).
      task.qc = { id: newId(), name: "Arun Prabhu" };
    }
    if (to === "REJECTED") {
      if (!["AUDIO_QUALITY", "CONSENT_PROBLEM", "WRONG_SPEAKERS", "OTHER"].includes(reason ?? ""))
        refuse(
          422,
          "REASON_REQUIRED",
          "Choose a reason: AUDIO_QUALITY, CONSENT_PROBLEM, OTHER, WRONG_SPEAKERS",
        );
      if (reason === "OTHER" && !comment)
        refuse(422, "COMMENT_REQUIRED", "Explain the reason in the comment");
    }
    if (to === "IN_PROGRESS" && task.status === "RECORDED")
      for (const r of task.recordings) r.current = false;
    if (task.status === "SQC_REVIEW") task.sqcBy = this.world.me?.id ?? null;
    task.reason_code = reason;
    this.move(task, to, this.me(), comment || null);
    return ok(this.world.detail(task));
  }

  /** The QC Executive's decision, with the server's checks (audio_qc/service.decide). */
  private decide(task: Task, body: Record<string, unknown>): Reply {
    const w = this.world;
    if (task.status !== "AUDIO_QC")
      refuse(409, "TASK_NOT_IN_QC", "This task is not waiting for an audio check");
    if (!w.audioQc(task).can_decide) refuse(403, "FORBIDDEN", "You do not decide this task's QC");
    // D-206 (audio_qc/listening.require_listened).
    const wait = w.minTime(task);
    if (wait && wait.wait_seconds > 0)
      refuse(
        409,
        "QC_TOO_SOON",
        `QC takes at least as long as the recording (${lengthWords(wait.length_seconds)}). ${
          task.qcOpenedAt === undefined
            ? "Open the task's QC checklist first: the time counts from then."
            : `You can send your decision in ${lengthWords(wait.wait_seconds)}.`
        }`,
      );
    const outcome = text(body.outcome);
    if (!["PASS", "FAIL", "SEND_BACK_CONSENT"].includes(outcome))
      refuse(422, "VALIDATION_ERROR", "Choose PASS, FAIL or SEND_BACK_CONSENT");
    const comment = text(body.comment).trim();
    let reason = text(body.reason_code) || null;
    const given = answersOf(body.answers);
    const codes = Object.fromEntries(w.sides(task).map((s) => [s.side, s.person.code])) as Record<
      Side,
      string
    >;
    if (outcome === "PASS" || outcome === "SEND_BACK_CONSENT") {
      reason = null;
      const missing = unanswered(given, codes);
      if (missing.length)
        refuse(
          422,
          "CHECKLIST_INCOMPLETE",
          `Answer every question of the checklist first: ${missing[0]}${missing.length > 1 ? ` and ${missing.length - 1} more` : ""}.`,
        );
      const failing = failingAnswers(given);
      if (failing.length) {
        const item = PROJECT.qc_checklist.find((i) => i.key === failing[0]?.key);
        const side = failing[0]?.side;
        refuse(
          422,
          "CHECKLIST_FAILED",
          `The recording fails the checklist (${side ? `${codes[side]}: ` : ""}${item?.question ?? ""}): reject it instead.`,
        );
      }
    } else if (
      !["AUDIO_QUALITY", "CONSENT_PROBLEM", "WRONG_SPEAKERS", "OTHER"].includes(reason ?? "")
    ) {
      refuse(422, "REASON_REQUIRED", "Choose a reason for the rejection.");
    } else if (reason === "OTHER" && !comment) {
      refuse(422, "COMMENT_REQUIRED", "Explain the reason in the comment");
    }
    const wrong = (["A", "B"] as const).filter((s) => given.consent[s] === "no");
    if (outcome === "PASS") {
      const unchecked = (["A", "B"] as const).filter((s) => !given.consent[s]).map((s) => codes[s]);
      if (unchecked.length)
        refuse(
          422,
          "CONSENT_NOT_CHECKED",
          `Check the signed consent form of ${unchecked.join(" and ")} first.`,
        );
      if (wrong.length)
        refuse(
          422,
          "CONSENT_NOT_OK",
          `The signed consent form of ${wrong.map((s) => codes[s]).join(" and ")} is not right: send the task back for its consent form instead.`,
        );
    }
    if (outcome === "SEND_BACK_CONSENT") {
      if (!wrong.length)
        refuse(422, "CONSENT_NOT_MARKED", "Mark No for the consent form that is not right first.");
      if (!comment) refuse(422, "COMMENT_REQUIRED", "Say what is wrong with the consent form.");
    }
    const automatic = task.results.find((r) => r.automated);
    if (outcome === "PASS" && automatic?.outcome === "FAIL" && !comment)
      refuse(422, "COMMENT_REQUIRED", "The automatic check failed: say why it passes anyway");
    const result = w.decision(
      task,
      outcome as "PASS" | "FAIL" | "SEND_BACK_CONSENT",
      reason,
      comment,
      given,
      this.me(),
    );
    task.results.unshift(result);
    task.answers.latest = w.recorded(task, result, given);
    task.answers.draft = null;
    task.answers.draftAt = null;
    // A pass goes to the SQC for the project's random share (10%); in practice, each pass shows
    // the usual path: approved.
    const to: TaskStatus =
      outcome === "PASS" ? "APPROVED" : outcome === "FAIL" ? "REJECTED" : "CONSENT_FIX";
    if (to === "CONSENT_FIX")
      task.consentFix = { comment, by: this.me(), at: now(), sides: [...wrong] };
    task.reason_code = reason;
    this.move(task, to, this.me(), comment || null);
    return ok(w.audioQc(task));
  }

  private documents(person: Person): ParticipantDocuments {
    const moderator = this.world.role === "MODERATOR";
    return {
      consent_mode: "UPLOAD",
      consent_form_pages: PROJECT.consent_form_pages,
      address_proof_pages: PROJECT.address_proof_pages,
      address_proof_pages_required: PROJECT.address_proof_pages_required,
      consent_form: person.consentForm,
      address_proof: person.addressProof,
      earlier: person.earlier,
      may_view_address_proof: moderator,
      may_upload_consent_form: moderator,
      may_upload_address_proof: moderator,
      consent_form_held_by_qc: [],
      consent_form_held_by_other_tasks: 0,
      max_bytes: 10 * 1024 * 1024,
    };
  }

  private details(person: Person) {
    const w = this.world;
    const sessions = [...w.tasks.values()]
      .filter((t) => t.a === person.id || t.b === person.id)
      .map((t) => {
        const current = t.recordings.find((r) => r.current);
        return {
          task_id: t.id,
          task_code: t.code,
          mode: t.mode,
          slot: t.a === person.id ? ("A" as const) : ("B" as const),
          status: t.status,
          created_at: t.created_at,
          other_participant_code: w.personOf(t.a === person.id ? t.b : t.a)?.code ?? "",
          moderator: t.moderator?.name ?? null,
          recordings: t.recordings.length,
          recording_seconds: current ? current.saved_seconds : null,
          recorded_at: null,
          phone_calls: t.calls.length,
        };
      });
    return {
      participant: w.participant(person),
      updated_at: person.created_at,
      added_by: person.mine ? (w.me?.display_name ?? null) : "Project Admin",
      projects: [{ id: PROJECT.id, code: PROJECT.code, name: PROJECT.name }],
      removed: null,
      link: null,
      consent_form: null,
      sessions,
      sessions_total: sessions.length,
      minutes: null,
      calls: null,
    };
  }

  private portal() {
    const w = this.world;
    const person =
      [...w.people.values()].find((p) => p.code === "P000103") ?? [...w.people.values()][0];
    if (!person) return notFound();
    const sessions = [...w.tasks.values()]
      .filter((t) => t.a === person.id || t.b === person.id)
      .map((t) => ({
        task_code: t.code,
        mode: t.mode,
        day: t.created_at.slice(0, 10),
        state: t.status === "APPROVED" ? "Accepted" : t.recordings.length ? "Recorded" : "Planned",
        minutes: t.recordings.find((r) => r.current) ? 9 : null,
      }));
    return {
      participant_code: person.code,
      display_name: person.name,
      dialect: "",
      phone_hint: person.phoneEnd,
      project_name: PROJECT.name,
      language_code: "kok",
      consent_policy_version: PROJECT.consent_policy_version,
      consent_text: PROJECT.consent_text,
      consent_status: person.consentForm ? ("UPLOADED" as const) : null,
      consent_at: person.consentForm?.uploaded_at ?? null,
      sessions,
      accepted_minutes: 9,
      recorded_minutes: 9,
      payable_minutes: 4.5,
      link_expires_at: new Date(Date.now() + 90 * 24 * 3600_000).toISOString(),
    };
  }

  private dashboard() {
    const w = this.world;
    const tasks = w.visibleTasks();
    const recordings = tasks.flatMap((t) =>
      t.recordings.filter((r) => r.current && r.state === "READY"),
    );
    const hours = (rs: typeof recordings) =>
      Math.round((rs.reduce((n, r) => n + r.saved_seconds, 0) / 3600) * 100) / 100;
    const approved = tasks.filter((t) => t.status === "APPROVED");
    const approvedRecordings = approved.flatMap((t) => t.recordings.filter((r) => r.current));
    const byStatus: Record<string, number> = {};
    for (const t of tasks) byStatus[t.status] = (byStatus[t.status] ?? 0) + 1;
    const mode = (m: "FACE_TO_FACE" | "TELEPHONY") => {
      const rs = tasks
        .filter((t) => t.mode === m)
        .flatMap((t) => t.recordings.filter((r) => r.current));
      const ap = approved
        .filter((t) => t.mode === m)
        .flatMap((t) => t.recordings.filter((r) => r.current));
      return {
        mode: m,
        recorded_hours: hours(rs),
        approved_hours: hours(ap),
        effective_hours: hours(rs) * 0.88,
        approved_effective_hours: hours(ap) * 0.88,
        completed_hours: hours(ap) * 0.88,
        recordings: rs.length,
        target_hours_per_day: 4,
      };
    };
    const today = new Date().toISOString().slice(0, 10);
    return {
      view: "worker" as const,
      timezone: "Asia/Kolkata",
      project_id: null,
      projects: [{ id: PROJECT.id, code: PROJECT.code, name: PROJECT.name }],
      recorded_hours: hours(recordings),
      approved_hours: hours(approvedRecordings),
      effective_hours: hours(recordings) * 0.88,
      approved_effective_hours: hours(approvedRecordings) * 0.88,
      completed_hours: hours(approvedRecordings) * 0.88,
      effective_pending: 0,
      recordings: recordings.length,
      target_hours_per_day: 8,
      today_hours: 0,
      by_mode: [mode("FACE_TO_FACE"), mode("TELEPHONY")],
      daily: [
        {
          day: today,
          recorded_hours: hours(recordings),
          approved_hours: hours(approvedRecordings),
          completed_hours: hours(approvedRecordings) * 0.88,
        },
      ],
      tasks_total: tasks.length,
      tasks_approved: approved.length,
      tasks_by_status: byStatus,
      qc: null,
      queues: null,
      team: null,
      storage_bytes: null,
      calls: null,
      options: { languages: ["kok"], dialects: [], districts: ["North Goa", "South Goa"] },
      date_from: null,
      date_to: null,
    };
  }
}

/** Checklist answers as the server reads them: anything else is left out. */
function answersOf(value: unknown): Answers {
  const body = obj(value);
  const pick = (v: unknown) =>
    Object.fromEntries(
      Object.entries(obj(v)).filter(([, a]) => a === "yes" || a === "no"),
    ) as Record<string, "yes" | "no">;
  const speakers = obj(body.speakers);
  const consent = obj(body.consent);
  return {
    conversation: pick(body.conversation),
    speakers: { A: pick(speakers.A), B: pick(speakers.B) },
    consent: Object.fromEntries(
      (["A", "B"] as const)
        .filter((s) => consent[s] === "yes" || consent[s] === "no")
        .map((s) => [s, consent[s]]),
    ) as Answers["consent"],
  };
}

function joined(parts: Float32Array[]): Float32Array {
  const out = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
}

function respond(reply: Reply): Response {
  if (reply.status === 204 || reply.body === undefined)
    return new Response(null, { status: reply.status === 200 ? 204 : reply.status });
  return new Response(JSON.stringify(reply.body), {
    status: reply.status,
    headers: { "content-type": "application/json" },
  });
}
