// Adding, editing and looking at one participant, the same on the Participants page and on a
// project's Participants tab: the form, the consent history, the details and the documents open in
// a window next to the row that was clicked (D-104, D-144).
import { useId, useState, type ReactNode } from "react";

import type { ApiError } from "../../api/client";
import { listMembers, type ConsentMode, type Language } from "../../api/projects";
import * as work from "../../api/work";
import { Button } from "../../components/form/Button";
import { Select } from "../../components/form/Select";
import { TextField } from "../../components/form/TextField";
import { Modal } from "../../components/Modal";
import { ErrorNotice } from "../../components/Notice";
import { ErrorState, LoadingState } from "../../components/StateViews";
import { StatusBadge } from "../../components/StatusBadge";
import { useAction } from "../../hooks/useAction";
import { toApiError, useResource } from "../../hooks/useResource";
import { when } from "../../lib/format";
import { CONSENT_METHOD_LABELS, consentAnswer, labelFor } from "../../lib/labels";
import {
  AGE_LIMITS,
  ageProblem,
  EDUCATION_LABELS,
  EDUCATION_MEDIUM_LABELS,
  EMPTY_SPEAKER_DETAILS,
  GENDER_LABELS,
  INDIAN_STATES,
  missingSpeakerDetails,
  NO_PROJECT_RULES,
  pincodeProblem,
  speakerDetailsOf,
  type SpeakerKey,
  type SpeakerRules,
} from "../../lib/speakers";
import {
  COUNTRY_CODES,
  languageOptions,
  OTHER_CODE,
  phoneHint,
  phoneProblem,
  splitPhone,
} from "../projects/choices";
import { DOCUMENT_WORDS, DocumentsPanel, FileField, sendDocument } from "./Documents";
import { ParticipantDetails } from "./ParticipantDetails";
import "./participants.css";

export const EMPTY_PARTICIPANT: work.ParticipantFields = {
  display_label: "",
  phone: null,
  email: "",
  language_code: "",
  dialect: "",
  district: "",
  notes: "",
  ...EMPTY_SPEAKER_DETAILS,
  account_holder: "",
  account_number: "",
  ifsc: "",
  upi_id: "",
};

/** Shown once a participant is added: the server says what happened to their consent form. */
export const addedText = (p: work.AddedParticipant, where = "") =>
  `${p.participant_code} added${where}. ${p.consent_email}`;

/** The scans chosen on the Add participant form, uploaded once the person is added (D-144). */
export interface AddFiles {
  consentForm: File | null;
  addressProof: File | null;
}
const NO_FILES: AddFiles = { consentForm: null, addressProof: null };

/** The form's starting values for an existing participant. A masked phone or a hidden email is
 * not sent back, so the stored one is kept. */
export const fieldsOf = (p: work.Participant): work.ParticipantFields => ({
  display_label: p.display_label ?? "",
  phone: p.phone_masked ? null : p.phone,
  language_code: p.language_code,
  dialect: p.dialect,
  district: p.district ?? "",
  notes: p.notes ?? "",
  email: p.email ?? (p.has_email ? undefined : ""),
  ...speakerDetailsOf(p),
  ...paymentFieldsOf(p),
});

/** The bank details and UPI ID to start from (D-176): the saved ones when this user sees them
 * whole; none sent (kept) when they are saved and not shown whole, the UPI ID included (D-187). */
const paymentFieldsOf = (p: work.Participant): Partial<work.ParticipantFields> => {
  const pay = p.payment;
  if (pay && !pay.masked && !pay.upi_masked) {
    const { account_holder, account_number, ifsc, upi_id } = pay;
    return { account_holder, account_number, ifsc, upi_id };
  }
  return p.has_payment_details
    ? {}
    : { account_holder: "", account_number: "", ifsc: "", upi_id: "" };
};

const PAYMENT_KEYS = ["account_holder", "account_number", "ifsc", "upi_id"] as const;
type PaymentKey = (typeof PAYMENT_KEYS)[number];
/** No bank details or UPI ID in these fields (or none shown). */
const noPayment = (f: work.ParticipantFields) => PAYMENT_KEYS.every((k) => !(f[k] ?? "").trim());
// As the server checks them (participants/payment.py): four letters, a zero and six letters or
// digits; a handle, an @ and the bank.
const IFSC = /^[A-Z]{4}0[A-Z0-9]{6}$/;
const UPI = /^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9.-]{1,63}$/;

/** What is wrong with the bank details and UPI ID as typed (D-176): the holder name, account
 * number and IFSC code go together. The server checks again. */
export function paymentProblems(f: work.ParticipantFields): Partial<Record<PaymentKey, string>> {
  const holder = (f.account_holder ?? "").trim();
  const number = (f.account_number ?? "").replace(/[\s-]/g, "");
  const ifsc = (f.ifsc ?? "").trim().toUpperCase();
  const upi = (f.upi_id ?? "").trim();
  const problems: Partial<Record<PaymentKey, string>> = {};
  if (holder || number || ifsc) {
    if (!holder) problems.account_holder = "Needed with the account number and IFSC code.";
    if (!/^\d{9,18}$/.test(number))
      problems.account_number = number ? "9 to 18 digits." : "Needed with the holder name.";
    if (!IFSC.test(ifsc))
      problems.ifsc = ifsc ? "11 characters, like SBIN0001234." : "Needed with the account number.";
  }
  if (upi && !UPI.test(upi)) problems.upi_id = "Like name@bank.";
  return problems;
}

/** Bank details or a UPI ID typed (or kept, when saved and not shown). */
const hasPayment = (f: work.ParticipantFields) =>
  (f.account_number === undefined && f.upi_id === undefined) ||
  Boolean((f.account_number ?? "").trim() || (f.upi_id ?? "").trim());

/** Bank details and UPI ID (D-176), to pay the person. Saved ones this user may not see whole are
 * not shown and stay as they are. */
function PaymentFields({
  f,
  setF,
  required,
}: {
  f: work.ParticipantFields;
  setF: (next: work.ParticipantFields) => void;
  required: boolean;
}) {
  if (f.account_number === undefined && f.upi_id === undefined) return null;
  const problems = paymentProblems(f);
  const field = (key: PaymentKey, label: string, max: number, numeric = false) => (
    <TextField
      label={label}
      maxLength={max}
      autoComplete="off"
      {...(numeric ? { inputMode: "numeric" as const } : {})}
      {...(problems[key] ? { error: problems[key] } : {})}
      value={f[key] ?? ""}
      onChange={(e) => setF({ ...f, [key]: e.target.value })}
    />
  );
  return (
    <fieldset className="field speaker-details">
      <legend className="field__label">Payment details</legend>
      <p className="field__hint">
        {required
          ? "Bank details or a UPI ID is needed, to pay them."
          : "Bank details, a UPI ID or both, to pay them."}{" "}
        Only this project&apos;s admins and the moderator who added them see them in full.
      </p>
      <div className="form-grid">
        {field("account_holder", "Account holder name", 100)}
        {field("account_number", "Account number", 24, true)}
        {field("ifsc", "IFSC code", 11)}
        {field("upi_id", "UPI ID", 100)}
      </div>
    </fieldset>
  );
}

type Place = "current" | "native" | "recording";
/** The speaker details typed as text or chosen from a list (all but the age). */
type SpeakerText = Exclude<keyof work.SpeakerDetails, "age"> | "district";

/** The age as typed is wrong for the project: a new age only. An age kept as it was may have been
 * saved in another project; the server does not check it again, a task does (D-145). */
const ageError = (f: work.ParticipantFields, initialAge: number | null, rules: SpeakerRules) =>
  f.age === initialAge ? undefined : ageProblem(f.age, rules);

/** Speaker details (D-143), short fields side by side: someone new needs those the project asks
 * for (D-145, marked *); someone saved before may be saved without them, and the form says which
 * are still missing. */
function SpeakerFields({
  f,
  setF,
  isNew,
  rules,
  initialAge,
}: {
  f: work.ParticipantFields;
  setF: (next: work.ParticipantFields) => void;
  isNew: boolean;
  rules: SpeakerRules;
  initialAge: number | null;
}) {
  const missing = missingSpeakerDetails(f, rules.required);
  const need = (key: SpeakerKey) => isNew && rules.required.includes(key);
  // The native district is the participant's district: a string, never null.
  const set = (key: SpeakerText, value: string) =>
    setF({ ...f, [key]: key === "district" || value ? value : null });
  const choices = (labels: Record<string, string>) => [
    { value: "", label: "Choose" },
    ...Object.entries(labels).map(([value, label]) => ({ value, label })),
  ];
  const pick = (key: SpeakerText, label: string, options: { value: string; label: string }[]) => (
    <Select
      label={label}
      required={need(key)}
      value={f[key] ?? ""}
      onChange={(e) => set(key, e.target.value)}
      options={options}
    />
  );
  const type = (key: SpeakerText, label: string, max = 100, hint = "") => (
    <TextField
      label={label}
      required={need(key)}
      maxLength={max}
      {...(hint ? { hint } : {})}
      value={f[key] ?? ""}
      onChange={(e) => set(key, e.target.value)}
    />
  );
  const place = (where: Place, title: string, note: string) => {
    const pin = `${where}_pincode` as const;
    const problem = pincodeProblem(f[pin]);
    return (
      <>
        <p className="field__hint">{note}</p>
        <div className="form-grid">
          {pick(`${where}_state`, `${title} state`, [
            { value: "", label: "Choose a state" },
            ...INDIAN_STATES.map((s) => ({ value: s, label: s })),
          ])}
          {type(where === "native" ? "district" : `${where}_district`, `${title} district`)}
          <TextField
            label={`${title} PIN code`}
            required={need(pin)}
            inputMode="numeric"
            maxLength={6}
            value={f[pin] ?? ""}
            {...(problem ? { error: problem } : {})}
            onChange={(e) => set(pin, e.target.value.replace(/\D/g, ""))}
          />
        </div>
      </>
    );
  };
  const agePrompt = ageError(f, initialAge, rules);
  const ages = `${rules.minAge} to ${rules.maxAge}`;
  const ageHint = ageProblem(f.age, rules)
    ? `Outside this project's speaker ages (${ages}): they cannot be put on a task here.`
    : `Speakers aged ${ages}.`;
  return (
    <fieldset className="field speaker-details">
      <legend className="field__label">Speaker details</legend>
      {isNew ? (
        <p className="field__hint">
          {rules.required.length > 0
            ? "Those marked * are needed to add them: a task is made only for people who have them."
            : "None are needed in this project: fill in what you know."}
        </p>
      ) : missing.length > 0 ? (
        <p className="notice notice--info" role="status">
          Missing: {missing.join(", ")}. A task is made only for people who have the speaker details
          this project needs.
        </p>
      ) : null}
      <div className="form-grid">
        <TextField
          label="Age"
          type="number"
          required={need("age")}
          min={AGE_LIMITS.min}
          max={AGE_LIMITS.max}
          step={1}
          {...(agePrompt ? { error: agePrompt } : { hint: ageHint })}
          value={f.age ?? ""}
          onChange={(e) => setF({ ...f, age: e.target.value ? Number(e.target.value) : null })}
        />
        {pick("gender", "Gender", choices(GENDER_LABELS))}
      </div>
      {place("current", "Current", "Where they live now.")}
      {place("native", "Native", "Where they were born.")}
      {type("native_language", "Native language", 50, "For example Konkani.")}
      <div className="form-grid">
        {pick("education", "Education", choices(EDUCATION_LABELS))}
        {pick("education_medium", "Medium of education", choices(EDUCATION_MEDIUM_LABELS))}
      </div>
      {place("recording", "Recording", "Where the recording takes place.")}
    </fieldset>
  );
}

export function ParticipantForm({
  initial,
  languages,
  submitLabel,
  onSubmit,
  busy,
  error,
  isNew = false,
  consentMode,
  rules = NO_PROJECT_RULES,
  paymentRequired = false,
}: {
  initial: work.ParticipantFields;
  languages: readonly Language[]; // the project's languages; empty means any
  submitLabel: string;
  onSubmit: (f: work.ParticipantFields, files: AddFiles) => void;
  busy: boolean;
  error: ApiError | null;
  /** A new participant needs the speaker details the project asks for (D-143, D-145). */
  isNew?: boolean;
  /** Adding someone: the project's way of consent. Upload asks for the signed form (D-144). */
  consentMode?: ConsentMode | undefined;
  /** The project's speaker ages and needed details (D-145); without a project, any age and
   * nothing needed. The server checks again. */
  rules?: SpeakerRules;
  /** The project needs bank details or a UPI ID for each person (D-176). */
  paymentRequired?: boolean;
}) {
  const [f, setF] = useState(initial);
  const [files, setFiles] = useState<AddFiles>(NO_FILES);
  const waitsId = useId();
  const scans = isNew && consentMode !== undefined;
  const needsForm = scans && consentMode === "UPLOAD";
  const [phone, setPhone] = useState(() => splitPhone(initial.phone));
  const typedPhone = phone.digits ? `${phone.cc}${phone.digits}` : null;
  // A saved number left as it is goes back as it is, unchecked: the file import keeps any
  // international number (D-083), and the rest of the person can still be edited.
  const phoneKept = Boolean(initial.phone) && typedPhone === initial.phone;
  const phoneError = (!phoneKept && phoneProblem(phone.cc, phone.digits)) || undefined;
  // A wrong speaker detail stops the form; a missing one only for someone new, and only one the
  // project needs (D-143, D-145).
  const speakerWrong =
    Boolean(ageError(f, initial.age, rules)) ||
    [f.current_pincode, f.native_pincode, f.recording_pincode].some((pin) => pincodeProblem(pin));
  // What the button waits for, said next to it rather than left to the asterisks (UXW-09).
  const missing = [
    f.display_label.trim() ? null : "Name or label",
    initial.email !== undefined && !f.email?.trim() ? "Email address" : null,
    f.language_code.trim() ? null : "Language",
    ...(isNew ? missingSpeakerDetails(f, rules.required) : []),
    paymentRequired && !hasPayment(f) ? "Bank details or UPI ID" : null,
  ].filter((name): name is string => name !== null);
  const wrong =
    Boolean(phoneError) ||
    speakerWrong ||
    Object.keys(paymentProblems(f)).length > 0 ||
    Boolean(work.documentProblem(files.consentForm)) ||
    Boolean(work.documentProblem(files.addressProof));
  const waits =
    missing.length > 0
      ? `Still to fill: ${missing.join(", ")}.`
      : wrong
        ? "Correct the fields marked in red."
        : null;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (waits !== null) return;
        // Nothing typed where nothing was saved: the bank details are not sent (D-176).
        const { account_holder, account_number, ifsc, upi_id, ...rest } = f;
        const payment = { account_holder, account_number, ifsc, upi_id };
        const sent = noPayment(f) && noPayment(initial) ? rest : { ...rest, ...payment };
        onSubmit(
          { ...sent, phone: phoneKept ? initial.phone : typedPhone, email: f.email?.trim() },
          files,
        );
      }}
    >
      <TextField
        label="Name or label"
        required
        value={f.display_label}
        onChange={(e) => setF({ ...f, display_label: e.target.value })}
      />
      <div className="form-grid phone-fields">
        <Select
          label="Country code"
          value={phone.cc}
          onChange={(e) => setPhone({ ...phone, cc: e.target.value })}
          options={COUNTRY_CODES.map((c) => ({
            value: c.code,
            label: c.code === OTHER_CODE ? c.name : `${c.code} ${c.name}`,
          }))}
        />
        <TextField
          label="Phone number"
          hint={phoneHint(phone.cc)}
          inputMode="tel"
          autoComplete={phone.cc === OTHER_CODE ? "tel" : "tel-national"}
          // Room for a number pasted with spaces; the digits are checked, never cut.
          maxLength={20}
          value={phone.digits}
          {...(phoneError ? { error: phoneError } : {})}
          onChange={(e) => {
            const raw = e.target.value;
            // A whole number pasted with its "+" brings its country code with it.
            setPhone(
              raw.trim().startsWith("+")
                ? splitPhone(raw)
                : { ...phone, digits: raw.replace(/\D/g, "") },
            );
          }}
        />
      </div>
      {/* Every participant needs an email: the consent form is sent there (D-128). A saved email
          this user may not see stays as it is when the box is left empty. */}
      <TextField
        label="Email address"
        type="email"
        required={initial.email !== undefined}
        hint={
          initial.email === undefined
            ? "Saved and hidden from you. Leave empty to keep it."
            : "The consent form is sent to this address."
        }
        value={f.email ?? ""}
        onChange={(e) => setF({ ...f, email: e.target.value })}
      />
      <Select
        label="Language"
        required
        value={f.language_code}
        onChange={(e) => setF({ ...f, language_code: e.target.value })}
        options={languageOptions(languages, initial.language_code)}
      />
      <TextField
        label="Dialect"
        value={f.dialect}
        onChange={(e) => setF({ ...f, dialect: e.target.value })}
      />
      <TextField
        label="Internal notes"
        value={f.notes}
        onChange={(e) => setF({ ...f, notes: e.target.value })}
      />
      <SpeakerFields f={f} setF={setF} isNew={isNew} rules={rules} initialAge={initial.age} />
      <PaymentFields f={f} setF={setF} required={paymentRequired} />
      {scans ? (
        <fieldset className="field">
          <legend className="field__label">Documents</legend>
          <p className="field__hint">
            PDF, JPEG or PNG, at most {work.MAX_DOCUMENT_MB} MB each. They are uploaded as soon as
            the participant is added.
          </p>
          <div className="form-grid">
            {needsForm ? (
              <FileField
                label="Signed consent form (scan, optional)"
                hint="Their consent in this project: no consent form is emailed. One PDF with every page, or a photo of each page (choose them together). Without it, the moderator photographs it when the session starts."
                file={files.consentForm}
                kind="CONSENT_FORM"
                onChange={(file) => setFiles({ ...files, consentForm: file })}
              />
            ) : null}
            <FileField
              label="Address proof (optional now, needed before delivery)"
              hint="One for the person, in every project. One PDF, or a photo of each page (choose them together)."
              file={files.addressProof}
              kind="ADDRESS_PROOF"
              onChange={(file) => setFiles({ ...files, addressProof: file })}
            />
          </div>
        </fieldset>
      ) : null}
      <ErrorNotice error={error} />
      {/* The main button at the form's foot, on the left (D-158), what it waits for beside it. */}
      <div className="form-foot">
        <Button
          type="submit"
          busy={busy}
          disabled={waits !== null}
          aria-describedby={waits ? waitsId : undefined}
        >
          {submitLabel}
        </Button>
        {/* Not a live region: the Edit form's "Missing:" notice is the form's status. */}
        {waits ? (
          <p id={waitsId} className="form-waits">
            {waits}
          </p>
        ) : null}
      </div>
    </form>
  );
}

/** Where the link an answer came in on was emailed, masked ("ka•••@example.org"), as the server
 * notes it (SECB-02); nothing on answers from before. */
const emailedTo = (note: string) => /\(link emailed to ([^()]+)\)\s*$/.exec(note)?.[1];

/** Every consent answer of this participant, newest first; older ones may have been noted by a
 * moderator (before D-129). */
export function ConsentList({
  projectId,
  participantId,
}: {
  projectId: string;
  participantId: string;
}) {
  const { state, reload } = useResource(
    () => work.consentHistory(projectId, participantId),
    [projectId, participantId],
  );
  if (state.status === "loading") return <LoadingState label="Loading consent" />;
  if (state.status === "failed") return <ErrorState error={state.error} onRetry={reload} />;
  if (state.data.length === 0) return <p className="muted">No consent recorded yet.</p>;
  return (
    <ul className="list">
      {state.data.map((c) => {
        const answer = consentAnswer(c.status);
        const sentTo = emailedTo(c.note);
        return (
          <li key={c.id}>
            <StatusBadge tone={answer.tone} label={answer.label} />{" "}
            {labelFor(CONSENT_METHOD_LABELS, c.method)}
            <div className="muted">
              {when(c.created_at)} · form version {c.policy_version}
              {c.captured_by === null ? " · answered by the participant" : ""}
              {c.captured_by === null && sentTo ? ` (link emailed to ${sentTo})` : ""}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

type Opened =
  | { kind: "add" }
  | { kind: "edit" | "history" | "details" | "moderator"; participant: work.Participant }
  /** `problem`: an upload that failed while adding them (D-144). */
  | { kind: "documents"; participant: work.Participant; problem?: string };

/** Uploads the scans chosen on the Add form for someone just added: what was uploaded, and what
 * could not be (with the server's reason). */
async function uploadChosen(projectId: string, participantId: string, files: AddFiles) {
  const done: string[] = [];
  const failed: string[] = [];
  const chosen: [work.DocumentKind, File | null][] = [
    ["CONSENT_FORM", files.consentForm],
    ["ADDRESS_PROOF", files.addressProof],
  ];
  for (const [kind, file] of chosen) {
    if (!file) continue;
    try {
      await sendDocument(projectId, participantId, kind, file);
      done.push(`${DOCUMENT_WORDS[kind]} uploaded.`);
    } catch (err) {
      failed.push(`${DOCUMENT_WORDS[kind]}: ${toApiError(err).message}`);
    }
  }
  return { done, failed };
}

/** The Add or Edit window, with a busy state and an error of its own: each opening starts clean,
 * never showing what went wrong in the window before (FEW-09). */
function ParticipantFormWindow({
  projectId,
  editing,
  languages,
  consentMode,
  scans,
  rules,
  paymentRequired,
  onSaved,
  close,
  open,
}: {
  projectId: string;
  /** The person edited; null to add someone. */
  editing: work.Participant | null;
  languages: readonly Language[];
  consentMode: ConsentMode | undefined;
  /** Adding someone takes their scans too (people who manage participants). */
  scans: boolean;
  rules: SpeakerRules;
  paymentRequired: boolean;
  onSaved: (message: string) => void;
  close: () => void;
  /** Opens another window in its place (their documents, after an upload failed). */
  open: (next: Opened) => void;
}) {
  const { busy, error, run } = useAction();
  const add = async (fields: work.ParticipantFields, files: AddFiles) => {
    const added = await work.createParticipant(projectId, fields);
    const { done, failed } = await uploadChosen(projectId, added.id, files);
    // In a project that takes signed forms the server's word is about emails; the uploads say
    // more.
    const told = consentMode === "UPLOAD" && done.length > 0 ? "" : ` ${added.consent_email}`;
    // D-177: where the project asks, an admin approves a moderator's person before a task.
    const waits = added.waiting_approval ? " An admin approves them before a task." : "";
    onSaved(`${added.participant_code} added.${told}${done.map((d) => ` ${d}`).join("")}${waits}`);
    if (failed.length === 0) return close();
    // The person stays added; their documents window says what failed, to upload it again.
    open({
      kind: "documents",
      participant: added,
      problem: `${added.participant_code} was added, but this could not be uploaded: ${failed.join(" ")} Upload it here.`,
    });
  };
  return (
    <Modal
      title={editing ? `Edit ${editing.participant_code}` : "Add participant"}
      onClose={close}
      wide
    >
      <ParticipantForm
        initial={editing ? fieldsOf(editing) : EMPTY_PARTICIPANT}
        languages={languages}
        isNew={!editing}
        consentMode={scans ? consentMode : undefined}
        rules={rules}
        paymentRequired={paymentRequired}
        submitLabel={editing ? "Save changes" : "Add participant"}
        busy={busy !== null}
        error={error}
        onSubmit={(fields, files) =>
          void run(async () => {
            if (!editing) return add(fields, files);
            const saved = await work.correctParticipant(projectId, editing.id, fields);
            close();
            onSaved(`${saved.participant_code} saved.`);
          })
        }
      />
    </Modal>
  );
}

/** An admin gives the person to one of the project's moderators, or back to the admins (D-184):
 * that moderator then sees them as their own and, where allowed, makes tasks with them. */
function ModeratorWindow({
  projectId,
  participant,
  close,
  onSaved,
}: {
  projectId: string;
  participant: work.Participant;
  close: () => void;
  onSaved: (message: string) => void;
}) {
  const members = useResource(() => listMembers(projectId), [projectId]);
  const [chosen, setChosen] = useState(participant.moderator_id ?? "");
  const { busy, error, run } = useAction();
  const moderators =
    members.state.status === "loaded"
      ? members.state.data.filter((m) => m.roles.includes("MODERATOR") && m.status === "ACTIVE")
      : [];
  const code = participant.participant_code;
  return (
    <Modal title={`Moderator of ${code}`} onClose={close} size="medium">
      {members.state.status === "loading" ? <LoadingState label="Loading the team" /> : null}
      {members.state.status === "failed" ? (
        <ErrorState error={members.state.error} onRetry={members.reload} />
      ) : null}
      {members.state.status === "loaded" ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              await work.setParticipantModerator(projectId, participant.id, chosen || null);
              const name = moderators.find((m) => m.user_id === chosen)?.display_name;
              close();
              onSaved(name ? `${code} given to ${name}.` : `${code} is the admins' again.`);
            });
          }}
        >
          <p className="muted">
            The moderator sees this person as their own and, where you let them create tasks (Team
            tab), makes tasks with them. Their open tasks keep their moderators.
          </p>
          <Select
            label="Moderator"
            value={chosen}
            onChange={(e) => setChosen(e.target.value)}
            options={[
              { value: "", label: "None (the admins')" },
              ...moderators.map((m) => ({ value: m.user_id, label: m.display_name })),
            ]}
          />
          {moderators.length === 0 ? (
            <p className="muted">This project has no moderators yet: add them on the Team tab.</p>
          ) : null}
          <ErrorNotice error={error} />
          <div className="actions">
            <Button type="submit" busy={busy !== null}>
              Save
            </Button>
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
          </div>
        </form>
      ) : null}
    </Modal>
  );
}

/** The windows for one project's participants. `open(...)` shows one; render `dialog`. */
export function useParticipantWindows({
  projectId,
  languages,
  consentMode,
  rules = NO_PROJECT_RULES,
  paymentRequired = false,
  manager = true,
  onSaved,
}: {
  projectId: string;
  languages: readonly Language[];
  /** The project's way of consent (D-144): Upload asks for the signed form on Add. */
  consentMode?: ConsentMode | undefined;
  /** The project's speaker ages and needed details (D-145). */
  rules?: SpeakerRules;
  /** The project needs bank details or a UPI ID for each person (D-176). */
  paymentRequired?: boolean;
  /** Manages participants: false for a moderator with their own people (D-174), who adds them
   * without their scans and sees no documents here. */
  manager?: boolean;
  /** After an add, an edit or an upload, with what to tell the person ("P000003 added. Consent
   * form emailed."). */
  onSaved: (message: string) => void;
}) {
  const [opened, setOpened] = useState<Opened | null>(null);
  const close = () => setOpened(null);
  let dialog: ReactNode = null;
  if (opened?.kind === "add" || opened?.kind === "edit") {
    const editing = opened.kind === "edit" ? opened.participant : null;
    dialog = (
      <ParticipantFormWindow
        key={editing ? editing.id : "add"}
        projectId={projectId}
        editing={editing}
        languages={languages}
        consentMode={consentMode}
        scans={manager}
        rules={rules}
        paymentRequired={paymentRequired}
        onSaved={onSaved}
        close={close}
        open={setOpened}
      />
    );
  } else if (opened?.kind === "history") {
    dialog = (
      <Modal title={`Consent history of ${opened.participant.participant_code}`} onClose={close}>
        <ConsentList projectId={projectId} participantId={opened.participant.id} />
      </Modal>
    );
  } else if (opened?.kind === "details") {
    const code = opened.participant.participant_code;
    dialog = (
      <Modal title="Participant details" onClose={close} wide>
        <ParticipantDetails
          projectId={projectId}
          participantId={opened.participant.id}
          consentMode={consentMode}
          required={rules.required}
          documents={manager}
          // An upload in the details reloads the list behind and says so (FEW-13).
          onChanged={() => onSaved(`Documents of ${code} updated.`)}
        />
      </Modal>
    );
  } else if (opened?.kind === "moderator") {
    dialog = (
      <ModeratorWindow
        projectId={projectId}
        participant={opened.participant}
        close={close}
        onSaved={onSaved}
      />
    );
  } else if (opened?.kind === "documents") {
    dialog = (
      <Modal
        title={`Documents of ${opened.participant.participant_code}`}
        onClose={close}
        size="medium"
      >
        <DocumentsPanel
          projectId={projectId}
          participantId={opened.participant.id}
          problem={opened.problem ?? null}
          onChanged={() => onSaved(`Documents of ${opened.participant.participant_code} updated.`)}
        />
      </Modal>
    );
  }
  return { open: setOpened, dialog };
}
