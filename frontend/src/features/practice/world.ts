// Practice mode's sample platform (D-198): one sample project with sample people and tasks at
// every step a role meets, held in this page's memory only, and what the server would answer
// about them. It follows the server's rules where a person practises a step (which status may
// follow which, what QC must answer before a pass, what a task waits for), so the screens behave
// as they do for real. Nothing here is real: names, numbers and recordings are made up, and it is
// all gone when the page is closed or loaded again.
import type { Me } from "../../api/auth";
import type {
  AudioQcView,
  Answers,
  ChecklistView,
  MinTime,
  QcCheck,
  QcResult,
} from "../../api/audioQc";
import type { RecordedAnswers } from "../../api/audioQc";
import type { DeviceDetails, DeviceValues } from "../../api/devices";
import type { Project } from "../../api/projects";
import type { Asset, Recording } from "../../api/recordings";
import type { Call } from "../../api/telephony";
import type {
  Participant,
  ParticipantDocument,
  Party,
  TaskDetail,
  TaskListItem,
  TaskStatus,
  TimelineEntry,
} from "../../api/work";
import { CLIENT_QC_CHECKLIST } from "../projects/qcChecklist";
import { CLIENT_REMINDERS } from "../projects/reminders";
import { CLIENT_AGE_BANDS } from "../projects/targets";
import type { PracticeRole } from "./mode";

// ------------------------------------------------------------------ ids and times

let counter = 0;
/** A new id in the form every id of the platform has (the pages check it is a UUID). */
export function newId(): string {
  counter += 1;
  return `5a3e1000-0000-4000-8000-${counter.toString(16).padStart(12, "0")}`;
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const START = Date.now();
/** A time `ms` before practice started, as the server writes times. */
export const ago = (ms: number): string => new Date(START - ms).toISOString();
export const now = (): string => new Date().toISOString();

// ------------------------------------------------------------------ people

/** What each role may do, as the server's role table gives it (backend app/core/permissions.py;
 * a test checks the two match). */
export const ROLE_PERMISSIONS: Record<Exclude<PracticeRole, "PARTICIPANT">, string[]> = {
  MODERATOR: [
    "projects.view",
    "participants.view",
    "participants.contact",
    "participants.add_own",
    "consent.view",
    "tasks.view",
    "tasks.create_own",
    "calls.start",
    "calls.end",
    "recordings.create",
    "recordings.view",
    "dashboard.view",
    "notes.view",
  ],
  QC_EXECUTIVE: [
    "projects.view",
    "participants.view",
    "tasks.view",
    "recordings.view",
    "audio_qc.review",
    "dashboard.view",
    "notes.view",
  ],
  SQC: [
    "projects.view",
    "participants.view",
    "tasks.view",
    "recordings.view",
    "sqc.review",
    "dashboard.view",
    "notes.view",
  ],
};

const NAMES: Record<Exclude<PracticeRole, "PARTICIPANT">, string> = {
  MODERATOR: "Practice Moderator",
  QC_EXECUTIVE: "Practice QC Executive",
  SQC: "Practice SQC",
};

/** Other (made-up) staff the sample tasks name. */
const STAFF = {
  meena: { id: newId(), name: "Meena Shetty" },
  arun: { id: newId(), name: "Arun Prabhu" },
  admin: { id: newId(), name: "Project Admin" },
};

interface Person {
  id: string;
  code: string;
  /** The speaker ID the export and the speaker use ("101" for P000101). */
  speakerId: string;
  name: string;
  phoneEnd: string;
  gender: "MALE" | "FEMALE";
  age: number;
  district: string;
  pincode: string;
  /** Added by the practising moderator (they see and may change these). */
  mine: boolean;
  consentForm: ParticipantDocument | null;
  addressProof: ParticipantDocument | null;
  earlier: ParticipantDocument[];
  created_at: string;
}

type Side = "A" | "B";

interface DeviceEntry extends DeviceValues {
  filled_by: string | null;
  filled_at: string | null;
}

interface Task {
  id: string;
  code: string;
  mode: "TELEPHONY" | "FACE_TO_FACE";
  status: TaskStatus;
  priority: TaskListItem["priority"];
  a: string;
  b: string;
  moderator: { id: string; name: string } | null;
  qc: { id: string; name: string } | null;
  created_at: string;
  due_at: string | null;
  reason_code: string | null;
  timeline: TimelineEntry[];
  recordings: Recording[];
  calls: Call[];
  devices: Record<Side, DeviceEntry>;
  /** Automatic checks and decisions, newest first. */
  results: QcResult[];
  answers: { latest: RecordedAnswers | null; draft: Answers | null; draftAt: string | null };
  /** QC found these people's signed forms not right (CONSENT_FIX). */
  consentFix: { comment: string; by: string; at: string; sides: Side[] } | null;
  /** The SQC decided it (they still see it in their list). */
  sqcBy: string | null;
  /** When its QC Executive first opened its checklist (D-206), in ms. */
  qcOpenedAt?: number;
}

/** D-206 in practice: QC waits the length of what Listen plays, the sample conversation
 * (public/practice/sample-conversation.wav, 24 s), not the sample recording's own length. */
export const PRACTICE_LISTEN_SECONDS = 24;

// ------------------------------------------------------------------ the sample project

export const PROJECT_ID = newId();

/** The sample project: the first client's rules, as a new project starts (the Rules tab's
 * defaults), signed paper consent forms of two pages, both kinds of recording. */
export const PROJECT: Project = {
  id: PROJECT_ID,
  code: "PRACTICE",
  name: "Practice project (sample data)",
  status: "ACTIVE",
  allows_telephony: true,
  allows_face_to_face: true,
  target_telephony_hours_per_day: "4.00",
  target_face_to_face_hours_per_day: "4.00",
  created_at: ago(30 * DAY),
  updated_at: ago(2 * DAY),
  description:
    "A sample project for practice. Its people, tasks and recordings are made up; nothing done " +
    "here is saved.",
  phone_visibility_policy: "ADMINS_ONLY",
  consent_policy_version: "1",
  consent_text:
    "I agree to take part in a recorded conversation for a speech data project. My recording " +
    "may be used to build and test speech technology.",
  speaker_min_age: 20,
  speaker_max_age: 60,
  required_speaker_details: [
    "age",
    "gender",
    "current_state",
    "current_district",
    "current_pincode",
    "native_state",
    "district",
    "native_pincode",
    "native_language",
    "education",
    "education_medium",
    "recording_state",
    "recording_district",
    "recording_pincode",
  ],
  // The client's rules since 2026-12-18 (D-213): minutes of speaking time, not conversations.
  max_conversations_per_speaker: null,
  max_speaking_minutes_per_speaker: 30,
  unique_pairs: true,
  speakers_in_id_order: true,
  payment_details_required: false,
  moderator_participants_need_approval: false,
  task_hold_hours: null,
  consent_mode: "UPLOAD",
  consent_form_pages: 2,
  address_proof_pages: 2,
  address_proof_pages_required: 1,
  sqc_percent: 10,
  qc_takes_recording_length: true,
  qc_checklist: [...CLIENT_QC_CHECKLIST],
  device_fields: [
    "device_make",
    "device_model",
    "bluetooth_earphones",
    "wired_earphones",
    "loudspeaker_on",
  ],
  recording_reminders: CLIENT_REMINDERS,
  pause_limit_seconds: 3,
  long_pauses_need_review: false,
  progress_counts: "EFFECTIVE",
  target_hours: "100",
  target_speakers: 200,
  target_conversations: 300,
  target_age_bands: [...CLIENT_AGE_BANDS],
  target_gender: { MALE: 50, FEMALE: 50 },
  target_modes: { FACE_TO_FACE: 50, TELEPHONY: 50 },
  target_districts: [],
  export_layout: "CLIENT",
  speaker_id_style: "NUMBER",
  conversation_id_style: "CON_NUMBER",
  audio_name_pattern: "{a}_{b}_{a_pin}_{b_pin}_{conversation}",
  status_reason: null,
  status_changed_at: null,
  languages: [{ language_code: "kok", dialect: "" }],
  audio_rules: [
    {
      mode: "FACE_TO_FACE",
      sample_rate: 16000,
      bit_depth: 16,
      channels: 1,
      max_silence_pct: "25.00",
      max_clipping_pct: "0.000",
      min_duration_seconds: 0,
      max_duration_seconds: null,
    },
    {
      mode: "TELEPHONY",
      sample_rate: 16000,
      bit_depth: 16,
      channels: 2,
      max_silence_pct: "25.00",
      max_clipping_pct: "0.000",
      min_duration_seconds: 0,
      max_duration_seconds: null,
    },
  ],
  retention_rules: [],
  accepts_new_work: true,
};

// ------------------------------------------------------------------ the state

export class World {
  readonly role: PracticeRole;
  readonly me: Me | null;
  readonly people = new Map<string, Person>();
  readonly tasks = new Map<string, Task>();
  private codes = { person: 110, task: 210 };

  constructor(role: PracticeRole) {
    this.role = role;
    this.me =
      role === "PARTICIPANT"
        ? null
        : {
            id: newId(),
            email: `${role.toLowerCase().replace("_", "-")}@practice.example`,
            display_name: NAMES[role],
            roles: [role],
            permissions: ROLE_PERMISSIONS[role],
            project_ids: [PROJECT_ID],
            mfa_enabled: false,
            viewer: null,
            // No sign-out warning in practice: nothing here keeps a session.
            session_idle_minutes: 0,
            // A moderator's phone line, as a seat with its password saved (D-133); in practice
            // it is pretend (practice/line.ts) and never reaches the phone system.
            ...(role === "MODERATOR"
              ? { telephony_agent_id: "80001", telephony_has_password: true }
              : {}),
          };
    this.seed();
  }

  private person(
    code: number,
    name: string,
    gender: Person["gender"],
    age: number,
    phoneEnd: string,
    papers: boolean,
    mine: boolean,
  ): Person {
    const p: Person = {
      id: newId(),
      code: `P${String(code).padStart(6, "0")}`,
      speakerId: String(code).padStart(3, "0"),
      name,
      phoneEnd,
      gender,
      age,
      district: code % 2 ? "North Goa" : "South Goa",
      pincode: code % 2 ? "403001" : "403601",
      mine,
      consentForm: null,
      addressProof: null,
      earlier: [],
      created_at: ago(10 * DAY - code * HOUR),
    };
    if (papers) {
      p.consentForm = this.document("CONSENT_FORM", `consent-form-${p.code}.pdf`, STAFF.admin.name);
      p.addressProof = this.document(
        "ADDRESS_PROOF",
        `address-proof-${p.code}.pdf`,
        STAFF.admin.name,
      );
    }
    this.people.set(p.id, p);
    return p;
  }

  document(kind: ParticipantDocument["kind"], file: string, by: string, size = 412_000) {
    return {
      id: newId(),
      kind,
      file_name: file,
      content_type: "application/pdf",
      size_bytes: size,
      sha256: "0".repeat(64),
      uploaded_by: by,
      uploaded_at: ago(3 * DAY),
      replaced_by: null,
      replaced_at: null,
    } satisfies ParticipantDocument;
  }

  private seed(): void {
    const moderator =
      this.role === "MODERATOR" && this.me ? { id: this.me.id, name: this.me.display_name } : null;
    const meena = { id: STAFF.meena.id, name: STAFF.meena.name };
    const qc =
      this.role === "QC_EXECUTIVE" && this.me
        ? { id: this.me.id, name: this.me.display_name }
        : { ...STAFF.arun };
    const mine = this.role === "MODERATOR";

    // The moderator's own people: two without their papers yet, two with.
    const anita = this.person(101, "Anita Naik", "FEMALE", 29, "4410", false, mine);
    const rohan = this.person(102, "Rohan Gawas", "MALE", 34, "7781", false, mine);
    const sneha = this.person(103, "Sneha Kamat", "FEMALE", 41, "2093", true, mine);
    const vishal = this.person(104, "Vishal Parab", "MALE", 26, "5528", true, mine);
    const pooja = this.person(105, "Pooja Desai", "FEMALE", 38, "6604", true, mine);
    const kiran = this.person(106, "Kiran Sawant", "MALE", 45, "1187", true, mine);
    this.person(107, "Divya Gaonkar", "FEMALE", 23, "3349", true, mine);
    this.person(108, "Nikhil Shirodkar", "MALE", 31, "9062", true, mine);
    // People of other moderators' tasks.
    const others = [
      this.person(91, "Savita Kerkar", "FEMALE", 52, "2210", true, false),
      this.person(92, "Prakash Naik", "MALE", 47, "8131", true, false),
      this.person(93, "Leena Fernandes", "FEMALE", 36, "4072", true, false),
      this.person(94, "Ajay Kunkolienkar", "MALE", 28, "6655", true, false),
      this.person(95, "Reshma Bandodkar", "FEMALE", 33, "3920", true, false),
      this.person(96, "Sameer Volvoikar", "MALE", 40, "7314", true, false),
      this.person(97, "Tanvi Haldankar", "FEMALE", 27, "5167", true, false),
      this.person(98, "Ganesh Mandrekar", "MALE", 55, "9208", true, false),
    ] as const;

    const add = (
      t: Omit<
        Task,
        | "id"
        | "timeline"
        | "recordings"
        | "calls"
        | "devices"
        | "results"
        | "answers"
        | "consentFix"
        | "sqcBy"
        | "reason_code"
        | "priority"
        | "due_at"
        | "qc"
      > &
        Partial<Task>,
    ) => {
      const task: Task = {
        id: newId(),
        timeline: [],
        recordings: [],
        calls: [],
        devices: { A: emptyDevice(), B: emptyDevice() },
        results: [],
        answers: { latest: null, draft: null, draftAt: null },
        consentFix: null,
        sqcBy: null,
        reason_code: null,
        priority: "NORMAL",
        due_at: null,
        qc: null,
        ...t,
      };
      task.timeline.push(
        entry("status", STAFF.admin.name, "created", null, "DRAFT", task.created_at),
      );
      if (task.moderator)
        task.timeline.push(
          entry(
            "assignment",
            STAFF.admin.name,
            `Moderator: ${task.moderator.name}`,
            null,
            null,
            task.created_at,
          ),
          entry("status", null, "DRAFT -> ASSIGNED", "DRAFT", "ASSIGNED", task.created_at),
        );
      this.tasks.set(task.id, task);
      return task;
    };
    const recorded = (
      task: Task,
      minutes: number,
      by: string,
      at: number,
      check: "PASS" | "NEEDS_REVIEW" = "PASS",
    ) => {
      task.timeline.push(
        entry(
          "status",
          by,
          "ASSIGNED -> IN_PROGRESS",
          "ASSIGNED",
          "IN_PROGRESS",
          ago(at + 40 * MINUTE),
        ),
      );
      const recording = this.finishedRecording(task, minutes * 60);
      task.recordings.push(recording);
      task.results.unshift(this.automatic(task, recording, check, ago(at + 4 * MINUTE)));
      // Face to face, one device records both speakers (D-211).
      const other = task.mode === "TELEPHONY";
      task.devices = { A: filledDevice(by, ago(at)), B: filledDevice(by, ago(at), other) };
      task.timeline.push(
        entry(
          "status",
          null,
          "IN_PROGRESS -> RECORDED",
          "IN_PROGRESS",
          "RECORDED",
          ago(at + 4 * MINUTE),
        ),
        entry("status", by, "RECORDED -> AUDIO_QC", "RECORDED", "AUDIO_QC", ago(at)),
      );
    };

    if (this.role === "MODERATOR" || this.role === "PARTICIPANT") {
      // Face to face, waiting for both people's papers: photograph them, fill the devices, record.
      add({
        code: "T000211",
        mode: "FACE_TO_FACE",
        status: "ASSIGNED",
        a: anita.id,
        b: rohan.id,
        moderator,
        created_at: ago(2 * HOUR),
        due_at: ago(-2 * DAY),
        priority: "HIGH",
      });
      // A phone call: both people's papers are in, ready to call.
      add({
        code: "T000212",
        mode: "TELEPHONY",
        status: "ASSIGNED",
        a: sneha.id,
        b: vishal.id,
        moderator,
        created_at: ago(3 * HOUR),
      });
      // QC found Pooja's signed form not right: photograph it again and send the task back.
      const fix = add({
        code: "T000205",
        mode: "TELEPHONY",
        status: "CONSENT_FIX",
        a: pooja.id,
        b: kiran.id,
        moderator,
        created_at: ago(3 * DAY),
        qc: { ...STAFF.arun },
      });
      recorded(fix, 7, moderator?.name ?? meena.name, 2 * DAY);
      fix.consentFix = {
        comment: "Page 2 of the form is missing; the signature is not visible.",
        by: STAFF.arun.name,
        at: ago(DAY),
        sides: ["A"],
      };
      fix.timeline.push(
        entry(
          "status",
          STAFF.arun.name,
          "AUDIO_QC -> CONSENT_FIX",
          "AUDIO_QC",
          "CONSENT_FIX",
          ago(DAY),
          "Page 2 of the form is missing; the signature is not visible.",
        ),
      );
      // Done earlier: approved.
      const done = add({
        code: "T000201",
        mode: "FACE_TO_FACE",
        status: "APPROVED",
        a: sneha.id,
        b: kiran.id,
        moderator,
        created_at: ago(6 * DAY),
        qc: { ...STAFF.arun },
      });
      recorded(done, 9, moderator?.name ?? meena.name, 5 * DAY);
      done.timeline.push(
        entry(
          "status",
          STAFF.arun.name,
          "AUDIO_QC -> APPROVED",
          "AUDIO_QC",
          "APPROVED",
          ago(4 * DAY),
        ),
      );
    }
    if (this.role === "QC_EXECUTIVE") {
      const t1 = add({
        code: "T000190",
        mode: "FACE_TO_FACE",
        status: "AUDIO_QC",
        a: others[0].id,
        b: others[1].id,
        moderator: meena,
        qc,
        created_at: ago(2 * DAY),
      });
      recorded(t1, 8, meena.name, 3 * HOUR);
      const t2 = add({
        code: "T000191",
        mode: "TELEPHONY",
        status: "AUDIO_QC",
        a: others[2].id,
        b: others[3].id,
        moderator: meena,
        qc,
        created_at: ago(2 * DAY),
      });
      recorded(t2, 6, meena.name, 2 * HOUR, "NEEDS_REVIEW");
    }
    if (this.role === "SQC") {
      const t1 = add({
        code: "T000185",
        mode: "FACE_TO_FACE",
        status: "SQC_REVIEW",
        a: others[4].id,
        b: others[5].id,
        moderator: meena,
        qc: { ...STAFF.arun },
        created_at: ago(3 * DAY),
      });
      recorded(t1, 10, meena.name, DAY);
      this.passedByQc(t1, ago(5 * HOUR));
      const t2 = add({
        code: "T000186",
        mode: "TELEPHONY",
        status: "SQC_REVIEW",
        a: others[6].id,
        b: others[7].id,
        moderator: meena,
        qc: { ...STAFF.arun },
        created_at: ago(3 * DAY),
      });
      recorded(t2, 7, meena.name, DAY);
      this.passedByQc(t2, ago(4 * HOUR));
    }
  }

  /** QC passed the task with every answer as it should be, and it was picked for the SQC check. */
  private passedByQc(task: Task, at: string): void {
    const answers = goodAnswers();
    const result = this.decision(task, "PASS", null, "", answers, STAFF.arun.name, at);
    task.results.unshift(result);
    task.answers.latest = this.recorded(task, result, answers);
    task.timeline.push(
      entry("status", null, "AUDIO_QC -> SQC_REVIEW", "AUDIO_QC", "SQC_REVIEW", at),
    );
  }

  // ---------------------------------------------------------------- lookups

  personOf(id: string): Person | undefined {
    return this.people.get(id);
  }

  /** The tasks this role sees, as the server lists them (tasks/service.list_tasks). */
  visibleTasks(): Task[] {
    const me = this.me?.id;
    return [...this.tasks.values()]
      .filter((t) => {
        if (this.role === "MODERATOR") return t.moderator?.id === me;
        if (this.role === "QC_EXECUTIVE") return t.qc?.id === me;
        if (this.role === "SQC") return t.status === "SQC_REVIEW" || t.sqcBy === me;
        return false;
      })
      .sort((x, y) => y.created_at.localeCompare(x.created_at));
  }

  task(id: string): Task | undefined {
    const t = this.tasks.get(id);
    return t && this.visibleTasks().includes(t) ? t : undefined;
  }

  /** The people this role sees in the participant list: a moderator their own. */
  visiblePeople(): Person[] {
    return [...this.people.values()]
      .filter((p) => (this.role === "MODERATOR" ? p.mine : true))
      .sort((x, y) => x.code.localeCompare(y.code));
  }

  nextPersonCode(): number {
    this.codes.person += 1;
    return this.codes.person;
  }

  nextTaskCode(): string {
    this.codes.task += 1;
    return `T${String(this.codes.task).padStart(6, "0")}`;
  }

  addPerson(name: string, gender: Person["gender"], age: number, phone: string): Person {
    const p = this.person(
      this.nextPersonCode(),
      name,
      gender,
      age,
      phone.slice(-4) || "0000",
      false,
      true,
    );
    p.created_at = now();
    return p;
  }

  addTask(
    mode: Task["mode"],
    a: string,
    b: string,
    priority: Task["priority"],
    due: string | null,
  ): Task {
    const me = this.me ? { id: this.me.id, name: this.me.display_name } : null;
    const task: Task = {
      id: newId(),
      code: this.nextTaskCode(),
      mode,
      status: "ASSIGNED",
      priority,
      a,
      b,
      moderator: me,
      qc: null,
      created_at: now(),
      due_at: due,
      reason_code: null,
      timeline: [
        entry("status", me?.name ?? null, "created", null, "DRAFT"),
        entry("assignment", me?.name ?? null, `Moderator: ${me?.name ?? ""}`, null, null),
        entry("status", null, "DRAFT -> ASSIGNED", "DRAFT", "ASSIGNED"),
      ],
      recordings: [],
      calls: [],
      devices: { A: emptyDevice(), B: emptyDevice() },
      results: [],
      answers: { latest: null, draft: null, draftAt: null },
      consentFix: null,
      sqcBy: null,
    };
    this.tasks.set(task.id, task);
    return task;
  }

  /** People of the task with a side each. */
  sides(task: Task): { side: Side; person: Person }[] {
    const a = this.people.get(task.a);
    const b = this.people.get(task.b);
    if (!a || !b) throw new Error("practice task without its people");
    return [
      { side: "A", person: a },
      { side: "B", person: b },
    ];
  }

  /** Conversations each person is part of, with whom, and their speaking time: half of each
   * conversation's current recording (D-213; the pairing the task form shows). */
  pairing(person: Person): {
    conversations: number;
    paired_with: string[];
    speaking_seconds: number | null;
  } {
    const mineTasks = [...this.tasks.values()].filter(
      (t) =>
        (t.a === person.id || t.b === person.id) && !["CANCELLED", "REJECTED"].includes(t.status),
    );
    const spokenMs = mineTasks.reduce((sum, t) => {
      const current = t.recordings.filter((r) => r.state === "READY").at(-1);
      const file = current?.assets.find((a) => a.kind.endsWith("_DERIVED_PCM"));
      return sum + (file?.duration_ms ?? 0);
    }, 0);
    return {
      conversations: mineTasks.length,
      paired_with: mineTasks.map((t) => this.people.get(t.a === person.id ? t.b : t.a)?.code ?? ""),
      speaking_seconds:
        PROJECT.max_speaking_minutes_per_speaker === null ? null : Math.floor(spokenMs / 2000),
    };
  }

  // ---------------------------------------------------------------- what the server would say

  participant(p: Person): Participant {
    const moderator = this.role === "MODERATOR";
    return {
      id: p.id,
      participant_code: p.code,
      language_code: "kok",
      dialect: "",
      age: p.age,
      gender: p.gender,
      current_state: "Goa",
      current_district: p.district,
      current_pincode: p.pincode,
      native_state: "Goa",
      district: p.district,
      native_pincode: p.pincode,
      native_language: "Konkani",
      education: "BACHELORS",
      education_medium: "ENGLISH",
      recording_state: "Goa",
      recording_district: p.district,
      recording_pincode: p.pincode,
      speaker_details_complete: true,
      pairing: moderator ? this.pairing(p) : null,
      display_label: p.name,
      // The project keeps numbers from everyone but admins (phone_visibility_policy).
      phone: `••••••${p.phoneEnd}`,
      phone_masked: true,
      has_phone: true,
      consent_visible: moderator,
      email: null,
      has_email: false,
      has_payment_details: false,
      payment: null,
      waiting_approval: false,
      consent_status: p.consentForm ? "UPLOADED" : "NONE",
      link_active: true,
      has_consent_form: moderator ? Boolean(p.consentForm) : null,
      has_address_proof: moderator ? Boolean(p.addressProof) : null,
      minutes: null,
      notes: "",
      deleted: false,
      created_at: p.created_at,
    };
  }

  private open(task: Task): boolean {
    return !["APPROVED", "REJECTED", "CANCELLED"].includes(task.status);
  }

  private beforeQc(task: Task): boolean {
    return ["DRAFT", "ASSIGNED", "IN_PROGRESS", "RECORDED", "CONSENT_FIX"].includes(task.status);
  }

  isModerator(task: Task): boolean {
    return this.role === "MODERATOR" && task.moderator?.id === this.me?.id;
  }

  party(task: Task, person: Person): Party {
    const mod = this.isModerator(task);
    return {
      id: person.id,
      participant_code: person.code,
      speaker_id: person.speakerId,
      display_label: person.name,
      has_email: false,
      consent_status: person.consentForm ? "UPLOADED" : null,
      consent_at: person.consentForm?.uploaded_at ?? null,
      may_record: Boolean(person.consentForm),
      consent_form: person.consentForm,
      can_upload_consent_form: mod && this.open(task),
      has_address_proof: Boolean(person.addressProof),
      can_upload_address_proof: mod && this.beforeQc(task),
      can_view_details: mod && this.open(task),
    };
  }

  /** Statuses this person may move the task to now (tasks/workflow.user_options). */
  allowed(task: Task): TaskStatus[] {
    const mod = this.isModerator(task);
    if (mod && task.status === "ASSIGNED") return ["IN_PROGRESS"];
    if (mod && task.status === "RECORDED") return ["AUDIO_QC", "IN_PROGRESS"];
    if (mod && task.status === "CONSENT_FIX") return ["AUDIO_QC"];
    if (this.role === "SQC" && task.status === "SQC_REVIEW") return ["APPROVED", "REJECTED"];
    return [];
  }

  deviceMissing(task: Task): string[] {
    if (!["IN_PROGRESS", "RECORDED"].includes(task.status)) return [];
    return this.sides(task)
      .filter(({ side }) => missingFields(task.devices[side]).length > 0)
      .map(({ person }) => person.code);
  }

  detail(task: Task): TaskDetail {
    const [a, b] = this.sides(task);
    if (!a || !b) throw new Error("practice task without its people");
    const latest = task.recordings.find((r) => r.current);
    const delivery = latest?.assets[0];
    const tips =
      task.mode === "TELEPHONY" ? CLIENT_REMINDERS.telephony : CLIENT_REMINDERS.face_to_face;
    const fix = task.consentFix;
    return {
      ...this.summary(task),
      project_code: PROJECT.code,
      project_name: PROJECT.name,
      held_from: null,
      ended_from: null,
      can_delete: false,
      reason_code: task.reason_code,
      participant_a: this.party(task, a.person),
      participant_b: this.party(task, b.person),
      moderator_id: task.moderator?.id ?? null,
      moderator_name: task.moderator?.name ?? null,
      allowed_transitions: this.allowed(task),
      reasons: { REJECTED: ["AUDIO_QUALITY", "CONSENT_PROBLEM", "WRONG_SPEAKERS", "OTHER"] },
      can_assign: false,
      can_reassign: false,
      can_take_back: false,
      is_moderator: this.isModerator(task),
      consent_missing: [a, b].filter((s) => !s.person.consentForm).map((s) => s.side),
      address_proof_missing: [a, b].filter((s) => !s.person.addressProof).map((s) => s.side),
      consent_mode: "UPLOAD",
      consent_form_pages: PROJECT.consent_form_pages,
      address_proof_pages: PROJECT.address_proof_pages,
      address_proof_pages_required: PROJECT.address_proof_pages_required,
      consent_fix: fix
        ? {
            comment: fix.comment,
            by: fix.by,
            at: fix.at,
            participants: fix.sides.map((side) => {
              const person = side === "A" ? a.person : b.person;
              return {
                side,
                participant_id: person.id,
                participant_code: person.code,
                replaced: Boolean(person.consentForm && person.consentForm.uploaded_at > fix.at),
              };
            }),
            forms_replaced: fix.sides.every((side) => {
              const person = side === "A" ? a.person : b.person;
              return Boolean(person.consentForm && person.consentForm.uploaded_at > fix.at);
            }),
            by_upload: true,
            can_send_back: this.isModerator(task),
          }
        : null,
      device_fields: PROJECT.device_fields,
      device_details_missing: this.deviceMissing(task),
      recording_clipped: Boolean(delivery && delivery.clip_pct > 0),
      reminders: {
        speaker_id: CLIENT_REMINDERS.speaker_id,
        speaker_id_words: CLIENT_REMINDERS.speaker_id_words ?? "DIGITS",
        topics: CLIENT_REMINDERS.topics,
        avoid: CLIENT_REMINDERS.avoid,
        tips,
      },
    };
  }

  summary(task: Task): TaskListItem {
    return {
      id: task.id,
      task_code: task.code,
      project_id: PROJECT_ID,
      recording_mode: task.mode,
      status: task.status,
      priority: task.priority,
      due_at: task.due_at,
      created_at: task.created_at,
      moderator_name: task.moderator?.name ?? null,
      participant_a_code: this.people.get(task.a)?.code ?? "",
      participant_b_code: this.people.get(task.b)?.code ?? "",
    };
  }

  devices(task: Task): DeviceDetails {
    const fields = PROJECT.device_fields;
    // The task's moderator, while it is in progress or recorded (tasks/devices.EDITABLE).
    const editable = this.isModerator(task) && ["IN_PROGRESS", "RECORDED"].includes(task.status);
    const participants = this.sides(task).map(({ side, person }) => {
      const d = task.devices[side];
      return {
        side,
        participant_id: person.id,
        participant_code: person.code,
        details: valuesOf(d),
        filled_by: d.filled_by,
        filled_at: d.filled_at,
        missing: missingFields(d),
        last_time: null,
      };
    });
    return {
      fields,
      call_type: task.mode === "TELEPHONY" ? "Telephonic" : "Face-to-face",
      editable,
      complete: participants.every((p) => p.missing.length === 0),
      participants,
    };
  }

  // ---------------------------------------------------------------- recordings and checks

  finishedRecording(task: Task, seconds: number, measured?: Measured): Recording {
    const phone = task.mode === "TELEPHONY";
    const m = measured ?? sampleMeasure(seconds);
    const asset: Asset = {
      id: newId(),
      kind: phone ? "TELEPHONY_DERIVED_PCM" : "FTF_DERIVED_PCM",
      version: 1,
      codec: "pcm_s16le",
      sample_rate: 16000,
      bit_depth: 16,
      channels: phone ? 2 : 1,
      duration_ms: Math.round(m.seconds * 1000),
      size_bytes: Math.round(m.seconds * 16000 * 2 * (phone ? 2 : 1)) + 44,
      sha256: "0".repeat(64),
      peak_dbfs: m.peak,
      rms_dbfs: m.rms,
      clip_pct: m.clip,
      silence_pct: m.silence,
      effective_ms: Math.round(m.seconds * (1 - m.silence / 100) * 1000),
      longest_pause_ms: m.longestPauseMs,
      long_pauses: m.longPauses,
      pause_limit_seconds: PROJECT.pause_limit_seconds,
    };
    for (const r of task.recordings) r.current = false;
    return {
      id: newId(),
      task_id: task.id,
      state: "READY",
      native_sample_rate: phone ? 8000 : 48000,
      channel_count: phone ? 2 : 1,
      device_channel_count: phone ? null : 1,
      channel_handling: phone ? "telephony" : "mono",
      echo_cancellation: phone ? null : false,
      noise_suppression: phone ? null : false,
      auto_gain_control: phone ? null : false,
      chunks_received: Math.ceil(m.seconds / 5),
      saved_seconds: m.seconds,
      interrupted: false,
      failure_reason: null,
      current: true,
      assets: [asset],
    };
  }

  automatic(
    task: Task,
    recording: Recording,
    outcome: "PASS" | "NEEDS_REVIEW" | "FAIL",
    at: string,
  ): QcResult {
    const a = recording.assets[0];
    if (!a) throw new Error("practice recording without its file");
    const rule = PROJECT.audio_rules.find((r) => r.mode === task.mode);
    const maxSilence = Number(rule?.max_silence_pct ?? 25);
    const check = (
      code: string,
      state: QcCheck["state"],
      measured: string,
      expected: string,
      message = "",
    ): QcCheck => ({ code, state, measured, expected, message });
    const pauses = a.long_pauses ?? 0;
    const checks: QcCheck[] = [
      check("AUDIO_PRESENT", "PASS", "Present", "Present"),
      check("DECODES", "PASS", "Reads", "Reads"),
      check(
        "FORMAT",
        "PASS",
        `${a.sample_rate} Hz, ${a.bit_depth}-bit, ${a.channels === 1 ? "mono" : "stereo"}`,
        `${rule?.sample_rate ?? 16000} Hz, 16-bit`,
      ),
      check(
        "DURATION",
        a.duration_ms > 0 ? "PASS" : "FAIL",
        `${Math.round(a.duration_ms / 1000)} s`,
        "More than 0 s",
      ),
      check(
        "SIGNAL",
        a.rms_dbfs !== null && a.rms_dbfs > -60 ? "PASS" : "FAIL",
        `${a.rms_dbfs?.toFixed(1) ?? "-"} dBFS`,
        "Sound present",
      ),
      check(
        "SILENCE",
        a.silence_pct <= maxSilence ? "PASS" : "FAIL",
        `${a.silence_pct.toFixed(1)}%`,
        `At most ${maxSilence}%`,
      ),
      check(
        "CLIPPING",
        a.clip_pct === 0 ? "PASS" : "FAIL",
        a.clip_pct === 0 ? "None" : `${a.clip_pct.toFixed(3)}%`,
        "None",
      ),
      check(
        "PAUSES",
        pauses > 0 ? "REVIEW" : "PASS",
        `${pauses} over ${PROJECT.pause_limit_seconds} s`,
        "Listen if any",
        pauses > 0 ? "Listen to the long pauses." : "",
      ),
      check("DUPLICATE", "PASS", "Not a copy", "Not a copy"),
    ];
    const failed = checks.some((c) => c.state === "FAIL");
    const result: QcResult = {
      id: newId(),
      recording_id: recording.id,
      asset_id: a.id,
      automated: true,
      outcome: failed
        ? "FAIL"
        : outcome === "NEEDS_REVIEW" || pauses > 0
          ? "NEEDS_REVIEW"
          : outcome,
      reason_code: null,
      comment: "",
      reviewer_name: null,
      created_at: at,
      duration_ms: a.duration_ms,
      silence_pct: a.silence_pct,
      clip_pct: a.clip_pct,
      peak_dbfs: a.peak_dbfs,
      rms_dbfs: a.rms_dbfs,
      dynamic_range_db: 38.5,
      duplicate_of_recording_id: null,
      checks,
    };
    return result;
  }

  decision(
    task: Task,
    outcome: QcResult["outcome"],
    reason: string | null,
    comment: string,
    answers: Answers,
    by: string,
    at = now(),
  ): QcResult {
    const automatic = task.results.find((r) => r.automated);
    if (!automatic) throw new Error("practice decision without an automatic check");
    void answers;
    return {
      ...automatic,
      id: newId(),
      automated: false,
      outcome,
      reason_code: reason,
      comment,
      reviewer_name: by,
      created_at: at,
      checks: [],
    };
  }

  recorded(task: Task, result: QcResult, answers: Answers): RecordedAnswers {
    const items = PROJECT.qc_checklist;
    return {
      outcome: result.outcome,
      reason_code: result.reason_code,
      comment: result.comment,
      reviewer_name: result.reviewer_name,
      decided_at: result.created_at,
      items,
      consent_check: true,
      conversation: answers.conversation,
      participants: this.sides(task).map(({ side, person }) => ({
        side,
        participant_id: person.id,
        participant_code: person.code,
        answers: answers.speakers[side] ?? {},
        consent: answers.consent[side] ?? null,
        consent_form_id: person.consentForm?.id ?? null,
      })),
      failing: failingAnswers(answers),
    };
  }

  audioQc(task: Task): AudioQcView {
    const deciding =
      this.role === "QC_EXECUTIVE" && task.status === "AUDIO_QC" && task.qc?.id === this.me?.id;
    return {
      task_status: task.status,
      sqc_percent: PROJECT.sqc_percent,
      qc_user_id: task.qc?.id ?? null,
      qc_name: task.qc?.name ?? null,
      can_decide: deciding,
      can_assign: false,
      can_recheck: deciding,
      reasons: { FAIL: ["AUDIO_QUALITY", "CONSENT_PROBLEM", "WRONG_SPEAKERS", "OTHER"] },
      results: task.results,
    };
  }

  /** D-206: the length to listen to and the seconds still to wait (0: now), from the first
   * opening; not opened yet, the whole length. */
  minTime(task: Task): MinTime | null {
    if (!PROJECT.qc_takes_recording_length) return null;
    const passed = (Date.now() - (task.qcOpenedAt ?? Date.now())) / 1000;
    return {
      length_seconds: PRACTICE_LISTEN_SECONDS,
      wait_seconds: Math.max(0, Math.ceil(PRACTICE_LISTEN_SECONDS - passed)),
    };
  }

  checklist(task: Task): ChecklistView {
    const deciding =
      this.role === "QC_EXECUTIVE" && task.status === "AUDIO_QC" && task.qc?.id === this.me?.id;
    // D-206 (audio_qc/listening.py): the first opening while the project asks it starts the time.
    if (deciding && PROJECT.qc_takes_recording_length && task.qcOpenedAt === undefined)
      task.qcOpenedAt = Date.now();
    return {
      items: PROJECT.qc_checklist,
      consent_check: true,
      consent_question: "Consent form checked: signed, the right person, this project",
      can_answer: deciding,
      min_time: deciding ? this.minTime(task) : null,
      draft:
        deciding && task.answers.draft && task.answers.draftAt
          ? {
              answers: task.answers.draft,
              saved_at: task.answers.draftAt,
              saved_by_name: this.me?.display_name ?? null,
            }
          : null,
      latest: task.answers.latest,
    };
  }
}

// ------------------------------------------------------------------ helpers

export type { Task, Person, Side };

export function entry(
  kind: TimelineEntry["kind"],
  actor: string | null,
  text: string,
  from: TaskStatus | null,
  to: TaskStatus | null,
  at = now(),
  comment: string | null = null,
): TimelineEntry {
  return { at, kind, actor, text, from_status: from, to_status: to, reason_code: null, comment };
}

const emptyDevice = (): DeviceEntry => ({
  device_make: null,
  device_model: null,
  bluetooth_earphones: null,
  wired_earphones: null,
  loudspeaker_on: null,
  filled_by: null,
  filled_at: null,
});

const filledDevice = (by: string, at: string, other = false): DeviceEntry => ({
  device_make: other ? "Samsung" : "Xiaomi",
  device_model: other ? "Galaxy M14" : "Redmi Note 12",
  bluetooth_earphones: false,
  wired_earphones: false,
  loudspeaker_on: false,
  filled_by: by,
  filled_at: at,
});

export const valuesOf = (d: DeviceValues): DeviceValues => ({
  device_make: d.device_make,
  device_model: d.device_model,
  bluetooth_earphones: d.bluetooth_earphones,
  wired_earphones: d.wired_earphones,
  loudspeaker_on: d.loudspeaker_on,
});

function missingFields(d: DeviceValues): DeviceDetails["fields"] {
  return PROJECT.device_fields.filter((f) => d[f] === null || d[f] === "");
}

/** Every checklist question answered as a good recording is, and both forms checked right. */
export function goodAnswers(): Answers {
  const conversation: Record<string, "yes" | "no"> = {};
  const speaker: Record<string, "yes" | "no"> = {};
  for (const item of PROJECT.qc_checklist) {
    const good = item.fails_on === "yes" ? "no" : item.fails_on === "no" ? "yes" : "no";
    if (item.scope === "conversation") conversation[item.key] = good;
    else speaker[item.key] = good;
  }
  return {
    conversation,
    speakers: { A: { ...speaker }, B: { ...speaker } },
    consent: { A: "yes", B: "yes" },
  };
}

/** The answers that fail the recording (checklist.failing on the server). */
export function failingAnswers(answers: Answers): RecordedAnswers["failing"] {
  const out: RecordedAnswers["failing"] = [];
  for (const item of PROJECT.qc_checklist) {
    if (!item.fails_on) continue;
    if (item.scope === "conversation") {
      if (answers.conversation[item.key] === item.fails_on)
        out.push({ key: item.key, side: null, answer: item.fails_on });
    } else {
      for (const side of ["A", "B"] as const)
        if (answers.speakers[side]?.[item.key] === item.fails_on)
          out.push({ key: item.key, side, answer: item.fails_on });
    }
  }
  return out;
}

/** The required questions not answered, as the server names them. */
export function unanswered(answers: Answers, codes: Record<Side, string>): string[] {
  const out: string[] = [];
  for (const item of PROJECT.qc_checklist) {
    if (!item.required) continue;
    if (item.scope === "conversation") {
      if (!answers.conversation[item.key]) out.push(item.question);
    } else {
      for (const side of ["A", "B"] as const)
        if (!answers.speakers[side]?.[item.key]) out.push(`${codes[side]}: ${item.question}`);
    }
  }
  return out;
}

/** What a recording measured: from the sound itself for one made in practice. */
export interface Measured {
  seconds: number;
  peak: number | null;
  rms: number | null;
  clip: number;
  silence: number;
  longestPauseMs: number;
  longPauses: number;
}

/** The figures of a sample recording of this length: clean speech. */
export function sampleMeasure(seconds: number): Measured {
  return {
    seconds,
    peak: -3.2,
    rms: -21.4,
    clip: 0,
    silence: 11.8,
    longestPauseMs: 2100,
    longPauses: 0,
  };
}

/** Measures sound sent from the microphone (32-bit float samples, channels interleaved) the way
 * the server's check reads a file, roughly: level, clipping, silence and long pauses. */
export function measure(samples: Float32Array, rate: number, channels: number): Measured {
  const frames = Math.floor(samples.length / channels);
  const seconds = frames / rate;
  if (frames === 0)
    return {
      seconds: 0,
      peak: null,
      rms: null,
      clip: 0,
      silence: 100,
      longestPauseMs: 0,
      longPauses: 0,
    };
  let peak = 0;
  let sum = 0;
  let clipped = 0;
  for (let i = 0; i < frames * channels; i += 1) {
    const v = Math.abs(samples[i] ?? 0);
    if (v > peak) peak = v;
    if (v >= 0.999) clipped += 1;
    sum += v * v;
  }
  const window = Math.max(1, Math.round(rate * 0.05)) * channels;
  let silent = 0;
  let windows = 0;
  let run = 0;
  let longest = 0;
  let longPauses = 0;
  const limit = (PROJECT.pause_limit_seconds * 1000) / 50;
  for (let i = 0; i < frames * channels; i += window) {
    let s = 0;
    const end = Math.min(i + window, frames * channels);
    for (let j = i; j < end; j += 1) s += (samples[j] ?? 0) ** 2;
    const quiet = Math.sqrt(s / Math.max(1, end - i)) < 0.003; // about -50 dBFS
    windows += 1;
    if (quiet) {
      silent += 1;
      run += 1;
    } else {
      if (run > limit) longPauses += 1;
      longest = Math.max(longest, run);
      run = 0;
    }
  }
  longest = Math.max(longest, run);
  const db = (x: number) => (x > 0 ? Math.round(20 * Math.log10(x) * 10) / 10 : null);
  return {
    seconds: Math.round(seconds * 10) / 10,
    peak: db(peak),
    rms: db(Math.sqrt(sum / (frames * channels))),
    clip: Math.round((clipped / (frames * channels)) * 100 * 1000) / 1000,
    silence: Math.round((silent / windows) * 1000) / 10,
    longestPauseMs: longest * 50,
    longPauses,
  };
}
