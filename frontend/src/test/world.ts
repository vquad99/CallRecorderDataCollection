// Test-only: one consistent fake backend for every page (Option C). Each test starts from
// worldHandlers() and replaces only what it is about.
import { CLIENT_REMINDERS } from "../features/projects/reminders";
import { CLIENT_AGE_BANDS } from "../features/projects/targets";
import type { Handler } from "./fakeApi";

/** The device details a new project asks for each speaker (D-147). */
export const DEVICE_FIELDS = [
  "device_make",
  "device_model",
  "bluetooth_earphones",
  "wired_earphones",
  "loudspeaker_on",
] as const;

export const PROJECT = {
  id: "p1",
  code: "HINDI",
  name: "Hindi conversations",
  status: "ACTIVE",
  allows_telephony: true,
  allows_face_to_face: true,
  target_telephony_hours_per_day: "10.00",
  target_face_to_face_hours_per_day: "5.00",
  created_at: "2026-11-09T00:00:00Z",
  description: "",
  phone_visibility_policy: "ADMINS_ONLY",
  consent_policy_version: "1",
  consent_text: "",
  sqc_percent: 10,
  max_conversations_per_speaker: 3,
  // D-213: off here; tasks.test.tsx turns it on.
  max_speaking_minutes_per_speaker: null,
  unique_pairs: true,
  // D-206: off here, so tests choose the speakers either way round and QC decides at once;
  // tasks.test.tsx and audioqc.test.tsx turn them on.
  speakers_in_id_order: false,
  qc_takes_recording_length: false,
  task_hold_hours: null,
  consent_mode: "ONLINE",
  // D-200: an address proof of 2 pages, page 2 optional, as a new project starts.
  address_proof_pages: 2,
  address_proof_pages_required: 1,
  // Off here, so the tests add people without bank details; payment.test.tsx turns it on (D-176).
  payment_details_required: false,
  moderator_participants_need_approval: false,
  // The project's speaker rules (D-145), as a new project starts.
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
  // The project's QC checklist (D-146): two questions here; a new project has the client's 28.
  qc_checklist: [
    {
      key: "two_speakers",
      question: "The conversation is between exactly two speakers",
      scope: "conversation",
      fails_on: "no",
      required: true,
    },
    {
      key: "echo_in_audio",
      question: "Is echo present?",
      scope: "speaker",
      fails_on: null,
      required: true,
    },
  ],
  // What the moderator fills and reads (D-147), as a new project starts.
  device_fields: [...DEVICE_FIELDS],
  recording_reminders: CLIENT_REMINDERS,
  // Audio, progress and targets (D-148), as a new project starts.
  pause_limit_seconds: 3,
  long_pauses_need_review: false,
  progress_counts: "EFFECTIVE",
  target_hours: null as string | null,
  target_speakers: 500,
  target_conversations: 600,
  target_age_bands: [...CLIENT_AGE_BANDS],
  target_gender: { MALE: 50, FEMALE: 50 },
  target_modes: { FACE_TO_FACE: 50, TELEPHONY: 50 },
  target_districts: [] as { state: string; district: string }[],
  // How exports are laid out and named (D-149), as a new project starts.
  export_layout: "CLIENT",
  speaker_id_style: "NUMBER",
  conversation_id_style: "CON_NUMBER",
  audio_name_pattern: "{a}_{b}_{a_pin}_{b_pin}_{conversation}",
  status_reason: null,
  status_changed_at: null,
  languages: [{ language_code: "hi", dialect: "" }],
  audio_rules: [
    {
      mode: "FACE_TO_FACE",
      sample_rate: 16000,
      bit_depth: 16,
      channels: 1,
      max_silence_pct: "25.00",
      max_clipping_pct: null,
      min_duration_seconds: 0,
      max_duration_seconds: null,
    },
  ],
  retention_rules: [{ asset_kind: "BROWSER_ORIGINAL", retain_days: 90 }],
  accepts_new_work: true,
};

/** Complete speaker details (D-143) as a person enters them on the participant form: the label,
 * what is typed or chosen, and whether it is a list. */
export const SPEAKER_INPUT: readonly { label: string; value: string; list?: boolean }[] = [
  { label: "Age", value: "34" },
  { label: "Gender", value: "FEMALE", list: true },
  { label: "Current state", value: "Goa", list: true },
  { label: "Current district", value: "North Goa" },
  { label: "Current PIN code", value: "403001" },
  { label: "Native state", value: "Goa", list: true },
  { label: "Native district", value: "Salcete" },
  { label: "Native PIN code", value: "403601" },
  { label: "Native language", value: "Konkani" },
  { label: "Education", value: "BACHELORS", list: true },
  { label: "Medium of education", value: "ENGLISH", list: true },
  { label: "Recording state", value: "Goa", list: true },
  { label: "Recording district", value: "North Goa" },
  { label: "Recording PIN code", value: "403001" },
];

/** The same details as the form sends them, and as the server answers them. */
export const SPEAKER_DETAILS = {
  age: 34,
  gender: "FEMALE",
  current_state: "Goa",
  current_district: "North Goa",
  current_pincode: "403001",
  native_state: "Goa",
  district: "Salcete",
  native_pincode: "403601",
  native_language: "Konkani",
  education: "BACHELORS",
  education_medium: "ENGLISH",
  recording_state: "Goa",
  recording_district: "North Goa",
  recording_pincode: "403001",
};

export const PARTICIPANT = {
  id: "a1",
  participant_code: "P000001",
  language_code: "hi",
  dialect: "",
  ...SPEAKER_DETAILS,
  speaker_details_complete: true,
  display_label: "Asha",
  phone: "+919876543210",
  phone_masked: false,
  has_phone: true,
  email: "asha@example.org",
  has_email: true,
  consent_status: "GIVEN",
  link_active: true,
  has_consent_form: false,
  has_address_proof: false,
  consent_visible: true,
  notes: "",
  deleted: false,
  created_at: "2026-11-09T00:00:00Z",
};
export const PARTICIPANT_B = {
  ...PARTICIPANT,
  id: "b1",
  participant_code: "P000002",
  display_label: "Bina",
};

/** An uploaded scan (D-144), as the server describes it. */
export const DOCUMENT = {
  id: "d1",
  kind: "CONSENT_FORM",
  file_name: "asha-consent.pdf",
  content_type: "application/pdf",
  size_bytes: 245_760,
  sha256: "a".repeat(64),
  uploaded_by: "Ada Admin",
  uploaded_at: "2026-11-21T05:00:00Z",
  replaced_by: null,
  replaced_at: null,
};

/** One participant's documents in an Online project with nothing uploaded yet (D-144). */
export const NO_DOCUMENTS = {
  consent_mode: "ONLINE",
  consent_form_pages: 1,
  // D-200: an address proof of 2 pages, page 2 optional.
  address_proof_pages: 2,
  address_proof_pages_required: 1,
  consent_form: null,
  address_proof: null,
  earlier: [],
  may_view_address_proof: true,
  may_upload_consent_form: false,
  may_upload_address_proof: true,
  consent_form_held_by_qc: [],
  consent_form_held_by_other_tasks: 0,
  max_bytes: 10 * 1024 * 1024,
};

const party = (p: typeof PARTICIPANT) => ({
  id: p.id,
  participant_code: p.participant_code,
  display_label: p.display_label,
  has_email: true,
  consent_status: "GIVEN",
  consent_at: "2026-11-09T00:00:00Z",
  may_record: true,
  can_view_details: true,
});

export const CALL_ANALYTICS = {
  days: 30,
  truncated: false,
  calls: 4,
  in_call: 0,
  stale_calls: 0,
  today_recorded_minutes: 24.8,
  target_minutes_per_day: 600,
  funnel: { dialled: 4, accepted: 3, closed: 2, recorded: 2, sent_to_qc: 1, approved: 1 },
  tasks_called: 3,
  tasks_called_again: 1,
  calls_per_task: 1.3,
  tasks_by_status: { IN_PROGRESS: 2, APPROVED: 1 },
  tasks_not_called: 5,
  automatic_checks: { PASS: 2 },
  qc_decisions: { PASS: 1 },
  checklist: { A_JOINED: 2, B_JOINED: 2, MODERATOR_MUTED: 1, QUALITY_OK: 2, closed_calls: 2 },
  by_project: [
    {
      project_id: "p1",
      code: "HINDI",
      name: "Hindi conversations",
      calls: 4,
      recorded: 2,
      failed: 2,
      recorded_minutes: 24.8,
    },
  ],
  recorded: 2,
  dial_failed: 1,
  cancelled: 1,
  waiting_for_recording: 0,
  needs_person: 0,
  success_pct: 50,
  avg_call_minutes: 12.5,
  avg_fetch_minutes: 3,
  recorded_minutes: 24.8,
  by_day: Array.from({ length: 30 }, (_, i) => ({
    day: new Date(Date.UTC(2026, 9, 15 + i)).toISOString().slice(0, 10),
    calls: i === 29 ? 4 : 0,
    recorded: i === 29 ? 2 : 0,
    failed: i === 29 ? 2 : 0,
    open: 0,
    recorded_minutes: i === 29 ? 24.8 : 0,
  })),
  by_hour: Array.from({ length: 24 }, (_, h) => (h === 11 ? 3 : h === 15 ? 1 : 0)),
  by_moderator: [
    {
      moderator_id: "m1",
      name: "Mona Moderator",
      calls: 4,
      recorded: 2,
      failed: 2,
      recorded_minutes: 24.8,
      avg_call_minutes: 12.5,
    },
  ],
  cancel_reasons: { NO_ANSWER: 1 },
  problems: { PROVIDER_REFUSED: 1 },
};

export const CALL_ROW = {
  id: "c1",
  task_id: "t1",
  task_code: "T000001",
  project_code: "HINDI",
  state: "RECORDED",
  stale: false,
  recording_seconds: 720,
  agent_id: "70001",
  phone_hint: "10",
  moderator_name: "Mona Moderator",
  dialled_at: "2026-11-13T10:00:00Z",
  closed_at: "2026-11-13T10:12:00Z",
  cancel_reason: null,
  failure_code: null,
  recording_id: "r1",
};

export const RATES = {
  project_id: "p1",
  project_code: "HINDI",
  project_name: "Hindi conversations",
  moderator_rate: "2.00",
  participant_rate: null,
  updated_at: "2026-11-10T09:00:00Z",
  updated_by: "Ada Admin",
};

const PAY_PERIOD = { timezone: "Asia/Kolkata", date_from: null, date_to: null };

export const MODERATOR_PAY = {
  ...PAY_PERIOD,
  totals: { count: 3, minutes: "25.50", amount: "51.00", minutes_without_rate: "0.00" },
  rows: [
    {
      project_id: "p1",
      project_code: "HINDI",
      user_id: "m1",
      name: "Mona Moderator",
      approved_tasks: 3,
      approved_minutes: "25.50",
      rate: "2.00",
      amount: "51.00",
    },
  ],
};

export const PARTICIPANT_PAY = {
  ...PAY_PERIOD,
  totals: { count: 2, minutes: "12.75", amount: "0.00", minutes_without_rate: "12.75" },
  rows: [
    {
      project_id: "p1",
      project_code: "HINDI",
      participant_id: "a1",
      participant_code: "P000001",
      name: "Asha",
      approved_sessions: 2,
      payable_minutes: "12.75",
      rate: null,
      amount: null,
    },
  ],
};

export const EXPORT_JOB = {
  id: "x1",
  state: "READY",
  content: "both",
  scope: "approved",
  table_format: "csv",
  filters: { content: "both", scope: "approved", table_format: "csv", mode: null },
  file_name: "both_HINDI_20261111_0900.zip",
  recordings: 3,
  files: 20,
  missing: 0,
  size_bytes: 240_000_000,
  sha256: "ab".repeat(32),
  error: null,
  requested_by: "Priya Admin",
  can_remove: true,
  created_at: "2026-11-11T09:00:00Z",
  finished_at: "2026-11-11T09:01:00Z",
  expires_at: "2026-11-12T09:01:00Z",
  downloads: 0,
  last_downloaded_at: null,
};

export const TASK = {
  id: "t1",
  task_code: "T000001",
  project_id: "p1",
  // The project the task belongs to (UXW-04), as the server names it.
  project_code: "HINDI",
  project_name: "Hindi conversations",
  recording_mode: "FACE_TO_FACE",
  status: "ASSIGNED",
  priority: "NORMAL",
  due_at: null,
  created_at: "2026-11-09T00:00:00Z",
  held_from: null,
  reason_code: null,
  // Nothing has happened on it yet: people who assign tasks may delete it (FEW-12, D-115).
  can_delete: true,
  participant_a: party(PARTICIPANT),
  participant_b: party(PARTICIPANT_B),
  moderator_id: "m1",
  moderator_name: "Mona Moderator",
  allowed_transitions: ["ON_HOLD", "CANCELLED"],
  reasons: {
    ON_HOLD: ["OTHER", "WAITING_FOR_PARTICIPANT"],
    CANCELLED: ["CLIENT_REQUEST", "OTHER"],
  },
  can_assign: true,
  can_reassign: true,
  can_take_back: false,
  is_moderator: true,
  consent_missing: [],
  // D-147: asked as the project asks them; nothing missing until the session starts.
  device_fields: [...DEVICE_FIELDS],
  device_details_missing: [] as string[],
  reminders: {
    speaker_id: true,
    topics: CLIENT_REMINDERS.topics,
    avoid: CLIENT_REMINDERS.avoid,
    tips: CLIENT_REMINDERS.face_to_face,
  },
};

/** Task t1 as a row of the task list (UXW-05): its moderator's name and both people's codes too. */
export const TASK_ROW = {
  ...TASK,
  participant_a_code: PARTICIPANT.participant_code,
  participant_b_code: PARTICIPANT_B.participant_code,
};

const noDevice = {
  device_make: null,
  device_model: null,
  bluetooth_earphones: null,
  wired_earphones: null,
  loudspeaker_on: null,
};
const deviceParty = (side: "A" | "B", p: typeof PARTICIPANT) => ({
  side,
  participant_id: p.id,
  participant_code: p.participant_code,
  details: noDevice,
  filled_by: null,
  filled_at: null,
  missing: [...DEVICE_FIELDS],
  last_time: null,
});

/** The device details of task t1 before anyone filled them (D-147). */
export const DEVICE_DETAILS = {
  fields: [...DEVICE_FIELDS],
  call_type: "Face-to-face",
  editable: true,
  complete: false,
  participants: [deviceParty("A", PARTICIPANT), deviceParty("B", PARTICIPANT_B)],
};

/** The QC checklist of task t1 as its QC Executive sees it before ticking (D-146). */
export const QC_CHECKLIST = {
  items: PROJECT.qc_checklist,
  consent_check: false,
  consent_question: "Consent form checked: signed, the right person, this project",
  can_answer: true,
  min_time: null,
  draft: null,
  latest: null,
};

export const USER = {
  id: "u2",
  email: "mona@example.org",
  display_name: "Mona Moderator",
  status: "ACTIVE",
  roles: ["MODERATOR"],
  mfa_enabled: false,
  password_set: true,
  last_login_at: null,
  created_at: "2026-11-09T00:00:00Z",
};

export const MEMBER = {
  user_id: "m1",
  email: "mona@example.org",
  display_name: "Mona Moderator",
  roles: ["MODERATOR"],
  status: "ACTIVE",
  added_at: "2026-11-09T00:00:00Z",
  may_add_participants: false,
  may_create_tasks: false,
};

export const MEMBER_2 = {
  ...MEMBER,
  user_id: "u4",
  email: "ravi@example.org",
  display_name: "Ravi Moderator",
};

export const SETTINGS = [
  {
    key: "capacity.staff_accounts",
    value: 50,
    min_value: 1,
    max_value: 100000,
    updated_at: "2026-11-09T00:00:00Z",
  },
  {
    key: "capacity.total_hours_per_day",
    value: 250,
    min_value: 1,
    max_value: 1000000,
    updated_at: "2026-11-09T00:00:00Z",
  },
];

/** Every permission the interface checks; tests narrow this per role. */
export const PORTAL = {
  participant_code: "P000001",
  display_name: "Asha",
  dialect: "",
  phone_hint: "21",
  project_name: "Hindi conversations",
  language_code: "hi",
  consent_policy_version: "2",
  consent_text: "I agree that my voice is recorded.",
  consent_status: null as "GIVEN" | "REFUSED" | null,
  consent_at: null as string | null,
  sessions: [
    {
      task_code: "T000001",
      mode: "FACE_TO_FACE",
      day: "2026-11-01T10:00:00Z",
      state: "Accepted",
      minutes: 22.5,
    },
  ],
  accepted_minutes: 22.5,
  recorded_minutes: 30,
  payable_minutes: 11.25,
  link_expires_at: "2026-12-10T00:00:00Z" as string | null,
};

export const DASHBOARD = {
  view: "manager",
  timezone: "Asia/Kolkata",
  project_id: null,
  projects: [{ id: "p1", code: "HINDI", name: "Hindi conversations" }],
  recorded_hours: 12.5,
  approved_hours: 8,
  // Effective speech and completed hours (D-148).
  effective_hours: 9.4,
  approved_effective_hours: 6,
  completed_hours: 6,
  effective_pending: 0,
  recordings: 30,
  target_hours_per_day: 4,
  today_hours: 1.5,
  by_mode: [
    {
      mode: "FACE_TO_FACE",
      recorded_hours: 7.5,
      approved_hours: 5,
      effective_hours: 5.6,
      approved_effective_hours: 3.7,
      completed_hours: 3.7,
      recordings: 18,
      target_hours_per_day: 2,
    },
    {
      mode: "TELEPHONY",
      recorded_hours: 5,
      approved_hours: 3,
      effective_hours: 3.8,
      approved_effective_hours: 2.3,
      completed_hours: 2.3,
      recordings: 12,
      target_hours_per_day: 2,
    },
  ],
  daily: Array.from({ length: 30 }, (_, i) => ({
    day: `2026-10-${String(i + 1).padStart(2, "0")}`,
    recorded_hours: (i % 5) * 0.4,
    approved_hours: (i % 5) * 0.25,
    completed_hours: (i % 5) * 0.2,
  })),
  tasks_total: 40,
  tasks_approved: 22,
  tasks_by_status: { APPROVED: 22, AUDIO_QC: 6, IN_PROGRESS: 4, ASSIGNED: 8 },
  qc: {
    passed: 22,
    rejected: 1,
    waiting: 6,
    auto_pass: 4,
    auto_review: 1,
    auto_fail: 1,
  },
  queues: {
    waiting_for_qc: 6,
    processing: 0,
    failed_processing: 1,
    interrupted: 0,
    stale_uploads: 0,
    on_hold: 0,
    consent_forms_to_fix: 2,
  },
  team: [{ name: "Max Moderator", recordings: 30, recorded_hours: 12.5 }],
  storage_bytes: 3_200_000_000,
  calls: { placed: 12, recorded: 9, could_not_be_placed: 2, needs_a_person: 1, open: 0 },
  options: {
    languages: ["hi", "ta"],
    dialects: ["Awadhi"],
    staff: [{ id: "u7", name: "Max Moderator" }],
  },
  date_from: null,
  date_to: null,
};

const shareRow = (
  key: string,
  label: string,
  count: number,
  percent: number,
  target: number | null,
) => ({
  key,
  label,
  count,
  percent,
  target_percent: target,
  variance: target === null ? null : Math.round((percent - target) * 10) / 10,
});

/** One group of the Progress tab's "Still needed" (D-153). */
const need = (target: number | null, done: number, registered: number) => ({
  target,
  done,
  registered,
  still_needed: target === null ? null : Math.max(0, target - done - registered),
});

/** What the targets still need (D-153), worked out as backend/tests/test_progress.py does. */
const STILL_NEEDED = {
  speakers: {
    target: 500,
    by_age: true,
    by_gender: true,
    // A total's still needed adds up its genders': E (50-60) has no gender and fills neither.
    rows: [
      {
        key: "20-30",
        label: "20-30",
        male: need(100, 0, 0),
        female: need(100, 2, 0),
        total: { target: 200, done: 2, registered: 0, still_needed: 198 },
      },
      {
        key: "30-40",
        label: "30-40",
        male: need(75, 1, 1),
        female: need(75, 0, 0),
        total: { target: 150, done: 1, registered: 1, still_needed: 148 },
      },
      {
        key: "40-50",
        label: "40-50",
        male: need(50, 1, 0),
        female: need(50, 0, 0),
        total: { target: 100, done: 1, registered: 0, still_needed: 99 },
      },
      {
        key: "50-60",
        label: "50-60",
        male: need(25, 0, 0),
        female: need(25, 0, 0),
        total: { target: 50, done: 1, registered: 0, still_needed: 50 },
      },
    ],
    total: {
      key: "TOTAL",
      label: "Total",
      male: { target: 250, done: 2, registered: 1, still_needed: 247 },
      female: { target: 250, done: 2, registered: 0, still_needed: 248 },
      total: { target: 500, done: 5, registered: 1, still_needed: 495 },
    },
  },
  districts: {
    has_target: true,
    rows: [
      { key: "Goa|North Goa", label: "North Goa (Goa)", ...need(63, 2, 1) },
      { key: "Goa|South Goa", label: "South Goa (Goa)", ...need(63, 1, 0) },
      { key: "OTHER", label: "Other districts", ...need(null, 1, 0) },
    ],
    total: { key: "TOTAL", label: "Total", target: 126, done: 4, registered: 1, still_needed: 122 },
  },
  conversations: [
    {
      key: "ALL",
      label: "All conversations",
      target: 600,
      approved: 3,
      in_pipeline: 2,
      still_to_make: 595,
    },
    {
      key: "FACE_TO_FACE",
      label: "Face-to-face",
      target: 300,
      approved: 2,
      in_pipeline: 1,
      still_to_make: 297,
    },
    {
      key: "TELEPHONY",
      label: "Phone call",
      target: 300,
      approved: 1,
      in_pipeline: 1,
      still_to_make: 298,
    },
  ],
  capacity: {
    limit: 2,
    registered: 6,
    places_left: 2,
    conversations_to_make: 595,
    more_speakers_needed: 594,
  },
};

/** A project's Progress tab (D-148): 3 approved conversations of 5 speakers, one of them without
 * a gender, one conversation not measured yet; the project allows both types (made before D-153).
 */
export const PROGRESS = {
  project_id: "p1",
  pause_limit_seconds: 3,
  recording_mode: null as "FACE_TO_FACE" | "TELEPHONY" | null,
  still_needed: STILL_NEEDED,
  completed: {
    counts: "EFFECTIVE",
    completed_ms: 660_000,
    target_hours: 1,
    percent_of_target: 18.3,
    approved_conversations: 3,
    approved_ms: 1_020_000,
    approved_effective_ms: 660_000,
    not_measured: 1,
    recorded_conversations: 1,
    recorded_ms: 60_000,
    recorded_effective_ms: 30_000,
    effective_share_pct: 71.9,
  },
  conversations: {
    approved: 3,
    target: 600,
    percent_of_target: 0.5,
    not_started: 0,
    in_progress: 1,
    waiting_qc: 1,
    rejected: 1,
    cancelled: 1,
    by_status: { APPROVED: 3, AUDIO_QC: 1, IN_PROGRESS: 1, REJECTED: 1, CANCELLED: 1 },
  },
  speakers: {
    with_approved: 5,
    target: 500,
    percent_of_target: 1,
    registered: 6,
    limit: 2,
    at_limit: 4,
  },
  age_bands: {
    basis: "speakers",
    total: 5,
    has_target: true,
    rows: [
      shareRow("20-30", "20-30", 2, 40, 40),
      shareRow("30-40", "30-40", 1, 20, 30),
      shareRow("40-50", "40-50", 1, 20, 20),
      shareRow("50-60", "50-60", 1, 20, 10),
    ],
  },
  gender: {
    basis: "speakers",
    total: 5,
    has_target: true,
    rows: [
      shareRow("MALE", "Male", 2, 40, 50),
      shareRow("FEMALE", "Female", 2, 40, 50),
      shareRow("NOT_GIVEN", "Not given", 1, 20, null),
    ],
  },
  modes: {
    basis: "conversations",
    total: 3,
    has_target: true,
    rows: [
      shareRow("FACE_TO_FACE", "Face-to-face", 2, 66.7, 50),
      shareRow("TELEPHONY", "Phone call", 1, 33.3, 50),
    ],
  },
  districts: {
    basis: "speakers",
    total: 5,
    has_target: true,
    rows: [
      shareRow("Goa|North Goa", "North Goa (Goa)", 2, 40, 12.5),
      shareRow("Goa|South Goa", "South Goa (Goa)", 1, 20, 12.5),
      shareRow("OTHER", "Other districts", 1, 20, null),
    ],
  },
};

export const ALL_PERMISSIONS = [
  "settings.manage",
  "users.manage",
  "audit.view",
  "projects.create",
  "projects.view",
  "projects.manage",
  "projects.members",
  "participants.view",
  "participants.manage",
  "participants.add_own",
  "participants.contact",
  "participants.export",
  "consent.view",
  "tasks.view",
  "tasks.assign",
  "tasks.create_own",
  "calls.start",
  "calls.end",
  "recordings.create",
  "recordings.view",
  "recordings.download",
  "dashboard.view",
  "notes.view",
  "payments.manage",
];

const page = <T>(items: T[]) => ({ items, total: items.length, page: 1, page_size: 25 });
const ok =
  (body: unknown, status = 200): Handler =>
  () => [status, body];

export function worldHandlers(): Record<string, Handler> {
  return {
    "GET /api/v1/version": ok({ name: "ccp", version: "1.0.0", environment: "test" }),
    "GET /health/ready": ok({ status: "ready", checks: { database: "ok", redis: "ok" } }),
    "GET /api/v1/system/status": ok({
      status: "ready",
      checks: { database: "ok", redis: "ok" },
      version: { name: "ccp", version: "1.0.0", environment: "test" },
      alerts: { email_configured: true, recipients: 1, active: [] },
    }),
    "GET /api/v1/projects": ok(page([PROJECT])),
    "GET /api/v1/projects/p1": ok(PROJECT),
    "GET /api/v1/projects/p1/members": ok([MEMBER, MEMBER_2]),
    "GET /api/v1/projects/p1/export/summary": ok({
      recordings: 1,
      face_to_face: 1,
      telephony: 0,
      audio_bytes: 1_000_000,
      file_name: "both_HINDI_20261111_0900.zip",
      layout: "CLIENT",
      missing: 0,
    }),
    "GET /api/v1/projects/p1/exports": ok(page([EXPORT_JOB])),
    "GET /api/v1/projects/p1/member-candidates": ok([
      { user_id: "u3", email: "tara@example.org", display_name: "Tara", roles: ["QC_EXECUTIVE"] },
    ]),
    "GET /api/v1/projects/p1/participants": ok(page([PARTICIPANT, PARTICIPANT_B])),
    "GET /api/v1/projects/p1/progress": ok(PROGRESS),
    "GET /api/v1/projects/p1/participants/a1/consent": ok([]),
    "GET /api/v1/projects/p1/participants/a1/documents": ok(NO_DOCUMENTS),
    "GET /api/v1/tasks": ok(page([TASK_ROW])),
    "GET /api/v1/dashboard": ok(DASHBOARD),
    "GET /api/v1/portal/me": ok(PORTAL),
    "GET /api/v1/projects/p1/participants/a1/page": ok({ ...PORTAL, link_expires_at: null }),
    "GET /api/v1/tasks/t1": ok(TASK),
    "GET /api/v1/tasks/t1/timeline": ok([
      {
        at: "2026-11-09T00:00:00Z",
        kind: "status",
        actor: "Ada",
        text: "created -> DRAFT",
        from_status: null,
        to_status: "DRAFT",
        reason_code: null,
        comment: null,
      },
    ]),
    "GET /api/v1/tasks/t1/recordings": ok([]),
    "GET /api/v1/tasks/t1/calls": ok([]),
    "GET /api/v1/tasks/t1/audio-qc/checklist": ok(QC_CHECKLIST),
    "GET /api/v1/tasks/t1/device-details": ok(DEVICE_DETAILS),
    "PUT /api/v1/tasks/t1/audio-qc/draft": ok({
      answers: { conversation: {}, speakers: {}, consent: {} },
      saved_at: "2026-11-21T10:00:00Z",
      saved_by_name: "Quinn QC",
    }),
    "GET /api/v1/telephony/status": ok({ configured: true, provider: "TXCONTACT" }),
    "GET /api/v1/telephony/analytics": ok(CALL_ANALYTICS),
    "GET /api/v1/calls": ok({ items: [CALL_ROW], total: 1, page: 1, page_size: 25 }),
    "GET /api/v1/telephony/provider-traffic": ok({
      available: false,
      message: "TxContact refused the recording sign-in",
      first_day: "2026-10-15",
      last_day: "2026-11-13",
      data: null,
    }),
    "GET /api/v1/audit-logs": ok(
      page([
        {
          id: "e1",
          created_at: "2026-11-09T00:00:00Z",
          actor_email: "ada@example.org",
          action: "project.created",
          entity_type: "project",
          entity_id: "p1",
          project_id: "p1",
          before: null,
          after: { code: "HINDI" },
          ip: null,
          request_id: null,
        },
      ]),
    ),
    "GET /api/v1/payments/rates": ok([RATES]),
    "GET /api/v1/payments/moderators": ok(MODERATOR_PAY),
    "GET /api/v1/payments/participants": ok(PARTICIPANT_PAY),
    "GET /api/v1/users": ok(page([USER])),
    "GET /api/v1/users/u2": ok(USER),
    "GET /api/v1/settings": ok(SETTINGS),
    "GET /api/v1/auth/sessions": ok([
      {
        id: "s1",
        created_at: "2026-11-09T00:00:00Z",
        last_seen_at: "2026-11-09T00:00:00Z",
        expires_at: "2026-11-10T00:00:00Z",
        ip: null,
        user_agent: "test",
        current: true,
      },
    ]),
  };
}
