// A participant's uploaded documents (D-144): the signed consent form for this project and the
// address proof, each with View (a short-lived link, opened in a new tab) and Upload or Replace,
// and the earlier versions with who uploaded them and when. Shown in its own window from a
// participant's row and in the participant's details; the task page uses the pieces for the
// signed consent forms of its two participants.
import { useId, useState } from "react";

import { ApiError } from "../../api/client";
import type { ConsentMode } from "../../api/projects";
import * as work from "../../api/work";
import { DataTable } from "../../components/DataTable";
import { IconButton } from "../../components/form/Button";
import { Icon } from "../../components/Icon";
import { ErrorNotice, SuccessNotice } from "../../components/Notice";
import { ErrorState, LoadingState } from "../../components/StateViews";
import { StatusBadge } from "../../components/StatusBadge";
import { useAction } from "../../hooks/useAction";
import { useResource } from "../../hooks/useResource";
import { when } from "../../lib/format";
import { joinPages, MAX_PAGES } from "./pages";

export const DOCUMENT_WORDS: Record<work.DocumentKind, string> = {
  CONSENT_FORM: "Signed consent form",
  ADDRESS_PROOF: "Address proof",
};

/** A non-breaking space: a size's unit never wraps onto a line of its own ("240 KB"). */
const NBSP = String.fromCharCode(0xa0);
const sizeText = (bytes: number) =>
  bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))}${NBSP}KB`
    : `${(bytes / 1024 / 1024).toFixed(1)}${NBSP}MB`;

/** "Uploaded 21 Nov 2026, 10:30 by Ada · 240 KB" */
export const uploadedText = (d: work.ParticipantDocument) =>
  `Uploaded ${when(d.uploaded_at)} by ${d.uploaded_by ?? "someone"} · ${sizeText(d.size_bytes)}`;

/** Fetches a short-lived link and opens the file in a new tab; says how long the link works. */
export async function openDocument(
  projectId: string,
  participantId: string,
  doc: work.ParticipantDocument,
): Promise<string> {
  const link = await work.documentLink(projectId, participantId, doc.id);
  const a = document.createElement("a");
  a.href = link.url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.click();
  const minutes = Math.max(1, Math.round(link.expires_in / 60));
  return `${doc.file_name} opened in a new tab. The link works for ${minutes} minutes.`;
}

const isPdf = (f: File) => f.type === "application/pdf" || /\.pdf$/i.test(f.name);
const isPhoto = (f: File) => /^image\/(jpeg|png)$/.test(f.type) || /\.(jpe?g|png)$/i.test(f.name);
const invalid = (message: string) => new ApiError({ status: 422, code: "INVALID_FILE", message });

/** The pages of a paper (D-196, D-200): how many it has, and how many must be there (a consent
 * form: all of them; an address proof: the project's, the rest optional). */
export interface PaperPages {
  pages: number;
  required: number;
}

/** The one file sent for a document (D-196): a chosen PDF or photo as it is, several photos
 * joined into one PDF, a page each. A consent form of `pages` pages (more than one) is a PDF:
 * one PDF with every page, or a photo of each page (the server refuses a single photo too). An
 * address proof (D-200) takes one photo while only one page is required, and at most a photo of
 * each of its pages. Without `paper`, any number of photos is joined. */
export async function documentFile(
  kind: work.DocumentKind,
  files: readonly File[],
  paper?: PaperPages,
): Promise<File> {
  const [first] = files;
  if (!first) throw invalid("Choose a file.");
  const needed = paper ? (kind === "CONSENT_FORM" ? paper.pages : paper.required) : 1;
  if (files.length === 1 && (isPdf(first) || needed <= 1)) return first;
  if (files.some(isPdf)) throw invalid("Choose one PDF, or photos only.");
  if (paper && kind === "CONSENT_FORM" && paper.pages > 1 && files.length !== paper.pages)
    throw invalid(
      `The signed consent form has ${paper.pages} pages: choose a photo of each page (${paper.pages} photos), or one PDF with every page.`,
    );
  if (paper && kind === "ADDRESS_PROOF" && (files.length < needed || files.length > paper.pages))
    throw invalid(
      needed > 1
        ? `The address proof needs ${needed} pages: choose a photo of each page (${needed} to ${paper.pages} photos), or one PDF with every page.`
        : `The address proof has at most ${paper.pages} pages: choose at most ${paper.pages} photos, or one PDF.`,
    );
  if (files.length > MAX_PAGES) throw invalid(`At most ${MAX_PAGES} photos at once.`);
  if (!files.every(isPhoto)) throw invalid("Choose PDF, JPEG or PNG files.");
  try {
    return await joinPages(
      files,
      kind === "CONSENT_FORM" ? "consent-form.pdf" : "address-proof.pdf",
    );
  } catch {
    throw invalid("The photos could not be joined into one PDF. Choose them again.");
  }
}

/** Checks the chosen file or photos here first (type, size; photos of several pages are joined
 * into one PDF, D-196), then uploads it; a problem becomes the error shown. */
export async function sendDocument(
  projectId: string,
  participantId: string,
  kind: work.DocumentKind,
  chosen: File | readonly File[],
  paper?: PaperPages,
): Promise<work.ParticipantDocument> {
  const file = await documentFile(kind, chosen instanceof File ? [chosen] : chosen, paper);
  const problem = work.documentProblem(file);
  if (problem) throw invalid(problem);
  return work.uploadDocument(projectId, participantId, kind, file);
}

/** A button that picks a file (or several photos, one per page, D-196) and uploads it at once.
 * `compact`: the icon only (a table row's action, D-141), the words shown on hover and read by
 * screen readers. */
export function UploadButton({
  label,
  busy,
  disabled = false,
  compact = false,
  onFiles,
}: {
  /** The words, e.g. "Upload signed consent form" or "Replace address proof". */
  label: string;
  busy: boolean;
  disabled?: boolean;
  compact?: boolean;
  onFiles: (files: File[]) => void;
}) {
  const off = disabled || busy ? " is-disabled" : "";
  return (
    <label
      className={compact ? `icon-button upload-icon${off}` : `button button--secondary${off}`}
      title={compact ? label : undefined}
    >
      {busy ? (
        <span className="spinner" aria-hidden="true" />
      ) : (
        <Icon name="upload" size={compact ? 18 : 16} />
      )}
      {compact ? <span className="sr-only">{label}</span> : label}
      <input
        type="file"
        accept={work.DOCUMENT_ACCEPT}
        className="sr-only"
        multiple
        disabled={disabled || busy}
        onChange={(e) => {
          const files = [...(e.target.files ?? [])];
          e.target.value = "";
          if (files.length) onFiles(files);
        }}
      />
    </label>
  );
}

/** A file box for a form (the scan goes up once the form is saved), with its own checks. With
 * `kind`, several photos may be chosen: they are joined into one PDF, a page each (D-196). */
export function FileField({
  label,
  hint,
  required = false,
  file,
  kind,
  onChange,
}: {
  label: string;
  hint: string;
  required?: boolean;
  file: File | null;
  kind?: work.DocumentKind;
  onChange: (file: File | null) => void;
}) {
  const id = useId();
  const [joinProblem, setJoinProblem] = useState("");
  const problem = joinProblem || work.documentProblem(file);
  return (
    <div className={`field${problem ? " field--invalid" : ""}`}>
      <label htmlFor={id} className="field__label">
        {label}
        {required ? <span aria-hidden="true"> *</span> : null}
      </label>
      <p id={`${id}-hint`} className="field__hint">
        {hint}
      </p>
      <input
        id={id}
        type="file"
        className="field__input"
        accept={work.DOCUMENT_ACCEPT}
        // Checked by the form itself (its button waits for the file), not by the browser.
        aria-required={required || undefined}
        aria-invalid={problem ? true : undefined}
        aria-describedby={`${id}-hint${problem ? ` ${id}-error` : ""}`}
        multiple={kind !== undefined}
        onChange={(e) => {
          const files = [...(e.target.files ?? [])];
          setJoinProblem("");
          if (!kind || files.length <= 1) {
            onChange(files[0] ?? null);
            return;
          }
          void documentFile(kind, files).then(onChange, (err: unknown) => {
            onChange(null);
            setJoinProblem(err instanceof ApiError ? err.message : "Choose the photos again.");
          });
        }}
      />
      {problem ? (
        <p id={`${id}-error`} className="field__error">
          {problem}
        </p>
      ) : null}
    </div>
  );
}

/** "Consent form missing" (projects that take signed forms) and "Address proof missing", for a
 * participant's row; nothing for people who do not manage participants. */
export function DocumentBadges({
  p,
  mode,
  consent = true,
}: {
  p: work.Participant;
  mode: ConsentMode | undefined;
  /** False where the row's consent chip already says the form is missing. */
  consent?: boolean;
}) {
  return (
    <>
      {consent && mode === "UPLOAD" && p.has_consent_form === false ? (
        <StatusBadge tone="warning" label="Consent form missing" />
      ) : null}
      {p.has_address_proof === false ? (
        <span title="Optional now, needed before delivery.">
          <StatusBadge tone="neutral" label="Address proof missing" />
        </span>
      ) : null}
    </>
  );
}

/** A file under its kind's name: its name on one line (cut short, the whole name on hover), and
 * under it when, by whom and how big; an earlier version also when it was replaced (D-158). */
function FileLines({ doc }: { doc: work.ParticipantDocument }) {
  return (
    <>
      <div className="docs__name" title={doc.file_name}>
        {doc.file_name}
      </div>
      <div className="docs__when">{uploadedText(doc)}</div>
      {doc.replaced_at ? (
        <div className="docs__when">
          Replaced {when(doc.replaced_at)} by {doc.replaced_by ?? "someone"}
        </div>
      ) : null}
    </>
  );
}

/** One kind of document as a table row (D-152): its name and state, the file under them with when
 * and by whom it was uploaded, and View and Upload or Replace as icons. Two columns (D-158), so
 * the file has room on a phone too and no name breaks a word to a line. */
function Slot({
  kind,
  doc,
  canUpload,
  missing,
  note,
  held = null,
  busy,
  onView,
  onFiles,
}: {
  kind: work.DocumentKind;
  doc: work.ParticipantDocument | null;
  canUpload: boolean;
  /** Show "… missing" when there is none. */
  missing: boolean;
  note: string;
  /** Why there is no Upload or Replace now (D-201). */
  held?: string | null;
  busy: string | null;
  onView: (doc: work.ParticipantDocument) => void;
  onFiles: (files: File[]) => void;
}) {
  const words = DOCUMENT_WORDS[kind];
  return (
    <tr>
      <th scope="row">
        <div className="docs__kind">
          <span className="docs__words">
            <Icon name="fileText" size={16} />
            {words}
          </span>
          {doc ? (
            <StatusBadge tone="success" label="Uploaded" />
          ) : missing ? (
            <StatusBadge
              tone={kind === "CONSENT_FORM" ? "warning" : "neutral"}
              label={kind === "CONSENT_FORM" ? "Consent form missing" : "Address proof missing"}
            />
          ) : null}
        </div>
        {doc ? <FileLines doc={doc} /> : <div className="docs__note">{note}</div>}
        {held ? <div className="docs__note">{held}</div> : null}
      </th>
      <td className="docs__actions">
        {doc ? (
          <IconButton
            icon="eye"
            label={`View ${doc.file_name}`}
            busy={busy === `view-${doc.id}`}
            disabled={busy !== null}
            onClick={() => onView(doc)}
          />
        ) : null}
        {canUpload ? (
          <UploadButton
            compact
            label={`${doc ? "Replace" : "Upload"} ${words.toLowerCase()}`}
            busy={busy === `upload-${kind}`}
            disabled={busy !== null}
            onFiles={onFiles}
          />
        ) : null}
      </td>
    </tr>
  );
}

/** Why the signed form cannot be uploaded or replaced now (D-201): these tasks with the person are
 * with QC, by code, and `others` the caller may not see (another moderator's, D-202). */
function heldByQc(codes: string[], others: number, replace: boolean): string | null {
  const names = [...codes];
  if (others === 1) names.push("another task with this person");
  if (others > 1) names.push(`${String(others)} other tasks with this person`);
  if (names.length === 0) return null;
  const last = names.pop() ?? "";
  const which = names.length > 0 ? `${names.join(", ")} and ${last}` : last;
  const verb = codes.length + others === 1 ? "is" : "are";
  return `${which.charAt(0).toUpperCase()}${which.slice(1)} ${verb} with QC: you can ${
    replace ? "replace" : "upload"
  } this form once QC decides, or when QC sends it back as Consent form to fix.`;
}

/** Everything uploaded for one participant in one project, with View and Upload or Replace.
 * `problem` is shown first (an upload that failed while adding them). */
export function DocumentsPanel({
  projectId,
  participantId,
  problem = null,
  onChanged,
}: {
  projectId: string;
  participantId: string;
  problem?: string | null;
  /** After an upload (for example to load the list behind again). */
  onChanged?: () => void;
}) {
  const { state, reload, replace } = useResource(
    () => work.participantDocuments(projectId, participantId),
    [projectId, participantId],
  );
  const [shownProblem, setShownProblem] = useState(problem);
  const { busy, error, message, run } = useAction();
  if (state.status === "loading") return <LoadingState label="Loading documents" />;
  if (state.status === "failed") return <ErrorState error={state.error} onRetry={reload} />;
  const d = state.data;
  const view = (doc: work.ParticipantDocument) =>
    void run(() => openDocument(projectId, participantId, doc), `view-${doc.id}`);
  const upload = (kind: work.DocumentKind) => (files: File[]) =>
    void run(async () => {
      // Each kind's pages in this project (D-196, D-200).
      const paper =
        kind === "CONSENT_FORM"
          ? { pages: d.consent_form_pages, required: d.consent_form_pages }
          : { pages: d.address_proof_pages, required: d.address_proof_pages_required };
      await sendDocument(projectId, participantId, kind, files, paper);
      setShownProblem(null);
      // The table is read again in place, without a loading screen in between.
      void work.participantDocuments(projectId, participantId).then(replace, reload);
      onChanged?.();
      return `${DOCUMENT_WORDS[kind]} uploaded.`;
    }, `upload-${kind}`);
  const uploadMode = d.consent_mode === "UPLOAD";
  return (
    <div className="stack docs">
      {shownProblem ? (
        <p className="notice notice--error" role="alert">
          {shownProblem}
        </p>
      ) : null}
      <ErrorNotice error={error} />
      <SuccessNotice message={message} />
      {/* No frame of its own in a window: it runs to the window's edges (D-158). */}
      <DataTable bleed className="docs-table" label="Documents">
        <thead>
          <tr>
            <th scope="col">Document</th>
            <th scope="col">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <Slot
            kind="CONSENT_FORM"
            doc={d.consent_form}
            canUpload={d.may_upload_consent_form}
            missing={uploadMode}
            note={
              uploadMode
                ? "Not uploaded yet. A task needs it, unless they agreed online."
                : "This project takes consent online: the participant agrees on their personal page."
            }
            held={heldByQc(
              d.consent_form_held_by_qc,
              d.consent_form_held_by_other_tasks,
              d.consent_form !== null,
            )}
            busy={busy}
            onView={view}
            onFiles={upload("CONSENT_FORM")}
          />
          {d.may_view_address_proof ? (
            <Slot
              kind="ADDRESS_PROOF"
              doc={d.address_proof}
              canUpload={d.may_upload_address_proof}
              missing
              note="Not uploaded yet: optional now, needed before delivery. One for the person, in every project."
              busy={busy}
              onView={view}
              onFiles={upload("ADDRESS_PROOF")}
            />
          ) : null}
        </tbody>
      </DataTable>
      <p className="muted docs__hint">
        PDF, JPEG or PNG, at most {work.MAX_DOCUMENT_MB} MB. A new upload replaces the current one;
        earlier ones stay below.
      </p>
      {d.earlier.length > 0 ? (
        <section aria-label="Earlier versions" className="docs__earlier">
          <h4 className="subhead">Earlier versions</h4>
          <DataTable bleed className="docs-table docs-table--earlier" label="Earlier versions">
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {d.earlier.map((e) => (
                <tr key={e.id}>
                  <th scope="row">
                    <div className="docs__kind">
                      <span className="docs__words">{DOCUMENT_WORDS[e.kind]}</span>
                    </div>
                    <FileLines doc={e} />
                  </th>
                  <td className="docs__actions">
                    <IconButton
                      icon="eye"
                      label={`View ${e.file_name}`}
                      busy={busy === `view-${e.id}`}
                      disabled={busy !== null}
                      onClick={() => view(e)}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        </section>
      ) : null}
    </div>
  );
}
