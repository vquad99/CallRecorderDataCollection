// Practice mode's answers (D-198): each role's steps work as the server's rules say, nothing goes
// to the server, and the sample data stays true to the platform (permissions, client defaults).
// Requirements: ROLE-004, ROLE-006, ROLE-009, FND-021
import { readFileSync } from "node:fs";

import { afterEach, describe, expect, it, vi } from "vitest";

import { CLIENT_QC_CHECKLIST } from "../projects/qcChecklist";
import { PracticeBackend } from "./backend";
import type { PracticeRole } from "./mode";
import { goodAnswers, measure, PROJECT, PROJECT_ID, ROLE_PERMISSIONS } from "./world";

type Json = Record<string, unknown>;

/** A practice backend and a way to ask it, as the page does. */
function practise(role: PracticeRole) {
  const backend = new PracticeBackend(role);
  const ask = async (
    method: string,
    path: string,
    body?: unknown,
    extra: Partial<{ bytes: ArrayBuffer; headers: Record<string, string> }> = {},
  ) => {
    const response = await backend.answer({
      method,
      url: new URL(path, "http://localhost"),
      json: body,
      bytes: extra.bytes ?? null,
      headers: new Headers(extra.headers ?? {}),
    });
    const text = await response.text();
    return { status: response.status, body: (text ? JSON.parse(text) : null) as Json };
  };
  return { backend, ask };
}

const items = (r: { body: Json }) => r.body.items as Json[];
const byCode = (rows: Json[], code: string) => {
  const row = rows.find((r) => r.task_code === code);
  if (!row) throw new Error(`no task ${code}`);
  return row.id as string;
};
const pdf = new TextEncoder().encode("%PDF-1.4 practice").buffer;
const upload = (kind: "consent-form" | "address-proof", type = "application/pdf") => ({
  bytes: pdf,
  headers: { "Content-Type": type, "X-File-Name": `${kind}.pdf` },
});

afterEach(() => {
  vi.useRealTimers();
});

describe("the sample data stays true to the platform", () => {
  it("gives each role the permissions the server's role table gives it", () => {
    // backend/app/core/permissions.py is the one source (ROLE-009).
    const source = readFileSync("../backend/app/core/permissions.py", "utf8");
    const perms = new Map(
      [...source.matchAll(/^ {4}([A-Z_]+) = "([a-z_.]+)"$/gm)].map((m) => [m[1], m[2]]),
    );
    for (const role of ["MODERATOR", "QC_EXECUTIVE", "SQC"] as const) {
      const block = new RegExp(`Role\\.${role}: frozenset\\(\\s*\\{([^}]*)\\}`).exec(source)?.[1];
      expect(block, role).toBeTruthy();
      const want = [...(block ?? "").matchAll(/Perm\.([A-Z_]+)/g)].map((m) => perms.get(m[1]));
      expect([...ROLE_PERMISSIONS[role]].sort(), role).toEqual(want.sort());
    }
  });

  it("uses the client's QC checklist, a two-page signed form and a two-page address proof", () => {
    expect(PROJECT.qc_checklist).toEqual(CLIENT_QC_CHECKLIST);
    expect(PROJECT.consent_mode).toBe("UPLOAD");
    expect(PROJECT.consent_form_pages).toBe(2);
    // D-200: as a new project on the server, page 2 of the address proof is optional.
    expect([PROJECT.address_proof_pages, PROJECT.address_proof_pages_required]).toEqual([2, 1]);
    expect(PROJECT.recording_reminders.speaker_id_words).toBe("DIGITS");
  });
});

describe("a request practice has no answer for", () => {
  it("is refused and noted, never passed on", async () => {
    const { backend, ask } = practise("MODERATOR");
    const r = await ask("POST", "/api/v1/users", { email: "x@example.org" });
    expect(r.status).toBe(409);
    expect((r.body.error as Json).code).toBe("NOT_IN_PRACTICE");
    expect(backend.refused).toEqual(["POST /api/v1/users"]);
  });
});

describe("practising as a moderator", () => {
  it("signs in as a moderator with a pretend phone line", async () => {
    const { ask } = practise("MODERATOR");
    const me = (await ask("GET", "/api/v1/auth/me")).body;
    expect(me.roles).toEqual(["MODERATOR"]);
    expect(me.telephony_agent_id).toBe("80001");
    expect(me.session_idle_minutes).toBe(0);
    const status = (await ask("GET", "/api/v1/telephony/status")).body;
    expect(status.seat_login).toBeNull(); // the real line would find nothing to sign in
  });

  it("records face to face once both people's papers are in, then sends it to QC", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { ask } = practise("MODERATOR");
    const list = await ask("GET", "/api/v1/tasks");
    expect(items(list).map((t) => t.task_code)).toEqual([
      "T000211",
      "T000212",
      "T000205",
      "T000201",
    ]);
    const id = byCode(items(list), "T000211");
    let task = (await ask("GET", `/api/v1/tasks/${id}`)).body;
    expect(task.consent_missing).toEqual(["A", "B"]);
    expect(task.address_proof_missing).toEqual(["A", "B"]);
    expect((task.participant_a as Json).speaker_id).toBe("101");
    expect(task.allowed_transitions).toEqual(["IN_PROGRESS"]);

    expect(
      (await ask("POST", `/api/v1/tasks/${id}/transition`, { to: "IN_PROGRESS" })).status,
    ).toBe(200);
    const start = { native_sample_rate: 16000, channel_count: 1 };
    const refused = await ask("POST", `/api/v1/tasks/${id}/recordings`, start);
    expect(refused.status).toBe(409);
    expect((refused.body.error as Json).code).toBe("CONSENT_MISSING");

    const people = [(task.participant_a as Json).id, (task.participant_b as Json).id] as string[];
    const docs = `/api/v1/projects/${PROJECT_ID}/participants`;
    // A single photo is refused: the form has two pages (D-196).
    const photo = await ask(
      "POST",
      `${docs}/${people[0]}/documents/consent-form`,
      undefined,
      upload("consent-form", "image/jpeg"),
    );
    expect((photo.body.error as Json).code).toBe("CONSENT_FORM_PAGES");
    for (const person of people) {
      expect(
        (
          await ask(
            "POST",
            `${docs}/${person}/documents/consent-form`,
            undefined,
            upload("consent-form"),
          )
        ).status,
      ).toBe(201);
      expect(
        (
          await ask(
            "POST",
            `${docs}/${person}/documents/address-proof`,
            undefined,
            upload("address-proof"),
          )
        ).status,
      ).toBe(201);
    }
    task = (await ask("GET", `/api/v1/tasks/${id}`)).body;
    expect(task.consent_missing).toEqual([]);

    expect(
      (await ask("POST", `/api/v1/tasks/${id}/recordings`, { ...start, native_sample_rate: 48000 }))
        .status,
    ).toBe(422);
    const recording = (await ask("POST", `/api/v1/tasks/${id}/recordings`, start)).body;
    // Two seconds of a tone at half scale, then a second of quiet.
    const sound = new Float32Array(16000 * 3).map((_, i) =>
      i < 32000 ? 0.5 * Math.sin(i / 5) : 0,
    );
    expect(
      (
        await ask("PUT", `/api/v1/recordings/${recording.id}/chunks/0`, undefined, {
          bytes: sound.buffer,
        })
      ).status,
    ).toBe(204);
    const completing = (
      await ask("POST", `/api/v1/recordings/${recording.id}/complete`, { chunk_count: 1 })
    ).body;
    expect(completing.state).toBe("PROCESSING");
    await vi.advanceTimersByTimeAsync(1100);
    const ready = (await ask("GET", `/api/v1/recordings/${recording.id}`)).body;
    expect(ready.state).toBe("READY");
    const asset = (ready.assets as Json[])[0] as Json;
    expect(asset.duration_ms).toBe(3000);
    expect(asset.silence_pct).toBeCloseTo(33.3, 0);
    expect(asset.clip_pct).toBe(0);

    task = (await ask("GET", `/api/v1/tasks/${id}`)).body;
    expect(task.status).toBe("RECORDED");
    expect(task.allowed_transitions).toEqual(["AUDIO_QC", "IN_PROGRESS"]);
    const early = await ask("POST", `/api/v1/tasks/${id}/transition`, { to: "AUDIO_QC" });
    expect((early.body.error as Json).code).toBe("DEVICE_DETAILS_MISSING");
    const device = {
      device_make: "Nokia",
      device_model: "G21",
      bluetooth_earphones: false,
      wired_earphones: false,
      loudspeaker_on: false,
    };
    const saved = await ask("PUT", `/api/v1/tasks/${id}/device-details`, {
      participants: [
        { side: "A", ...device },
        { side: "B", ...device, device_make: "Apple", device_model: "iPhone 13" },
      ],
    });
    expect(saved.body.complete).toBe(true);
    // Face to face, one device records both: B's details are A's, whatever was sent (D-211).
    const both = (saved.body.participants as Json[]).map((p) => p.details);
    expect(both).toEqual([device, device]);
    const sent = await ask("POST", `/api/v1/tasks/${id}/transition`, { to: "AUDIO_QC" });
    expect(sent.body.status).toBe("AUDIO_QC");
  });

  it("works a pretend phone call through to its recording", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { ask } = practise("MODERATOR");
    const id = byCode(items(await ask("GET", "/api/v1/tasks")), "T000212");
    expect((await ask("POST", `/api/v1/tasks/${id}/calls`)).status).toBe(409); // not started
    await ask("POST", `/api/v1/tasks/${id}/transition`, { to: "IN_PROGRESS" });
    const call = (await ask("POST", `/api/v1/tasks/${id}/calls`)).body;
    expect(call.state).toBe("DIALLING");
    const early = await ask("POST", `/api/v1/calls/${call.id}/close`, { note: "" });
    expect((early.body.error as Json).code).toBe("CHECKLIST_INCOMPLETE");
    await ask("POST", `/api/v1/calls/${call.id}/checklist`, { item: "A_JOINED", done: true });
    await ask("POST", `/api/v1/calls/${call.id}/call-b`);
    await ask("POST", `/api/v1/calls/${call.id}/checklist`, { item: "B_JOINED", done: true });
    await ask("POST", `/api/v1/calls/${call.id}/recording/start`);
    await vi.advanceTimersByTimeAsync(20_000);
    await ask("POST", `/api/v1/calls/${call.id}/recording/stop`);
    expect((await ask("POST", `/api/v1/calls/${call.id}/close`, { note: "" })).body.state).toBe(
      "WAITING_FOR_RECORDING",
    );
    await vi.advanceTimersByTimeAsync(3100);
    const calls = (await ask("GET", `/api/v1/tasks/${id}/calls`)).body as unknown as Json[];
    expect(calls[0]?.state).toBe("RECORDED");
    const task = (await ask("GET", `/api/v1/tasks/${id}`)).body;
    expect(task.status).toBe("RECORDED");
    const recordings = (await ask("GET", `/api/v1/tasks/${id}/recordings`))
      .body as unknown as Json[];
    expect(((recordings[0]?.assets as Json[])[0] as Json).channels).toBe(2);
  });

  it("sends a consent form QC found wrong back to QC only once it is photographed again", async () => {
    const { ask } = practise("MODERATOR");
    const id = byCode(items(await ask("GET", "/api/v1/tasks")), "T000205");
    const task = (await ask("GET", `/api/v1/tasks/${id}`)).body;
    expect(task.status).toBe("CONSENT_FIX");
    const early = await ask("POST", `/api/v1/tasks/${id}/consent-fix/send-to-qc`, { comment: "" });
    expect((early.body.error as Json).code).toBe("CONSENT_FORM_NOT_REPLACED");
    const person = (task.participant_a as Json).id as string;
    await ask(
      "POST",
      `/api/v1/projects/${PROJECT_ID}/participants/${person}/documents/consent-form`,
      undefined,
      upload("consent-form"),
    );
    const sent = await ask("POST", `/api/v1/tasks/${id}/consent-fix/send-to-qc`, { comment: "" });
    expect(sent.body.status).toBe("AUDIO_QC");
  });

  it("adds a participant and makes a task with them", async () => {
    const { ask } = practise("MODERATOR");
    const people = `/api/v1/projects/${PROJECT_ID}/participants`;
    expect(
      (await ask("POST", people, { display_label: "Old", age: 70, gender: "MALE" })).status,
    ).toBe(422);
    const added = await ask("POST", people, {
      display_label: "Asha Kamat",
      age: 30,
      gender: "FEMALE",
      phone: "+919800001234",
    });
    expect(added.status).toBe(201);
    expect(added.body.participant_code).toBe("P000111");
    const list = items(await ask("GET", people));
    const other = list.find((p) => p.participant_code === "P000107");
    const task = (a: unknown, b: unknown) =>
      ask("POST", "/api/v1/tasks", {
        project_id: PROJECT_ID,
        recording_mode: "FACE_TO_FACE",
        participant_a_id: a,
        participant_b_id: b,
        priority: "NORMAL",
        due_at: null,
      });
    // D-206: Speaker 1 (participant A) has the lower speaker ID.
    const reversed = await task(added.body.id, other?.id);
    expect(reversed.status).toBe(422);
    expect(reversed.body.error).toMatchObject({
      code: "SPEAKER_ORDER",
      message:
        "Speaker 1 must have the lower speaker ID. Swap them: P000107 (speaker ID 107) as participant A (Speaker 1), P000111 (speaker ID 111) as participant B (Speaker 2).",
    });
    const made = await task(other?.id, added.body.id);
    expect(made.status).toBe(201);
    expect(made.body.status).toBe("ASSIGNED");
    expect(items(await ask("GET", "/api/v1/tasks"))).toHaveLength(5);
  });
});

describe("practising as a QC Executive", () => {
  it("passes only with every answer given, and rejects only with a reason", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const { ask } = practise("QC_EXECUTIVE");
    const list = items(await ask("GET", "/api/v1/tasks"));
    expect(list.map((t) => t.status)).toEqual(["AUDIO_QC", "AUDIO_QC"]);
    const id = byCode(list, "T000190");
    const view = (await ask("GET", `/api/v1/tasks/${id}/audio-qc`)).body;
    expect(view.can_decide).toBe(true);
    const opened = (await ask("GET", `/api/v1/tasks/${id}/audio-qc/checklist`)).body;
    expect(opened.can_answer).toBe(true);
    // D-206: QC waits the length of what Listen plays, from the first opening.
    expect(opened.min_time).toEqual({ length_seconds: 24, wait_seconds: 24 });
    vi.setSystemTime(Date.now() + 20_000);
    const soon = await ask("POST", `/api/v1/tasks/${id}/audio-qc/decision`, {
      outcome: "PASS",
      comment: "",
      answers: goodAnswers(),
    });
    expect(soon.status).toBe(409);
    expect(soon.body.error).toMatchObject({
      code: "QC_TOO_SOON",
      message:
        "QC takes at least as long as the recording (24 s). You can send your decision in 4 s.",
    });
    vi.setSystemTime(Date.now() + 4_000);
    expect((await ask("GET", `/api/v1/tasks/${id}/audio-qc/checklist`)).body.min_time).toEqual({
      length_seconds: 24,
      wait_seconds: 0,
    });

    const bare = await ask("POST", `/api/v1/tasks/${id}/audio-qc/decision`, {
      outcome: "PASS",
      comment: "",
      answers: { conversation: {}, speakers: {}, consent: {} },
    });
    expect((bare.body.error as Json).code).toBe("CHECKLIST_INCOMPLETE");
    const noReason = await ask("POST", `/api/v1/tasks/${id}/audio-qc/decision`, {
      outcome: "FAIL",
      comment: "",
    });
    expect((noReason.body.error as Json).code).toBe("REASON_REQUIRED");
    const wrongForm = { ...goodAnswers(), consent: { A: "no" as const, B: "yes" as const } };
    const notOk = await ask("POST", `/api/v1/tasks/${id}/audio-qc/decision`, {
      outcome: "PASS",
      comment: "",
      answers: wrongForm,
    });
    expect((notOk.body.error as Json).code).toBe("CONSENT_NOT_OK");

    const saved = await ask("PUT", `/api/v1/tasks/${id}/audio-qc/draft`, goodAnswers());
    expect(saved.status).toBe(200);
    const passed = await ask("POST", `/api/v1/tasks/${id}/audio-qc/decision`, {
      outcome: "PASS",
      comment: "",
      answers: goodAnswers(),
    });
    expect(passed.body.task_status).toBe("APPROVED");
    expect(passed.body.can_decide).toBe(false);
  });

  it("sends a task back for a consent form with what is wrong", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const { ask } = practise("QC_EXECUTIVE");
    const id = byCode(items(await ask("GET", "/api/v1/tasks")), "T000191");
    // D-206: never opened, the time has not started.
    const unopened = await ask("POST", `/api/v1/tasks/${id}/audio-qc/decision`, {
      outcome: "FAIL",
      reason_code: "OTHER",
      comment: "x",
    });
    expect(unopened.body.error).toMatchObject({
      code: "QC_TOO_SOON",
      message:
        "QC takes at least as long as the recording (24 s). Open the task's QC checklist first: the time counts from then.",
    });
    await ask("GET", `/api/v1/tasks/${id}/audio-qc/checklist`);
    vi.setSystemTime(Date.now() + 24_000);
    const answers = { ...goodAnswers(), consent: { A: "yes" as const, B: "no" as const } };
    const silent = await ask("POST", `/api/v1/tasks/${id}/audio-qc/decision`, {
      outcome: "SEND_BACK_CONSENT",
      comment: "",
      answers,
    });
    expect((silent.body.error as Json).code).toBe("COMMENT_REQUIRED");
    const sent = await ask("POST", `/api/v1/tasks/${id}/audio-qc/decision`, {
      outcome: "SEND_BACK_CONSENT",
      comment: "Not signed",
      answers,
    });
    expect(sent.body.task_status).toBe("CONSENT_FIX");
  });
});

describe("practising as the SQC", () => {
  it("approves or rejects with a reason, and keeps seeing what they decided", async () => {
    const { ask } = practise("SQC");
    const list = items(await ask("GET", "/api/v1/tasks"));
    expect(list.map((t) => t.status)).toEqual(["SQC_REVIEW", "SQC_REVIEW"]);
    const [first, second] = list.map((t) => t.id as string);
    const task = (await ask("GET", `/api/v1/tasks/${first}`)).body;
    expect(task.allowed_transitions).toEqual(["APPROVED", "REJECTED"]);
    const answers = (await ask("GET", `/api/v1/tasks/${first}/audio-qc/checklist`)).body;
    expect((answers.latest as Json).outcome).toBe("PASS");
    expect(
      (await ask("POST", `/api/v1/tasks/${first}/transition`, { to: "APPROVED", comment: "" })).body
        .status,
    ).toBe("APPROVED");
    const noReason = await ask("POST", `/api/v1/tasks/${second}/transition`, {
      to: "REJECTED",
      comment: "",
    });
    expect((noReason.body.error as Json).code).toBe("REASON_REQUIRED");
    await ask("POST", `/api/v1/tasks/${second}/transition`, {
      to: "REJECTED",
      reason_code: "AUDIO_QUALITY",
      comment: "",
    });
    expect(items(await ask("GET", "/api/v1/tasks")).map((t) => t.status)).toEqual([
      "APPROVED",
      "REJECTED",
    ]);
  });
});

describe("practising the participant's page", () => {
  it("shows a sample participant's page and no staff session", async () => {
    const { ask } = practise("PARTICIPANT");
    expect((await ask("GET", "/api/v1/auth/me")).status).toBe(401);
    const page = (await ask("GET", "/api/v1/portal/me")).body;
    expect(page.participant_code).toBe("P000103");
    expect(page.consent_status).toBe("UPLOADED");
  });
});

describe("measuring practice sound", () => {
  it("finds clipping, silence and long pauses", () => {
    const rate = 1000;
    const loud = new Float32Array(rate * 2).fill(1);
    expect(measure(loud, rate, 1).clip).toBe(100);
    const quiet = new Float32Array(rate * 10);
    quiet.fill(0.2, 0, rate);
    quiet.fill(0.2, rate * 9);
    const m = measure(quiet, rate, 1);
    expect(m.silence).toBeCloseTo(80, 0);
    expect(m.longPauses).toBe(1);
    expect(m.seconds).toBe(10);
  });
});
