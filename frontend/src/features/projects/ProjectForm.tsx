// Shared fields for creating and editing a project (PROJ-001..005). The project's rules (speakers,
// pairing, consent, approval) are on its Rules tab (D-145); a new project starts with the defaults.
// A project records one type, face-to-face or phone calls (D-153): two choices, one daily target.
// The type and how participants give consent are chosen on the new-project page and fixed after
// (D-173): the Overview shows the type as text (a project made before D-153 still chooses one).
// On the Overview, edits not saved yet ask before the page is left (FEA-04); the new-project page
// does not ask, as it leaves by itself once the project is made. The fields are a section titled
// "Project details": on the Overview its Save is on the title bar, as on the Rules pages; a new
// project's Create button stays under the fields (D-158).
import { useId, useState, type FormEvent, type ReactNode } from "react";

import { sameValue, type ConsentMode, type ProjectSettings } from "../../api/projects";
import { Button } from "../../components/form/Button";
import { Select } from "../../components/form/Select";
import { TextField } from "../../components/form/TextField";
import { UnsavedChangesGuard } from "../../hooks/useUnsavedChanges";
// The description and the consent form's text grow with their words, from their rows up, so they
// never scroll on their own (D-157, D-158).
import { CONSENT_HINTS, CONSENT_MODES } from "./consentMode";
import { GrowBox } from "./GrowBox";
import { onlyMode, type RecordingMode } from "./recordingType";
import "./overview.css";

/** Filled in on every new project; the admin edits it to fit the project (D-083). */
export const SAMPLE_CONSENT_TEXT = `Consent to be recorded

What this is about
We are collecting recordings of everyday conversations between two people. The recordings help build and test speech technology, such as systems that understand spoken languages.

What will happen
- You will talk with another person for a set time. A moderator records the conversation.
- Only your voice and the conversation are recorded. No video is recorded.
- We note the language and dialect you speak.

How your recording is used and kept
- The recording, with your language and dialect, may be shared with the client of this project for speech research and product development.
- Your name, phone number and email address are never shared with the client.
- Recordings are stored securely and kept only as long as the project needs them.

Your choice
- Taking part is your choice. Saying no has no effect on you.
- You can stop the recording at any time.
- You can withdraw your consent later from your personal page.

Questions
If you have a question, ask the moderator or the project team before you agree.

By clicking "I agree" you confirm that you have read this form, you are 18 years or older, and you agree to be recorded.`;

/** A new project: no recording type chosen yet (D-153), the admin picks one. */
export const EMPTY_FIELDS: ProjectSettings = {
  name: "",
  description: "",
  allows_telephony: false,
  allows_face_to_face: false,
  target_telephony_hours_per_day: "0",
  target_face_to_face_hours_per_day: "0",
  phone_visibility_policy: "ADMINS_ONLY",
  consent_policy_version: "1",
  consent_text: SAMPLE_CONSENT_TEXT,
};

const TYPES: readonly { value: RecordingMode; label: string }[] = [
  { value: "FACE_TO_FACE", label: "Face-to-face" },
  { value: "TELEPHONY", label: "Phone call" },
];
const HOURS_KEY = {
  FACE_TO_FACE: "target_face_to_face_hours_per_day",
  TELEPHONY: "target_telephony_hours_per_day",
} as const;
const CHOOSE_ONE_TYPE = "Choose one recording type: face-to-face or phone call.";
const CHOOSE_CONSENT = "Choose how participants give consent.";
/** Under a setting the project keeps from when it was made (D-173). */
export const TYPE_FIXED =
  "Chosen when the project was made. It cannot change: for the other type, make another project.";

/** What the form sends: the settings, and on a new project how participants give consent. */
export type ProjectFormFields = ProjectSettings & { consent_mode?: ConsentMode };

export function ProjectForm({
  initial,
  creating = false,
  submitLabel,
  busy,
  disabled = false,
  readOnlyNote = "Read only. Only a project administrator can change these settings.",
  guardUnsaved = false,
  saveOnBar = false,
  notices,
  onSubmit,
}: {
  initial: ProjectSettings;
  /** The new-project page: the recording type and the consent way are chosen here, once. */
  creating?: boolean;
  submitLabel: string;
  busy: boolean;
  disabled?: boolean;
  /** Said above the fields when they are read only. */
  readOnlyNote?: string;
  /** Ask before the page is left with edits not saved yet. */
  guardUnsaved?: boolean;
  /** Settings that are saved: the button on the section's title bar (D-158). */
  saveOnBar?: boolean;
  /** What a save said, under the title bar where the Save button is. */
  notices?: ReactNode;
  onSubmit: (fields: ProjectFormFields) => void;
}) {
  const [f, setF] = useState<ProjectSettings>(initial);
  // A project made before D-153 may allow both: nothing is chosen until the admin picks one.
  const [mode, setMode] = useState<RecordingMode | null>(() => onlyMode(initial));
  const [consent, setConsent] = useState<ConsentMode | null>(null);
  const [missing, setMissing] = useState(false);
  const both = initial.allows_telephony && initial.allows_face_to_face;
  // Chosen once (D-173): a saved project's one type is shown, not offered.
  const typeFixed = !creating && !both && mode !== null;
  const titleId = useId();
  const typeHint = useId();
  const typeError = useId();
  const consentHint = useId();
  const consentError = useId();
  const set = <K extends keyof ProjectSettings>(key: K, value: ProjectSettings[K]) =>
    setF({ ...f, [key]: value });
  const dirty = !disabled && (mode !== onlyMode(initial) || !sameValue(f, initial));

  function submit(event: FormEvent) {
    event.preventDefault();
    if (mode === null || (creating && consent === null)) {
      setMissing(true);
      return;
    }
    // The one type, and a daily target only for it (the server refuses one for the other).
    const other = HOURS_KEY[mode === "TELEPHONY" ? "FACE_TO_FACE" : "TELEPHONY"];
    onSubmit({
      ...f,
      allows_face_to_face: mode === "FACE_TO_FACE",
      allows_telephony: mode === "TELEPHONY",
      [other]: Number(f[other]) > 0 ? "0" : f[other],
      ...(creating && consent !== null ? { consent_mode: consent } : {}),
    });
  }

  const save = (
    <Button type="submit" {...(saveOnBar ? { icon: "check" as const } : {})} busy={busy}>
      {submitLabel}
    </Button>
  );
  return (
    <form onSubmit={submit} noValidate className="card" aria-labelledby={titleId}>
      <div className="card__head">
        <h2 id={titleId}>Project details</h2>
        {saveOnBar && !disabled ? save : null}
      </div>
      {notices}
      {disabled ? <p className="notice notice--info readonly-note">{readOnlyNote}</p> : null}
      <fieldset disabled={disabled} className="plain-fieldset">
        <TextField
          label="Name"
          required
          value={f.name}
          onChange={(e) => set("name", e.target.value)}
        />
        <div className="field">
          <label htmlFor="project-description" className="field__label">
            Description
          </label>
          <GrowBox
            id="project-description"
            rows={3}
            value={f.description}
            onChange={(e) => set("description", e.target.value)}
          />
        </div>
        {both ? (
          <p className="notice notice--info">
            {disabled
              ? "This project allows both types: it was made before a project recorded one type."
              : "This project allows both types. Choose one: from now on a project records one type. Once saved, it cannot change."}
          </p>
        ) : null}
        {typeFixed ? (
          <div className="field">
            <p className="field__label">Recording type</p>
            <p id={typeHint} className="field__hint">
              {TYPES.find((t) => t.value === mode)?.label}. {TYPE_FIXED}
            </p>
          </div>
        ) : (
          <fieldset
            className="field"
            aria-describedby={missing && mode === null ? `${typeHint} ${typeError}` : typeHint}
          >
            <legend className="field__label">
              Recording type <span aria-hidden="true">*</span>
            </legend>
            {TYPES.map((t) => (
              <label key={t.value} className="checkbox">
                <input
                  type="radio"
                  name="recording_type"
                  value={t.value}
                  checked={mode === t.value}
                  aria-invalid={missing && mode === null ? true : undefined}
                  onChange={() => setMode(t.value)}
                />
                {t.label}
              </label>
            ))}
            <p id={typeHint} className="field__hint">
              A project records one type, and it cannot change once saved. For the other, make
              another project.
            </p>
            {missing && mode === null ? (
              <p id={typeError} className="field__error">
                {CHOOSE_ONE_TYPE}
              </p>
            ) : null}
          </fieldset>
        )}
        {mode !== null ? (
          <TextField
            label={`${mode === "TELEPHONY" ? "Phone call" : "Face-to-face"} target (hours per day)`}
            type="number"
            min={0}
            step="0.5"
            value={f[HOURS_KEY[mode]]}
            onChange={(e) => set(HOURS_KEY[mode], e.target.value)}
          />
        ) : null}
        <Select
          label="Who may see participant phone numbers"
          value={f.phone_visibility_policy}
          onChange={(e) =>
            set(
              "phone_visibility_policy",
              e.target.value as ProjectSettings["phone_visibility_policy"],
            )
          }
          options={[
            { value: "ADMINS_ONLY", label: "Project admins only" },
            { value: "ASSIGNED_MODERATOR", label: "Project admins and the assigned moderator" },
          ]}
        />
        {creating ? (
          <fieldset
            className="field"
            aria-describedby={
              missing && consent === null ? `${consentHint} ${consentError}` : consentHint
            }
          >
            <legend className="field__label">
              How participants give consent <span aria-hidden="true">*</span>
            </legend>
            {CONSENT_MODES.map((m) => (
              <label key={m.value} className="checkbox">
                <input
                  type="radio"
                  name="consent_mode"
                  value={m.value}
                  checked={consent === m.value}
                  aria-invalid={missing && consent === null ? true : undefined}
                  onChange={() => setConsent(m.value)}
                />
                {m.label}
              </label>
            ))}
            <p id={consentHint} className="field__hint">
              {consent ? `${CONSENT_HINTS[consent]} ` : ""}It cannot change once the project is
              made.
            </p>
            {missing && consent === null ? (
              <p id={consentError} className="field__error">
                {CHOOSE_CONSENT}
              </p>
            ) : null}
          </fieldset>
        ) : null}
        <TextField
          label="Consent policy version"
          required
          value={f.consent_policy_version}
          onChange={(e) => set("consent_policy_version", e.target.value)}
        />
        <div className="field">
          <label htmlFor="consent-text" className="field__label">
            Consent form text
          </label>
          <p id="consent-text-hint" className="field__hint">
            Participants read and answer this on their personal page. Change the version above when
            you change the text.
          </p>
          <GrowBox
            id="consent-text"
            rows={8}
            maxLength={20000}
            aria-describedby="consent-text-hint"
            value={f.consent_text}
            onChange={(e) => set("consent_text", e.target.value)}
          />
        </div>
        {disabled || saveOnBar ? null : save}
      </fieldset>
      {/* Last, so the title bar stays the section's first part (D-158). */}
      {guardUnsaved ? <UnsavedChangesGuard dirty={dirty && !busy} /> : null}
    </form>
  );
}
