// Participants, tasks and audit-log API calls (Phase 3).
import type { TaskStatus } from "../lib/labels";
import { ApiError, apiRequest, query, seg, type Page } from "./client";
import type { ConsentMode, DeviceField, SpeakerIdWords } from "./projects";

export type { TaskStatus };

/** Speaker details (D-143), the same in every project; null = not given (or not shown to this
 * user). The native district is the participant's `district`. */
export interface SpeakerDetails {
  age: number | null;
  gender: string | null;
  current_state: string | null;
  current_district: string | null;
  current_pincode: string | null;
  native_state: string | null;
  native_pincode: string | null;
  native_language: string | null;
  education: string | null;
  education_medium: string | null;
  recording_state: string | null;
  recording_district: string | null;
  recording_pincode: string | null;
}

export interface Participant extends Partial<SpeakerDetails> {
  id: string;
  participant_code: string;
  language_code: string;
  dialect: string;
  /** The native district (D-121, D-143); empty when not given. */
  district?: string;
  /** Every speaker detail is given: a task needs it (D-143). */
  speaker_details_complete?: boolean;
  /** In the list, for people who make tasks: conversations that count toward the project's
   * per-speaker limit, and who they are already paired with (D-143); their speaking time in
   * seconds where the project limits it, else null (D-213). */
  pairing?: {
    conversations: number;
    paired_with: string[];
    speaking_seconds?: number | null;
  } | null;
  display_label: string | null;
  /** The number, or a masked one ("••••••3210") for people who may not see it in full. */
  phone: string | null;
  /** The phone above is masked: a form must not send it back as the number. */
  phone_masked: boolean;
  has_phone: boolean;
  /** Whether this user may open the person's consent history (managers, assigned moderator). */
  consent_visible: boolean;
  email: string | null; // only for people who may see contact details
  has_email: boolean;
  /** Bank details or a UPI ID are on file (D-176); the details as PaymentDetails says, null for
   * people who may not see them. */
  has_payment_details?: boolean;
  payment?: PaymentDetails | null;
  /** A moderator added them and the project asks an admin to approve them first: no task is
   * made with them until then (D-177). */
  waiting_approval?: boolean;
  /** The person's moderator in this project (the one who added them, or the one an admin gave
   * them to, D-184), for the people who manage participants; null: the admins'. */
  moderator_id?: string | null;
  moderator_name?: string | null;
  /** The participant's consent as it counts now: their own answer on the consent form (D-129;
   * "NONE" = not answered yet; WITHDRAWN only on answers from before D-129), or UPLOADED for a
   * signed form uploaded where the project takes uploads (D-144). */
  consent_status: "GIVEN" | "REFUSED" | "WITHDRAWN" | "UPLOADED" | "NONE" | null;
  link_active: boolean | null;
  /** Whether the signed consent form (this project) and the address proof are uploaded (D-144);
   * for people who manage participants, null for others. */
  has_consent_form?: boolean | null;
  has_address_proof?: boolean | null;
  /** Minutes in this project (D-095); only for people who may export it. Payable = half of
   * approved, since every conversation has two participants. */
  minutes?: ParticipantMinutes | null;
  notes: string | null;
  deleted: boolean;
  created_at: string;
}

/** A participant just added to a project, with what happened to their consent form email: it
 * goes out by itself (D-129), e.g. "Consent form emailed.". */
export interface AddedParticipant extends Participant {
  consent_email: string;
}

export interface ParticipantMinutes {
  conversations: number;
  recorded_minutes: number;
  approved_conversations: number;
  approved_minutes: number;
  payable_minutes: number;
}

export interface ParticipantFields extends SpeakerDetails {
  display_label: string;
  phone: string | null;
  language_code: string;
  dialect: string;
  /** The native district (D-143). */
  district: string;
  notes: string;
  /** Not sent = keep the stored address; empty = remove it. */
  email?: string | undefined;
  /** Bank details and UPI ID (D-176): none sent = keep the stored ones; any sent replace them
   * all, empty = not given. */
  account_holder?: string | undefined;
  account_number?: string | undefined;
  ifsc?: string | undefined;
  upi_id?: string | undefined;
}

/** A participant's bank details and UPI ID (D-176): whole for the project's admins and the
 * moderator who added them; `masked` (the account's last four digits, the UPI ID's bank) for
 * others who see the person. Empty strings: not given. */
export interface PaymentDetails {
  account_holder: string;
  account_number: string;
  ifsc: string;
  upi_id: string;
  masked: boolean;
  /** Shown whole but the UPI ID, which holds a number while the project keeps the person's phone
   * from this user (D-187): shown by its bank only, and not sent back by a form. */
  upi_masked?: boolean;
}

export interface Consent {
  id: string;
  task_id: string | null;
  status: "GIVEN" | "REFUSED" | "WITHDRAWN";
  method: string;
  policy_version: string;
  captured_by: string | null; // null: the participant answered the form themselves
  note: string;
  created_at: string;
}

export interface TaskSummary {
  id: string;
  task_code: string;
  project_id: string;
  recording_mode: "TELEPHONY" | "FACE_TO_FACE";
  status: TaskStatus;
  priority: "LOW" | "NORMAL" | "HIGH" | "URGENT";
  due_at: string | null;
  created_at: string;
}

/** A row of the task list (UXW-05): who holds the task and the codes of its two people. Older
 * fixtures may leave them out. */
export interface TaskListItem extends TaskSummary {
  moderator_name?: string | null;
  participant_a_code?: string;
  participant_b_code?: string;
}

export interface Party {
  id: string;
  participant_code: string;
  /** The speaker's ID as the client's files name it ("012", or the code itself): what they say
   * at the start (D-195). */
  speaker_id?: string;
  /** The name, for people who may see the participant's profile (null otherwise). */
  display_label: string | null;
  has_email: boolean;
  /** The participant's consent as it counts now (D-127, D-129): their answer on the consent
   * form, or UPLOADED for a signed form uploaded where the project takes uploads (D-144). */
  consent_status: string | null;
  consent_at: string | null;
  /** True when this consent lets the call and the recording go ahead. */
  may_record: boolean;
  /** Upload projects (D-144): the current signed form, for people who may look at it. */
  consent_form?: ParticipantDocument | null;
  /** The caller may upload or replace the signed form here (the project's admins, the task's
   * moderator while the task is open). */
  can_upload_consent_form?: boolean;
  /** Upload projects (D-175): an address proof is on file for the person. */
  has_address_proof?: boolean;
  /** Upload projects (D-175): the caller may photograph the address proof here (the project's
   * admins, the task's moderator before QC). */
  can_upload_address_proof?: boolean;
  /** The caller may open everything about the person (the project's admins, the task's
   * moderator while the task is open, D-182). */
  can_view_details?: boolean;
}

/** The people ("A", "B") whose consent, or in an Upload project whose photos (D-175), calling and
 * recording still wait for. */
export function waitingFor(task: TaskDetail): string[] {
  const missing = new Set([...task.consent_missing, ...(task.address_proof_missing ?? [])]);
  return ["A", "B"].filter((side) => missing.has(side));
}

/** A task at CONSENT_FIX (D-146): QC found a signed consent form not right. */
export interface ConsentFix {
  comment: string;
  by: string | null;
  at: string;
  /** The people whose form QC found not right; `replaced`: a new one is on file since (or, when
   * `by_upload` is false, the person has agreed online). */
  participants: {
    side: "A" | "B";
    participant_id: string;
    participant_code: string;
    replaced: boolean;
  }[];
  forms_replaced: boolean;
  /** The project takes signed forms now. False: it was switched to Online since, a signed form
   * no longer counts, and each person agrees on their personal page instead (SECB-03). */
  by_upload: boolean;
  /** The caller may send the task back to QC (its moderator, or someone who assigns tasks). */
  can_send_back: boolean;
}

export interface TaskDetail extends TaskSummary {
  /** The project the task belongs to (UXW-04). */
  project_code?: string;
  project_name?: string;
  held_from: TaskStatus | null;
  /** A rejected or cancelled task: the status it stopped at (FEW-11), or null. */
  ended_from?: TaskStatus | null;
  /** The caller may delete the task now: nothing has happened on it (FEW-12, D-115). */
  can_delete?: boolean;
  reason_code: string | null;
  participant_a: Party;
  participant_b: Party;
  moderator_id: string | null;
  moderator_name: string | null;
  allowed_transitions: TaskStatus[];
  reasons: Record<string, string[]>;
  can_assign: boolean;
  /** The moderator may be assigned or changed now (the server decides by status and role). */
  can_reassign: boolean;
  /** The caller may take the task back from its moderator now (D-168). */
  can_take_back: boolean;
  is_moderator: boolean;
  /** D-119: participants ("A", "B") without consent to record; recording waits for them. */
  consent_missing: string[];
  /** D-175, Upload projects: participants ("A", "B") with no address proof on file; calling and
   * recording wait for them too. */
  address_proof_missing?: string[];
  /** How participants give consent in the project (D-144). */
  consent_mode?: ConsentMode;
  /** The pages of a signed consent form (D-196): the camera asks for a photo of each. */
  consent_form_pages?: number;
  /** The pages of an address proof and how many must be there (D-200). */
  address_proof_pages?: number;
  address_proof_pages_required?: number;
  /** At CONSENT_FIX only (D-146). */
  consent_fix?: ConsentFix | null;
  /** D-147: the device details the project asks for each speaker (empty: none), and while the
   * task is In progress or Recorded the participant codes whose asked details are missing: Send
   * to QC waits for them. */
  device_fields?: DeviceField[];
  device_details_missing?: string[];
  /** D-185: the recording is clipped; Send to QC is refused. */
  recording_clipped?: boolean;
  /** What the moderator reads before recording or calling, for the task's mode (D-147). */
  reminders?: TaskReminders | null;
}

/** The project's reminders for one task's mode (D-147). */
export interface TaskReminders {
  /** Ask each speaker to start with their speaker ID; how (D-195): DIGITS, the ID only, digit by
   * digit; NAME_AND_ID, "I am <first name> and speaker ID <code>". */
  speaker_id: boolean;
  speaker_id_words?: SpeakerIdWords;
  topics: string[];
  avoid: string[];
  tips: string[];
}

export interface TimelineEntry {
  at: string;
  kind: "status" | "assignment" | "comment";
  actor: string | null;
  text: string;
  /** For a status change: from (null when the task was made) and to, with the reason given. */
  from_status: TaskStatus | null;
  to_status: TaskStatus | null;
  reason_code: string | null;
  comment: string | null;
}

export interface AuditEntry {
  id: string;
  created_at: string;
  actor_email: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  project_id: string | null;
  before: unknown;
  after: unknown;
  ip: string | null;
  request_id: string | null;
}

type Params = Record<string, string | number | undefined>;
const pp = (projectId: string) => `/api/v1/projects/${seg(projectId)}/participants`;

/** A page of participants; `can_add`: the caller may add someone here, `can_create_task`: may
 * make a task here (the project's admins, and a moderator an admin allowed, D-183, D-184). */
export const listParticipants = (projectId: string, params: Params) =>
  apiRequest<Page<Participant> & { can_add?: boolean; can_create_task?: boolean }>(
    `${pp(projectId)}${query(params)}`,
  );
/** The project's participants with their details as a file (D-216): no phone number, email or
 * bank details. For the people who manage participants; audited. */
export const participantDetailsPath = (projectId: string, format: "xlsx" | "csv") =>
  `${pp(projectId)}/export/details${query({ format })}`;
export interface LinkCandidate {
  id: string;
  participant_code: string;
  display_label: string | null;
  language_code: string;
  dialect: string;
}

/** Existing participants from the caller's other projects, to add here (D-090). */
export const linkCandidates = (projectId: string, search: string) =>
  apiRequest<LinkCandidate[]>(`${pp(projectId)}/link-candidates${query({ search })}`);
export const linkParticipant = (projectId: string, participantCode: string) =>
  apiRequest<AddedParticipant>(`${pp(projectId)}/link`, {
    method: "POST",
    body: { participant_code: participantCode },
  });
export const createParticipant = (projectId: string, body: ParticipantFields) =>
  apiRequest<AddedParticipant>(pp(projectId), { method: "POST", body });
export const correctParticipant = (projectId: string, id: string, body: ParticipantFields) =>
  apiRequest<Participant>(`${pp(projectId)}/${seg(id)}`, { method: "PATCH", body });
/** An admin approves a person a moderator added, where the project asks it (D-177). */
export const approveParticipant = (projectId: string, id: string) =>
  apiRequest<Participant>(`${pp(projectId)}/${seg(id)}/approve`, { method: "POST" });
/** Gives the person to a moderator of the project, or back to the admins (null) (D-184). */
export const setParticipantModerator = (
  projectId: string,
  id: string,
  moderatorId: string | null,
) =>
  apiRequest<Participant>(`${pp(projectId)}/${seg(id)}/moderator`, {
    method: "PUT",
    body: { moderator_id: moderatorId },
  });
export const deleteParticipant = (projectId: string, id: string, reason: string) =>
  apiRequest<Participant>(`${pp(projectId)}/${seg(id)}/delete`, {
    method: "POST",
    body: { reason },
  });
export const consentHistory = (projectId: string, id: string) =>
  apiRequest<Consent[]>(`${pp(projectId)}/${seg(id)}/consent`);

export const listTasks = (params: Params) =>
  apiRequest<Page<TaskListItem>>(`/api/v1/tasks${query(params)}`);
/** The task list under the same filters as a file, every page, with all its details (D-216). For
 * the people who assign tasks; audited. */
export const tasksExportPath = (params: Params, format: "xlsx" | "csv") =>
  `/api/v1/tasks/export${query({ ...params, format })}`;
export const getTask = (id: string) => apiRequest<TaskDetail>(`/api/v1/tasks/${seg(id)}`);
export const createTask = (body: {
  project_id: string;
  recording_mode: string;
  participant_a_id: string;
  participant_b_id: string;
  priority: string;
  due_at: string | null;
  moderator_id?: string;
}) => apiRequest<TaskDetail>("/api/v1/tasks", { method: "POST", body });
/** Delete a task made by mistake, while nothing has happened on it (D-115). */
export const deleteTask = (id: string, reason: string) =>
  apiRequest<null>(`/api/v1/tasks/${seg(id)}/delete`, { method: "POST", body: { reason } });
/** Take the task back from its moderator: it is unassigned again (D-168). */
export const unassignModerator = (id: string, reason: string) =>
  apiRequest<TaskDetail>(`/api/v1/tasks/${seg(id)}/unassign`, { method: "POST", body: { reason } });
export const assignModerator = (id: string, userId: string, reason: string) =>
  apiRequest<TaskDetail>(`/api/v1/tasks/${seg(id)}/assign`, {
    method: "POST",
    body: { user_id: userId, reason: reason || null },
  });
export const transitionTask = (id: string, to: TaskStatus, reasonCode: string, comment: string) =>
  apiRequest<TaskDetail>(`/api/v1/tasks/${seg(id)}/transition`, {
    method: "POST",
    body: { to, reason_code: reasonCode || null, comment },
  });
/** The moderator (or an admin) sends the same recording back to QC once the consent forms QC
 * found not right were replaced (D-146). */
export const sendBackToQc = (id: string, comment = "") =>
  apiRequest<TaskDetail>(`/api/v1/tasks/${seg(id)}/consent-fix/send-to-qc`, {
    method: "POST",
    body: { comment },
  });
export const addComment = (id: string, body: string) =>
  apiRequest<TimelineEntry>(`/api/v1/tasks/${seg(id)}/comments`, {
    method: "POST",
    body: { body },
  });
export const getTimeline = (id: string) =>
  apiRequest<TimelineEntry[]>(`/api/v1/tasks/${seg(id)}/timeline`);

export const listAudit = (params: Params) =>
  apiRequest<Page<AuditEntry>>(`/api/v1/audit-logs${query(params)}`);
/** The entries under the same filters as a file (D-216: a person's Activity); audited. */
export const auditExportPath = (params: Params, format: "xlsx" | "csv") =>
  `/api/v1/audit-logs/export${query({ ...params, format })}`;

export const emailPortalLink = (projectId: string, participantId: string) =>
  apiRequest<{ sent: boolean; expires_at: string }>(
    `${pp(projectId)}/${seg(participantId)}/portal-link/email`,
    { method: "POST" },
  );

/** "Email consent form again": the one way to send the consent form by hand, for an email that
 * was lost; everyone is emailed it by themselves when they join a project (D-129). Says what was
 * done. */
export async function emailConsentForm(
  projectId: string,
  p: { id: string; participant_code: string; display_label: string | null },
): Promise<string> {
  const r = await emailPortalLink(projectId, p.id);
  if (!r.sent) {
    throw new ApiError({
      status: 0,
      code: "EMAIL_NOT_SENT",
      message: "The email could not be sent.",
    });
  }
  return `Consent form emailed to ${p.display_label ?? p.participant_code}.`;
}

export interface ImportResult {
  rows: {
    line: number;
    name: string;
    ok: boolean;
    message: string;
    participant_code: string | null;
  }[];
  ready: number;
  created: number;
}
export const importParticipants = (projectId: string, csv: string, confirm: boolean) =>
  apiRequest<ImportResult>(`${pp(projectId)}/import`, { method: "POST", body: { csv, confirm } });

export interface TaskImportResult {
  rows: {
    line: number;
    pair: string;
    ok: boolean;
    message: string;
    task_code: string | null;
  }[];
  ready: number;
  created: number;
}

/** Many tasks from a CSV of participant codes (D-083); confirm=false only checks the rows. */
export const importTasks = (projectId: string, csv: string, confirm: boolean) =>
  apiRequest<TaskImportResult>("/api/v1/tasks/import", {
    method: "POST",
    body: { project_id: projectId, csv, confirm },
  });

export interface BulkResult {
  results: { participant_id: string; participant_code: string; ok: boolean; message: string }[];
  done: number;
  failed: number;
}
export const bulkParticipants = (
  projectId: string,
  body: {
    action: "assign" | "remove" | "send_consent";
    participant_ids: string[];
    target_project_id?: string;
    reason?: string;
  },
) => apiRequest<BulkResult>(`${pp(projectId)}/bulk`, { method: "POST", body });

export interface ConsentAnswer {
  status: "GIVEN" | "REFUSED" | "WITHDRAWN";
  answered_at: string;
  policy_version: string;
}
export interface ConsentFormView {
  participant_code: string;
  project_code: string;
  project_name: string;
  form_text: string;
  form_version: string;
  answered: boolean;
  current: ConsentAnswer | null;
  earlier: ConsentAnswer[];
}
export const consentFormFileUrl = (projectId: string, participantId: string) =>
  `${pp(projectId)}/${seg(participantId)}/consent-form/file`;

/** One session (task) a participant was part of, as the details view lists it (D-104). */
export interface ParticipantSession {
  task_id: string;
  task_code: string;
  mode: "TELEPHONY" | "FACE_TO_FACE";
  slot: "A" | "B";
  status: TaskStatus;
  created_at: string;
  other_participant_code: string;
  moderator: string | null;
  recordings: number;
  recording_seconds: number | null;
  recorded_at: string | null;
  phone_calls: number;
}
/** Everything the platform holds about one participant in one project (D-104). */
export interface ParticipantDetails {
  participant: Participant;
  updated_at: string;
  added_by: string | null;
  projects: { id: string; code: string; name: string }[];
  removed: { at: string; by: string | null; reason: string | null } | null;
  link: {
    active: boolean;
    created_at: string;
    created_by: string | null;
    expires_at: string;
    last_used_at: string | null;
    handed_out: boolean;
  } | null;
  consent_form: ConsentFormView | null;
  sessions: ParticipantSession[];
  sessions_total: number;
  minutes: ParticipantMinutes | null;
  calls: {
    total: number;
    recorded: number;
    last_at: string | null;
    last_state: string | null;
  } | null;
}
export const participantDetails = (projectId: string, participantId: string) =>
  apiRequest<ParticipantDetails>(`${pp(projectId)}/${seg(participantId)}/details`);

// ------------------------------------------------- uploaded documents (D-144)

/** The largest scan taken, in MB (the server's MAX_DOCUMENT_BYTES; a backend test checks they
 * match). */
export const MAX_DOCUMENT_MB = 10;
/** The file types taken: a PDF or a photo of the page. */
export const DOCUMENT_ACCEPT = ".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png";

export type DocumentKind = "CONSENT_FORM" | "ADDRESS_PROOF";
const KIND_PATH: Record<DocumentKind, string> = {
  CONSENT_FORM: "consent-form",
  ADDRESS_PROOF: "address-proof",
};

/** One uploaded file; `replaced_at` is set on an earlier version. */
export interface ParticipantDocument {
  id: string;
  kind: DocumentKind;
  file_name: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  uploaded_by: string | null;
  uploaded_at: string;
  replaced_by: string | null;
  replaced_at: string | null;
}

/** One participant's documents in a project, as far as this user may see them. */
export interface ParticipantDocuments {
  consent_mode: ConsentMode;
  /** The pages of a signed consent form (D-196). */
  consent_form_pages: number;
  /** The pages of an address proof and how many must be there (D-200). */
  address_proof_pages: number;
  address_proof_pages_required: number;
  consent_form: ParticipantDocument | null;
  address_proof: ParticipantDocument | null;
  earlier: ParticipantDocument[];
  may_view_address_proof: boolean;
  may_upload_consent_form: boolean;
  may_upload_address_proof: boolean;
  /** D-201: the tasks with the person at Audio QC that alone stop the caller replacing the signed
   * form, by code where the caller may see the task; empty otherwise. */
  consent_form_held_by_qc: string[];
  /** D-202: how many more such tasks the caller may not see (another moderator's). */
  consent_form_held_by_other_tasks: number;
  max_bytes: number;
}

export const participantDocuments = (projectId: string, participantId: string) =>
  apiRequest<ParticipantDocuments>(`${pp(projectId)}/${seg(participantId)}/documents`);

/** What is wrong with a file before it is sent (type or size), or "" when it can go. */
export function documentProblem(file: File | null | undefined): string {
  if (!file) return "";
  if (
    !/\.(pdf|jpe?g|png)$/i.test(file.name) &&
    !/^(application\/pdf|image\/(jpeg|png))$/.test(file.type)
  )
    return "Choose a PDF, JPEG or PNG file.";
  if (file.size === 0) return "This file is empty.";
  if (file.size > MAX_DOCUMENT_MB * 1024 * 1024)
    return `This file is larger than ${MAX_DOCUMENT_MB} MB. Scan it at a lower resolution, or as a smaller PDF.`;
  return "";
}

/** Sends the file itself; the server checks its type from its first bytes. */
export const uploadDocument = (
  projectId: string,
  participantId: string,
  kind: DocumentKind,
  file: File,
) =>
  apiRequest<ParticipantDocument>(
    `${pp(projectId)}/${seg(participantId)}/documents/${KIND_PATH[kind]}`,
    {
      method: "POST",
      file,
      headers: {
        "Content-Type": file.type || "application/octet-stream",
        // The server keeps 200 characters of the name; percent-encoded it stays a short header.
        "X-File-Name": encodeURIComponent(Array.from(file.name).slice(0, 200).join("")),
      },
    },
  );

/** A short-lived link to look at the file (it opens in the browser). */
export const documentLink = (projectId: string, participantId: string, documentId: string) =>
  apiRequest<{ url: string; expires_in: number }>(
    `${pp(projectId)}/${seg(participantId)}/documents/${seg(documentId)}/url`,
    { method: "POST" },
  );
