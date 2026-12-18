// Saving one part of a project (D-150): the Overview's settings or one section of the Rules, with
// the rest of the project sent back as it is now. Only the project pages use it, so it loads with
// them rather than with the first screen.
import { ApiError } from "./client";
import {
  getProject,
  sameValue,
  updateProject,
  type Project,
  type ProjectFields,
  type ProjectRules,
  type ProjectSettings,
} from "./projects";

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
  max_speaking_minutes_per_speaker: p.max_speaking_minutes_per_speaker,
  unique_pairs: p.unique_pairs,
  speakers_in_id_order: p.speakers_in_id_order,
  payment_details_required: p.payment_details_required,
  moderator_participants_need_approval: p.moderator_participants_need_approval,
  task_hold_hours: p.task_hold_hours,
  consent_mode: p.consent_mode,
  consent_form_pages: p.consent_form_pages,
  address_proof_pages: p.address_proof_pages,
  address_proof_pages_required: p.address_proof_pages_required,
  sqc_percent: p.sqc_percent,
  qc_takes_recording_length: p.qc_takes_recording_length,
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
