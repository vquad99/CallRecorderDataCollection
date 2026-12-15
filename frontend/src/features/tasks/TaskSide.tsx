// The task page's side column (D-152): a compact summary (project, status, recording type,
// priority, moderator, QC), the two participants as one matrix (code, name, consent, signed form,
// device details, speaker details) with uploading and opening the signed forms in its cells, and
// the history with its comment box on top, the newest three entries first with "Show all". On a
// wide screen it sits beside the work and moves with the page (D-157); on a phone it comes after
// the work.
import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import { listMembers } from "../../api/projects";
import * as work from "../../api/work";
import { useAuth } from "../../auth/AuthContext";
import { DataTable } from "../../components/DataTable";
import { Button } from "../../components/form/Button";
import { Select } from "../../components/form/Select";
import { TextField } from "../../components/form/TextField";
import { Icon } from "../../components/Icon";
import { Modal } from "../../components/Modal";
import { ErrorNotice, SuccessNotice } from "../../components/Notice";
import { ErrorState, LoadingState } from "../../components/StateViews";
import { StatusBadge, type Tone } from "../../components/StatusBadge";
import { useAction } from "../../hooks/useAction";
import { useFirstRows } from "../../hooks/useFirstRows";
import { useResource } from "../../hooks/useResource";
import { day, when } from "../../lib/format";
import {
  consentAnswer,
  labelFor,
  MODE_LABELS,
  PRIORITY_LABELS,
  REASON_LABELS,
  TASK_STATUS_LABELS,
} from "../../lib/labels";
import { CameraButton } from "../participants/Camera";
import { openDocument, sendDocument, uploadedText } from "../participants/Documents";
import { ParticipantDetails } from "../participants/ParticipantDetails";
import type { AudioQcResource } from "./AudioQcPanel";
import { deviceState, type DeviceResource } from "./DeviceDetails";
import { Mark } from "./Matrix";
import type { OnTaskChange } from "./TaskDetailPage";

const status = (s: string) => labelFor(TASK_STATUS_LABELS, s);

/** Sending a participant's signed consent form from the task page, and opening one (D-144); the
 * photo of their address proof (D-175). The task is loaded again after each, so its consent and
 * buttons follow at once. */
export function useSignedForms(task: work.TaskDetail, onChange: OnTaskChange) {
  const action = useAction();
  const upload = (p: work.Party) => (file: File) =>
    void action.run(async () => {
      await sendDocument(task.project_id, p.id, "CONSENT_FORM", file);
      onChange(await work.getTask(task.id), `Signed consent form of ${p.participant_code} saved.`);
    }, `upload-${p.id}`);
  // D-175: the photo of the person's address proof, taken on the task page.
  const uploadAddress = (p: work.Party) => (file: File) =>
    void action.run(async () => {
      await sendDocument(task.project_id, p.id, "ADDRESS_PROOF", file);
      onChange(await work.getTask(task.id), `Address proof of ${p.participant_code} saved.`);
    }, `address-${p.id}`);
  const view = (p: work.Party, doc: work.ParticipantDocument) =>
    void action.run(() => openDocument(task.project_id, p.id, doc), `view-${doc.id}`);
  return { ...action, upload, uploadAddress, view };
}

/** A section of the side column: its title over its table or list, no box (D-154). */
function SideCard({
  id,
  title,
  extra,
  children,
}: {
  id: string;
  title: string;
  extra?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="card side-card" aria-labelledby={id}>
      <div className="side-card__head">
        <h2 id={id}>{title}</h2>
        {extra}
      </div>
      {children}
    </section>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="facts__row">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** Change the moderator (with a reason): closed under the summary until it is needed. */
/** Take the task back from its moderator (D-168): it is unassigned again, to be given to someone
 * else. For people who assign tasks, while nothing is recorded yet. */
function TakeBack({ task, onChange }: { task: work.TaskDetail; onChange: OnTaskChange }) {
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();
  return (
    <details className="side-more">
      <summary>Take back from moderator</summary>
      <form
        className="assign-form"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            onChange(await work.unassignModerator(task.id, reason), "Task taken back.");
            setReason("");
          });
        }}
      >
        <p className="field__hint">
          {task.moderator_name ?? "The moderator"} loses this task at once. It becomes unassigned
          and can be given to someone else.
        </p>
        <TextField
          label="Reason for taking it back"
          required
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <ErrorNotice error={error} />
        <Button type="submit" variant="secondary" busy={busy !== null} disabled={!reason.trim()}>
          Take task back
        </Button>
      </form>
    </details>
  );
}

function Reassign({ task, onChange }: { task: work.TaskDetail; onChange: OnTaskChange }) {
  return (
    <details className="side-more">
      <summary>Reassign moderator</summary>
      <Assignment task={task} onChange={onChange} />
    </details>
  );
}

/** Choose the task's moderator; with a reason when one is already assigned. `card`: as the page's
 * work card (a task with nobody assigned yet). */
export function Assignment({
  task,
  onChange,
  card = false,
}: {
  task: work.TaskDetail;
  onChange: OnTaskChange;
  card?: boolean;
}) {
  const members = useResource(() => listMembers(task.project_id), [task.project_id]);
  const [userId, setUserId] = useState("");
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();
  const moderators =
    members.state.status === "loaded"
      ? members.state.data.filter((m) => m.roles.includes("MODERATOR") && m.status === "ACTIVE")
      : [];
  return (
    <form
      className={card ? "card work-card assign-card" : "assign-form"}
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          onChange(await work.assignModerator(task.id, userId, reason), "Moderator assigned.");
          setUserId("");
          setReason("");
        });
      }}
    >
      {card ? <h2>{task.moderator_id ? "Reassign moderator" : "Assign moderator"}</h2> : null}
      <Select
        label="Moderator"
        value={userId}
        onChange={(e) => setUserId(e.target.value)}
        options={[
          { value: "", label: "Choose a moderator" },
          ...moderators
            .filter((m) => m.user_id !== task.moderator_id)
            .map((m) => ({ value: m.user_id, label: `${m.display_name} (${m.email})` })),
        ]}
      />
      {task.moderator_id ? (
        <TextField
          label="Reason for reassigning"
          required
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      ) : null}
      <ErrorNotice error={error} />
      <Button
        type="submit"
        icon="userPlus"
        busy={busy !== null}
        disabled={!userId || (Boolean(task.moderator_id) && !reason.trim())}
      >
        {task.moderator_id ? "Reassign" : "Assign"}
      </Button>
    </form>
  );
}

/** The project the task belongs to (UXW-04): its code, a link to it for people who may open
 * projects, and its name. */
function ProjectFact({ task }: { task: work.TaskDetail }) {
  const { can } = useAuth();
  if (!task.project_code) return null;
  return (
    <Fact label="Project">
      {can("projects.view") ? (
        <Link className="fact-code" to={`/projects/${task.project_id}`}>
          {task.project_code}
        </Link>
      ) : (
        <span className="fact-code">{task.project_code}</span>
      )}
      {task.project_name ? ` · ${task.project_name}` : null}
    </Fact>
  );
}

/** Project, status, recording type, priority, moderator, QC Executive, dates: one line each. */
export function TaskSummary({
  task,
  audio,
  onChange,
}: {
  task: work.TaskDetail;
  audio: AudioQcResource;
  onChange: OnTaskChange;
}) {
  const qcView = audio.state.status === "loaded" ? audio.state.data : null;
  // A task cancelled before it reached QC has nobody to name there.
  const showsQc = qcView !== null && (task.status !== "CANCELLED" || qcView.qc_name !== null);
  return (
    <SideCard id="task-summary-title" title="Summary">
      {/* D-159: its lines run edge to edge, as the participants table's under it. */}
      <dl className="facts bleed">
        <ProjectFact task={task} />
        <Fact label="Status">
          <StatusBadge status={task.status} label={status(task.status)} />
          {task.status === "ON_HOLD" && task.held_from ? (
            <span className="muted"> from {status(task.held_from)}</span>
          ) : null}
        </Fact>
        <Fact label="Recording type">
          <span className="cell-icon">
            <Icon name={task.recording_mode === "TELEPHONY" ? "phone" : "mic"} size={15} />
            <span>{labelFor(MODE_LABELS, task.recording_mode)}</span>
          </span>
        </Fact>
        <Fact label="Priority">
          <span className={`priority priority--${task.priority.toLowerCase()}`}>
            {labelFor(PRIORITY_LABELS, task.priority)}
          </span>
        </Fact>
        <Fact label="Moderator">
          {task.moderator_name ?? <span className="muted">Not assigned</span>}
        </Fact>
        {showsQc ? (
          <Fact label="QC Executive">
            {qcView?.qc_name ?? <span className="muted">Not assigned</span>}
          </Fact>
        ) : null}
        {task.due_at ? <Fact label="Due">{day(task.due_at)}</Fact> : null}
        <Fact label="Created">{day(task.created_at)}</Fact>
        {task.reason_code ? (
          <Fact label="Reason">{labelFor(REASON_LABELS, task.reason_code)}</Fact>
        ) : null}
      </dl>
      {task.can_reassign && task.moderator_id ? <Reassign task={task} onChange={onChange} /> : null}
      {task.can_take_back && task.moderator_id ? (
        <TakeBack task={task} onChange={onChange} />
      ) : null}
    </SideCard>
  );
}

type Sided = readonly ["A" | "B", work.Party];

/** The signed consent form's cell: the file (opens it) or "Missing", and Upload or Replace. A form
 * QC sent back (`fault`: what QC found) is marked with a cross until a new one is uploaded. */
function FormCell({
  party,
  busy,
  fault,
  pages,
  onView,
  onFile,
}: {
  party: work.Party;
  busy: string | null;
  fault: string | null;
  /** The form's pages (D-196): a photo of each, sent as one PDF. */
  pages: number;
  onView: (doc: work.ParticipantDocument) => void;
  onFile: (file: File) => void;
}) {
  const doc = party.consent_form ?? null;
  return (
    <span className={`mx-file${fault === null ? "" : " is-fault"}`}>
      {doc ? (
        <button
          type="button"
          className="mx-file__open"
          title={
            fault === null
              ? `${doc.file_name} · ${uploadedText(doc)}`
              : `${doc.file_name} · QC: ${fault}`
          }
          // The name starts with the words shown, the file's name (WCAG 2.5.3), so speech
          // input can say it (UI audit 2026-12-15).
          aria-label={`${doc.file_name}: view the signed consent form of ${party.participant_code}`}
          disabled={busy !== null}
          onClick={() => onView(doc)}
        >
          {busy === `view-${doc.id}` ? (
            <span className="spinner" aria-hidden="true" />
          ) : (
            <Icon name={fault === null ? "ok" : "failed"} size={16} />
          )}
          <span className="mx-file__name">{doc.file_name}</span>
        </button>
      ) : (
        <Mark ok={false}>Missing</Mark>
      )}
      {/* D-175: on the task page the signed form is photographed, never chosen from files. */}
      {party.can_upload_consent_form ? (
        <CameraButton
          compact
          label={`Photograph ${doc ? "a new" : "the"} consent form of ${party.participant_code}`}
          title={`Signed consent form of ${party.participant_code}`}
          fileName="consent-form.jpg"
          pages={pages}
          busy={busy === `upload-${party.id}`}
          disabled={busy !== null}
          onPhoto={onFile}
        />
      ) : null}
    </span>
  );
}

/** A consent chip's words in this narrow table (D-159): one short word, so every chip fits its
 * column on one line, also when the side column is 300 px wide. The full words are the cell's
 * title and what a screen reader says. */
const SHORT_CONSENT: Readonly<Record<string, string>> = {
  "Form uploaded": "Uploaded",
  "Consent form missing": "Missing",
  "New form needed": "New form",
  "No answer yet": "Not yet",
  "Not agreed yet": "Not yet",
  "Did not agree": "Refused",
  Withdrawn: "Withdrew",
};

function ConsentCell({ label, tone, since }: { label: string; tone: Tone; since: string | null }) {
  const short = SHORT_CONSENT[label];
  const title = since ? `${label} · since ${when(since)}` : short ? label : undefined;
  return (
    <td title={title}>
      {short ? (
        <>
          <span aria-hidden="true">
            <StatusBadge tone={tone} label={short} />
          </span>
          <span className="sr-only">{label}</span>
        </>
      ) : (
        <StatusBadge tone={tone} label={label} />
      )}
    </td>
  );
}

/** Both participants side by side (D-152): a row per fact, a column per person. */
export function ParticipantsMatrix({
  task,
  devices,
  onChange,
}: {
  task: work.TaskDetail;
  devices: DeviceResource;
  onChange: OnTaskChange;
}) {
  const { can } = useAuth();
  const { busy, error, message, upload, view } = useSignedForms(task, onChange);
  const [opened, setOpened] = useState<work.Party | null>(null);
  const people: Sided[] = [
    ["A", task.participant_a],
    ["B", task.participant_b],
  ];
  const forms =
    task.consent_mode === "UPLOAD" &&
    people.some(([, p]) => p.consent_form || p.can_upload_consent_form);
  const asksDevices = Boolean(task.device_fields?.length);
  const manages = can("participants.manage");
  // D-146: whose signed form QC sent back and is not replaced yet, so the matrix agrees with the
  // Consent form to fix card (UXW-03); what QC found, for the form's cell.
  const fix = task.status === "CONSENT_FIX" ? (task.consent_fix ?? null) : null;
  const toFix = (side: "A" | "B") =>
    Boolean(fix?.participants.some((p) => p.side === side && !p.replaced));
  return (
    <SideCard id="task-people-title" title="Participants">
      <DataTable className="matrix people-matrix" label="Both participants">
        <thead>
          <tr>
            <th scope="col">
              <span className="sr-only">Detail</span>
            </th>
            {people.map(([side]) => (
              <th key={side} scope="col" className={`mx-${side.toLowerCase()}`}>
                Participant {side}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Code</th>
            {people.map(([side, p]) => (
              <td key={side}>
                <span className="code-tag">{p.participant_code}</span>
              </td>
            ))}
          </tr>
          <tr>
            <th scope="row">Name</th>
            {people.map(([side, p]) => (
              <td key={side} className="mx-name">
                {p.display_label ?? <span className="muted">Hidden</span>}
              </td>
            ))}
          </tr>
          <tr>
            <th scope="row">Consent</th>
            {people.map(([side, p]) => {
              // SECB-03: in a project switched to Online since, the person agrees online instead.
              const { label, tone } = toFix(side)
                ? ({
                    label: fix?.by_upload === false ? "Not agreed yet" : "New form needed",
                    tone: "warning",
                  } as const)
                : consentAnswer(p.consent_status, task.consent_mode);
              return <ConsentCell key={side} label={label} tone={tone} since={p.consent_at} />;
            })}
          </tr>
          {forms ? (
            <tr>
              <th scope="row">Consent form</th>
              {people.map(([side, p]) => (
                <td key={side}>
                  <FormCell
                    party={p}
                    busy={busy}
                    fault={fix && toFix(side) ? fix.comment : null}
                    pages={task.consent_form_pages ?? 1}
                    onView={(doc) => view(p, doc)}
                    onFile={upload(p)}
                  />
                </td>
              ))}
            </tr>
          ) : null}
          {asksDevices ? (
            <tr>
              <th scope="row">Device details</th>
              {people.map(([side]) => {
                const s = deviceState(task, devices, side);
                return (
                  <td key={side}>
                    {s.ok === null ? (
                      <span className="muted">{s.text}</span>
                    ) : (
                      <Mark ok={s.ok} title={s.title}>
                        {s.text}
                      </Mark>
                    )}
                  </td>
                );
              })}
            </tr>
          ) : null}
          {/* D-182: the project's admins, and the task's moderator while the task is open. */}
          {people.some(([, p]) => p.can_view_details) ? (
            <tr>
              <th scope="row">Speaker details</th>
              {people.map(([side, p]) => (
                <td key={side}>
                  {p.can_view_details ? (
                    <button
                      type="button"
                      className="linkish"
                      aria-label={`View the details of ${p.participant_code}`}
                      onClick={() => setOpened(p)}
                    >
                      <Icon name="eye" size={15} />
                      View
                    </button>
                  ) : (
                    <span className="muted">Hidden</span>
                  )}
                </td>
              ))}
            </tr>
          ) : null}
        </tbody>
      </DataTable>
      <ErrorNotice error={error} />
      <SuccessNotice message={message} />
      {opened ? (
        <Modal title="Participant details" onClose={() => setOpened(null)} wide>
          {/* FEW-13: an upload here loads the task again quietly, so its consent, its consent
              form to fix and this matrix follow at once; the window stays open. */}
          <ParticipantDetails
            projectId={task.project_id}
            participantId={opened.id}
            consentMode={task.consent_mode}
            documents={manages}
            onChanged={() =>
              void work.getTask(task.id).then(
                (t) => onChange(t, `Documents of ${opened.participant_code} updated.`),
                () =>
                  onChange(
                    task,
                    `Documents of ${opened.participant_code} updated. Reload the page to see the task as it is now.`,
                  ),
              )
            }
          />
        </Modal>
      ) : null}
    </SideCard>
  );
}

const ENTRY_KIND: Record<work.TimelineEntry["kind"], string> = {
  status: "Status changed",
  assignment: "Assigned",
  comment: "Comment",
};

/** A history entry in words: "In progress → Recorded" with the reason given, or its text. */
export function entryText(e: work.TimelineEntry): { title: string; detail: string } {
  if (e.kind !== "status" || !e.to_status) return { title: e.text, detail: "" };
  const title = e.from_status
    ? `${status(e.from_status)} → ${status(e.to_status)}`
    : `Created as ${status(e.to_status)}`;
  const detail = [e.reason_code ? labelFor(REASON_LABELS, e.reason_code) : "", e.comment ?? ""]
    .filter(Boolean)
    .join(" · ");
  return { title, detail };
}

/** The newest entries this many at first; "Show all" for the rest. */
const FIRST = 3;

export function Timeline({ taskId, version }: { taskId: string; version: string }) {
  const { state, reload } = useResource(() => work.getTimeline(taskId), [taskId, version]);
  const [text, setText] = useState("");
  const { busy, error, message, run } = useAction(reload);
  const entries = state.status === "loaded" ? [...state.data].reverse() : [];
  // D-159: "Show all (N)" on the bar is the compact button every other section's bar has for the
  // same (useFirstRows), not a text link.
  const { shown, more } = useFirstRows(entries, FIRST);
  return (
    <SideCard id="timeline-title" title="History" extra={more}>
      {/* The box first (UXW-11): in the column's first screen, the newest entries under it. */}
      <form
        className="comment-form"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            await work.addComment(taskId, text);
            setText("");
            return "Comment added.";
          });
        }}
      >
        <TextField label="Add a comment" value={text} onChange={(e) => setText(e.target.value)} />
        <Button
          type="submit"
          variant="secondary"
          icon="comment"
          busy={busy !== null}
          disabled={!text.trim()}
        >
          Add comment
        </Button>
      </form>
      <ErrorNotice error={error} />
      <SuccessNotice message={message} />
      {state.status === "loading" ? <LoadingState /> : null}
      {state.status === "failed" ? <ErrorState error={state.error} onRetry={reload} /> : null}
      {state.status === "loaded" ? (
        <ol className="list timeline timeline--compact">
          {shown.map((e, i) => {
            const { title, detail } = entryText(e);
            return (
              <li key={`${e.at}-${i}`}>
                <div className="timeline__title">{title}</div>
                {detail ? <div className="timeline__detail">{detail}</div> : null}
                {/* D-159: when, who and what each stay on one line; the line breaks only after
                    a dot, never inside "Status changed" or a name. */}
                <span className="muted">
                  <span className="nowrap">{when(e.at)} ·</span>{" "}
                  <span className="nowrap">{e.actor ?? "Platform"} ·</span>{" "}
                  <span className="nowrap">{ENTRY_KIND[e.kind]}</span>
                </span>
              </li>
            );
          })}
        </ol>
      ) : null}
    </SideCard>
  );
}
