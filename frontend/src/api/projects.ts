import { ApiError, apiRequest, query, seg, type Page } from "./client";

export type ProjectStatus = "DRAFT" | "ACTIVE" | "PAUSED" | "COMPLETED" | "ARCHIVED";
export type Mode = "TELEPHONY" | "FACE_TO_FACE";
/** How participants give consent (D-144): ONLINE on their personal page, or UPLOAD, a scanned
 * signed form that staff upload. */
export type ConsentMode = "ONLINE" | "UPLOAD";

export interface AudioRule {
  mode: Mode;
  sample_rate: number;
  bit_depth: 16 | 24 | 32;
  channels: 1 | 2;
  max_silence_pct: string;
  max_clipping_pct: string | null;
  min_duration_seconds: number;
  max_duration_seconds: number | null;
}

export interface Language {
  language_code: string;
  dialect: string;
}

export interface RetentionRule {
  asset_kind: string;
  retain_days: number;
}

export interface ProjectSummary {
  id: string;
  code: string;
  name: string;
  status: ProjectStatus;
  allows_telephony: boolean;
  allows_face_to_face: boolean;
  target_telephony_hours_per_day: string;
  target_face_to_face_hours_per_day: string;
  created_at: string;
}

/** What the project's Overview form edits. */
export interface ProjectSettings {
  name: string;
  description: string;
  allows_telephony: boolean;
  allows_face_to_face: boolean;
  target_telephony_hours_per_day: string;
  target_face_to_face_hours_per_day: string;
  phone_visibility_policy: "ADMINS_ONLY" | "ASSIGNED_MODERATOR";
  consent_policy_version: string;
  consent_text: string;
}

/** One question of the QC checklist (D-146). `fails_on`: the answer that fails the recording;
 * null = an observation, recorded and never failing. */
export interface ChecklistItem {
  key: string;
  question: string;
  scope: "conversation" | "speaker";
  fails_on: "yes" | "no" | null;
  required: boolean;
}

/** The device details a project may ask for each speaker (D-147). */
export type DeviceField =
  "device_make" | "device_model" | "bluetooth_earphones" | "wired_earphones" | "loudspeaker_on";

/** What the moderator reads before recording and calling (D-147): whether each speaker starts
 * with their first name and speaker ID, what to talk about and avoid, and tips per mode. */
export interface Reminders {
  speaker_id: boolean;
  topics: string[];
  avoid: string[];
  face_to_face: string[];
  telephony: string[];
}

/** What counts as completed minutes (D-148): the effective speech of approved conversations, or
 * their full length. */
export type ProgressCounts = "EFFECTIVE" | "FULL";

/** An age band of the targets (D-148): ages from `from` up to, but not including, `to` (the band
 * that ends highest also takes `to`), and the percent of speakers wanted in it. */
export interface AgeBand {
  from: number;
  to: number;
  percent: number;
}

/** A district the speakers should come from (D-148); each listed one expects an equal share. */
export interface TargetDistrict {
  state: string;
  district: string;
}

/** How a project's exports are laid out (D-149): the speaker-pair delivery format (CLIENT, the
 * first client's) or the platform's own; speaker and conversation IDs as numbers (001, CON045) or
 * as codes. */
export type ExportLayout = "CLIENT" | "PLATFORM";
export type SpeakerIdStyle = "NUMBER" | "CODE";
export type ConversationIdStyle = "CON_NUMBER" | "CODE";

/** What the project's Rules tab edits (D-145). Every client rule is the project's own setting;
 * a new project starts with the server's defaults. */
export interface ProjectRules {
  /** The ages the project takes (any person is 1 to 120); 20 and 60 at the start. */
  speaker_min_age: number;
  speaker_max_age: number;
  /** The speaker details a person needs before a task (names from lib/speakers SPEAKER_FIELDS);
   * all of them at the start. */
  required_speaker_details: string[];
  /** At most this many conversations per speaker in the project; null = no limit (D-143). */
  max_conversations_per_speaker: number | null;
  /** The same two speakers never share a second task (D-143). */
  unique_pairs: boolean;
  /** A task not recorded after this many hours with one moderator is taken back; null = never
   * (D-168). */
  task_hold_hours: number | null;
  /** Consent online, or a scanned signed form uploaded by staff (D-144). */
  consent_mode: ConsentMode;
  /** A QC pass approves the task, with no admin review (D-138). */
  qc_final_approval: boolean;
  /** What the QC Executive answers Yes or No for each recording (D-146); the first client's list
   * at the start. */
  qc_checklist: ChecklistItem[];
  /** What the moderator fills for each speaker before QC, and reads before recording (D-147);
   * the first client's at the start. */
  device_fields: DeviceField[];
  recording_reminders: Reminders;
  /** Audio and progress (D-148): a silent stretch inside the speech longer than this is a long
   * pause (1 to 30, 3 at the start); long pauses ask QC for a listen; what completed minutes
   * count on the Progress tab and the dashboard. */
  pause_limit_seconds: number;
  long_pauses_need_review: boolean;
  progress_counts: ProgressCounts;
  /** Targets (D-148); null or empty = no target. Hours count as `progress_counts` says. */
  target_hours: string | null;
  target_speakers: number | null;
  target_conversations: number | null;
  target_age_bands: AgeBand[];
  /** Percents for MALE and FEMALE, or {} for none. */
  target_gender: Partial<Record<"MALE" | "FEMALE", number>>;
  /** Percents for FACE_TO_FACE and TELEPHONY, or {} for none. */
  target_modes: Partial<Record<Mode, number>>;
  target_districts: TargetDistrict[];
  /** How exports are laid out and named (D-149); the speaker-pair format at the start. The audio
   * file name is made of {a}, {b}, {a_pin}, {b_pin} and {conversation}. */
  export_layout: ExportLayout;
  speaker_id_style: SpeakerIdStyle;
  conversation_id_style: ConversationIdStyle;
  audio_name_pattern: string;
}

/** Everything the project's PATCH takes: a field left out would go back to its default, so the
 * Overview and Rules tabs each send the other's part as it is. */
export type ProjectFields = ProjectSettings & ProjectRules;

export interface Project extends ProjectSummary, ProjectFields {
  status_reason: string | null;
  status_changed_at: string | null;
  languages: Language[];
  audio_rules: AudioRule[];
  retention_rules: RetentionRule[];
  accepts_new_work: boolean;
  /** When the project was last saved: sent back as `expected_updated_at`, so the server can
   * refuse a save over someone else's newer one (PROJECT_CHANGED). */
  updated_at: string;
}

/** The Overview's own fields (the keys of ProjectSettings). */
export const SETTINGS_KEYS = [
  "name",
  "description",
  "allows_telephony",
  "allows_face_to_face",
  "target_telephony_hours_per_day",
  "target_face_to_face_hours_per_day",
  "phone_visibility_policy",
  "consent_policy_version",
  "consent_text",
] as const satisfies readonly (keyof ProjectSettings)[];

export const projectSettings = (p: Project): ProjectSettings => ({
  name: p.name,
  description: p.description,
  allows_telephony: p.allows_telephony,
  allows_face_to_face: p.allows_face_to_face,
  target_telephony_hours_per_day: p.target_telephony_hours_per_day,
  target_face_to_face_hours_per_day: p.target_face_to_face_hours_per_day,
  phone_visibility_policy: p.phone_visibility_policy,
  consent_policy_version: p.consent_policy_version,
  consent_text: p.consent_text,
});

export const projectRules = (p: Project): ProjectRules => ({
  speaker_min_age: p.speaker_min_age,
  speaker_max_age: p.speaker_max_age,
  required_speaker_details: p.required_speaker_details,
  max_conversations_per_speaker: p.max_conversations_per_speaker,
  unique_pairs: p.unique_pairs,
  task_hold_hours: p.task_hold_hours,
  consent_mode: p.consent_mode,
  qc_final_approval: p.qc_final_approval,
  qc_checklist: p.qc_checklist,
  device_fields: p.device_fields,
  recording_reminders: p.recording_reminders,
  pause_limit_seconds: p.pause_limit_seconds,
  long_pauses_need_review: p.long_pauses_need_review,
  progress_counts: p.progress_counts,
  target_hours: p.target_hours,
  target_speakers: p.target_speakers,
  target_conversations: p.target_conversations,
  target_age_bands: p.target_age_bands,
  target_gender: p.target_gender,
  target_modes: p.target_modes,
  target_districts: p.target_districts,
  export_layout: p.export_layout,
  speaker_id_style: p.speaker_id_style,
  conversation_id_style: p.conversation_id_style,
  audio_name_pattern: p.audio_name_pattern,
});

export interface Member {
  user_id: string;
  email: string | null; // shown only to people who manage the team
  display_name: string;
  roles: string[];
  status: string;
  added_at: string;
}

export interface Candidate {
  user_id: string;
  email: string;
  display_name: string;
  roles: string[];
}

/** The kinds of file a retention rule can delete (PROJ-008): the only ones the platform stores per
 * recording. Face-to-face: what the browser captured and the 16 kHz WAV made from it; phone
 * calls: the phone system's mixed recording and the 16 kHz WAV made from it. */
export const ASSET_KINDS = [
  "BROWSER_ORIGINAL",
  "FTF_DERIVED_PCM",
  "PROVIDER_ORIGINAL_MIXED",
  "TELEPHONY_DERIVED_PCM",
] as const;

/** Allowed next statuses, mirroring the backend rule (the backend still decides). */
export const NEXT_STATUSES: Record<ProjectStatus, ProjectStatus[]> = {
  DRAFT: ["ACTIVE", "ARCHIVED"],
  ACTIVE: ["PAUSED", "COMPLETED", "ARCHIVED"],
  PAUSED: ["ACTIVE", "ARCHIVED"],
  COMPLETED: ["ACTIVE", "ARCHIVED"],
  ARCHIVED: ["ACTIVE"],
};

/** Moves that need a reason in words: archiving an active or paused project, and reopening a
 * completed or archived one (mirrors the backend, which still decides). */
export const needsStatusReason = (from: ProjectStatus, to: ProjectStatus) =>
  (to === "ARCHIVED" && (from === "ACTIVE" || from === "PAUSED")) ||
  (to === "ACTIVE" && (from === "COMPLETED" || from === "ARCHIVED"));

const base = (id: string) => `/api/v1/projects/${seg(id)}`;

export const listProjects = (params: Record<string, string | number | undefined>) =>
  apiRequest<Page<ProjectSummary>>(`/api/v1/projects${query(params)}`);

/** The server gives at most 100 projects a page (newest first). */
const ALL_PAGE_SIZE = 100;

/** Every project the person can see, read page by page, for pickers and code lookups: one page
 * of 100 would silently drop the oldest projects once there are more. */
export async function listAllProjects(
  params: Record<string, string | number | undefined> = {},
): Promise<Page<ProjectSummary>> {
  const items: ProjectSummary[] = [];
  let total = 0;
  for (let page = 1; ; page += 1) {
    const got = await listProjects({ ...params, page, page_size: ALL_PAGE_SIZE });
    items.push(...got.items);
    total = got.total;
    if (got.items.length < ALL_PAGE_SIZE || items.length >= total) break;
  }
  return { items, total, page: 1, page_size: items.length };
}

export const getProject = (id: string) => apiRequest<Project>(base(id));
/** A new project gets the server's default rules unless they are given (D-145). */
export const createProject = (body: ProjectSettings & Partial<ProjectRules> & { code?: string }) =>
  apiRequest<Project>("/api/v1/projects", { method: "POST", body });
/** `expected_updated_at`: the project's `updated_at` as it was read; the server answers 409
 * PROJECT_CHANGED when someone saved it since. Left out, the save is not checked. */
export const updateProject = (id: string, body: ProjectFields & { expected_updated_at?: string }) =>
  apiRequest<Project>(base(id), {
    method: "PATCH",
    // The server keeps a rule that is left out: "never" is sent as 0 (D-168).
    body: { ...body, task_hold_hours: body.task_hold_hours ?? 0 },
  });

/** A value as text with every object's keys in order, so two copies compare equal whatever order
 * their keys came in. */
const stableJson = (value: unknown) =>
  JSON.stringify(value, (_key, v: unknown) =>
    v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))
      : v,
  );
/** Whether two values hold the same data (a typed copy against the saved one, for example). */
export const sameValue = (a: unknown, b: unknown) => stableJson(a) === stableJson(b);

export const PROJECT_CHANGED_MESSAGE =
  "Someone else saved this project after you opened it. Reload the page to see their changes, then save again.";

/**
 * Saves one part of a project: the Overview's settings, or one section of the Rules (D-150). The
 * PATCH takes the whole project, so the project is read again first and everything else goes back
 * as it is now: what another person or another tab saved meanwhile is kept, not undone. When this
 * part itself was changed since `opened` was read, nothing is sent and the answer is
 * PROJECT_CHANGED, the same as the server gives when a save comes in between.
 */
export async function saveProjectPart<K extends keyof ProjectFields>(
  opened: Project,
  keys: readonly K[],
  values: Pick<ProjectFields, K>,
): Promise<Project> {
  const fresh = await getProject(opened.id);
  if (keys.some((key) => !sameValue(fresh[key], opened[key])))
    throw new ApiError({ status: 409, code: "PROJECT_CHANGED", message: PROJECT_CHANGED_MESSAGE });
  const own = Object.fromEntries(keys.map((key) => [key, values[key]])) as Pick<ProjectFields, K>;
  return updateProject(opened.id, {
    ...projectSettings(fresh),
    ...projectRules(fresh),
    ...own,
    expected_updated_at: fresh.updated_at,
  });
}
export const changeProjectStatus = (id: string, status: ProjectStatus, reason: string) =>
  apiRequest<Project>(`${base(id)}/status`, {
    method: "POST",
    body: { status, reason: reason || null },
  });
export const setLanguages = (id: string, languages: Language[]) =>
  apiRequest<Project>(`${base(id)}/languages`, { method: "PUT", body: { languages } });
export const setAudioRules = (id: string, rules: AudioRule[]) =>
  apiRequest<Project>(`${base(id)}/audio-rules`, { method: "PUT", body: { rules } });
export const setRetention = (id: string, rules: RetentionRule[]) =>
  apiRequest<Project>(`${base(id)}/retention`, { method: "PUT", body: { rules } });
export const listMembers = (id: string) => apiRequest<Member[]>(`${base(id)}/members`);

export type BundleContent = "audio" | "metadata" | "both";
export type ReportContent = "progress" | "participants";
export type ExportScope = "approved" | "finished";
export type TableFormat = "csv" | "tsv";
export type ExportState = "QUEUED" | "RUNNING" | "READY" | "FAILED" | "EXPIRED";
/** What goes into a bundle of recordings (D-105). */
export interface ExportChoice {
  content: BundleContent;
  scope: ExportScope;
  table_format: TableFormat;
  mode: "FACE_TO_FACE" | "TELEPHONY" | null;
  language: string | null;
  recorded_from: string | null; // YYYY-MM-DD, counted in India Standard Time
  recorded_to: string | null;
  originals: boolean; // what was recorded before processing; project managers only
  contact: boolean; // names, phone numbers, email addresses; needs participants.export
}
export interface ExportSummary {
  recordings: number;
  face_to_face: number;
  telephony: number;
  audio_bytes: number;
  file_name: string;
  /** The project's layout (D-149), and in the client's format how many values and files are
   * not on file (the rows of MISSING.csv). */
  layout: ExportLayout;
  missing: number;
}
export interface ExportJob {
  id: string;
  state: ExportState;
  content: BundleContent;
  scope: ExportScope;
  table_format: TableFormat;
  filters: Partial<ExportChoice> & { layout?: ExportLayout };
  file_name: string;
  recordings: number;
  files: number;
  missing: number;
  size_bytes: number;
  sha256: string | null;
  error: string | null;
  requested_by: string | null;
  /** Its maker or a project admin may remove it (D-160). */
  can_remove: boolean;
  created_at: string;
  finished_at: string | null;
  expires_at: string | null;
  downloads: number;
  last_downloaded_at: string | null;
}
/** What a bundle would hold, before asking for it. */
export const exportSummary = (id: string, choice: ExportChoice) =>
  apiRequest<ExportSummary>(
    `${base(id)}/export/summary${query({
      content: choice.content,
      scope: choice.scope,
      mode: choice.mode ?? undefined,
      language: choice.language ?? undefined,
      recorded_from: choice.recorded_from ?? undefined,
      recorded_to: choice.recorded_to ?? undefined,
      originals: choice.originals ? "true" : undefined,
    })}`,
  );
/** A report is a plain link: one table, as CSV or TSV. */
export const reportPath = (id: string, content: ReportContent, format: TableFormat) =>
  `${base(id)}/export${query({ content, format })}`;
/** Ask for a bundle; it is prepared in the background and appears in the list of exports. */
export const requestExport = (id: string, choice: ExportChoice) =>
  apiRequest<ExportJob>(`${base(id)}/exports`, { method: "POST", body: choice });
export const listExports = (id: string) =>
  apiRequest<Page<ExportJob>>(`${base(id)}/exports${query({ page_size: 20 })}`);
/** A link to a prepared bundle that works for a few minutes; every link is audited. */
export const exportLink = (id: string, jobId: string) =>
  apiRequest<{ url: string; valid_seconds: number; file_name: string; sha256: string | null }>(
    `${base(id)}/exports/${seg(jobId)}/download-link`,
    { method: "POST" },
  );
export const removeExport = (id: string, jobId: string) =>
  apiRequest<ExportJob>(`${base(id)}/exports/${seg(jobId)}`, { method: "DELETE" });
export const listCandidates = (id: string, search: string) =>
  apiRequest<Candidate[]>(`${base(id)}/member-candidates${query({ search })}`);
/** The email the picker found the person by goes with the id (D-163). */
export const addMember = (id: string, userId: string, email: string) =>
  apiRequest<null>(`${base(id)}/members`, {
    method: "POST",
    body: { user_id: userId, email },
  });
export const removeMember = (id: string, userId: string) =>
  apiRequest<null>(`${base(id)}/members/${seg(userId)}`, { method: "DELETE" });
