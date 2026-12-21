// A person's work on their page under Users (D-214): the tasks they had a part in and their entries
// in the audit log, the newest first, a page at a time; each as a file too (D-216).
import { useId, useState } from "react";
import { Link } from "react-router";

import * as admin from "../../api/admin";
import { auditExportPath, listAudit } from "../../api/work";
import { DataTable } from "../../components/DataTable";
import { ExportButtons } from "../../components/ExportButtons";
import { ErrorNotice } from "../../components/Notice";
import { Pagination } from "../../components/Pagination";
import { ErrorState, LoadingState } from "../../components/StateViews";
import { StatusBadge } from "../../components/StatusBadge";
import { useAction } from "../../hooks/useAction";
import { useResource } from "../../hooks/useResource";
import { when } from "../../lib/format";
import { labelFor, MODE_LABELS, TASK_STATUS_LABELS } from "../../lib/labels";
import { actionLabel, AuditChange, RECORD_TYPES } from "../audit/AuditPage";

const PAGE_SIZE = 25;

const HELD: Record<string, string> = { MODERATOR: "Moderator", QC_EXECUTIVE: "QC executive" };

/** "Created · Moderator (now) · Changed the status": their part in one task. */
export function partWords(t: Pick<admin.WorkedOn, "parts" | "assigned_now">): string {
  const held = t.parts.filter((p) => p in HELD).map((p) => HELD[p]);
  return [
    ...(t.parts.includes("CREATED") ? ["Created"] : []),
    ...(held.length ? [`${held.join(" and ")} (${t.assigned_now ? "now" : "before"})`] : []),
    ...(t.parts.includes("STATUS_CHANGED") ? ["Changed the status"] : []),
  ].join(" · ");
}

export function UserTasks({ userId }: { userId: string }) {
  const titleId = useId();
  const [page, setPage] = useState(1);
  const { state, reload } = useResource(
    () => admin.userTasks(userId, page, PAGE_SIZE),
    [userId, page],
  );
  const exporting = useAction();
  const any = state.status === "loaded" && state.data.total > 0;
  return (
    <section className="card user-card" aria-labelledby={titleId}>
      <div className="card__head">
        <h2 id={titleId}>Tasks</h2>
        {/* Every task of theirs, with all its details and their part (D-216). */}
        {any ? (
          <div className="actions">
            <ExportButtons
              path={(format) => admin.userTasksExportPath(userId, format)}
              busy={exporting.busy}
              run={exporting.run}
              what="their tasks"
            />
          </div>
        ) : null}
      </div>
      <p className="muted">Every task they created, held or moved on, the latest first.</p>
      <ErrorNotice error={exporting.error} />
      {state.status === "loading" ? <LoadingState label="Loading tasks" /> : null}
      {state.status === "failed" ? <ErrorState error={state.error} onRetry={reload} /> : null}
      {state.status === "loaded" && state.data.items.length === 0 ? (
        <p className="muted">No tasks yet.</p>
      ) : null}
      {state.status === "loaded" && state.data.items.length > 0 ? (
        <>
          <DataTable label="Their tasks">
            <thead>
              <tr>
                <th scope="col">Task</th>
                <th scope="col">Project</th>
                <th scope="col">Their part</th>
                <th scope="col">Status</th>
                <th scope="col">Their last action</th>
              </tr>
            </thead>
            <tbody>
              {state.data.items.map((t) => (
                <tr key={t.task_id}>
                  <td>
                    <Link className="code" to={`/tasks/${t.task_id}`}>
                      {t.task_code}
                    </Link>
                    <div className="muted">{labelFor(MODE_LABELS, t.recording_mode)}</div>
                  </td>
                  <td>
                    {t.project_name}
                    <div className="muted mono">{t.project_code}</div>
                  </td>
                  <td>{partWords(t)}</td>
                  <td>
                    <StatusBadge status={t.status} label={labelFor(TASK_STATUS_LABELS, t.status)} />
                  </td>
                  <td className="nowrap">{when(t.last_at)}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <Pagination
            label="Pages of tasks"
            page={page}
            pageSize={PAGE_SIZE}
            total={state.data.total}
            onPage={setPage}
          />
        </>
      ) : null}
    </section>
  );
}

export function UserActivity({ userId }: { userId: string }) {
  const titleId = useId();
  const [page, setPage] = useState(1);
  const { state, reload } = useResource(
    () => listAudit({ actor_id: userId, page, page_size: PAGE_SIZE }),
    [userId, page],
  );
  const exporting = useAction();
  const any = state.status === "loaded" && state.data.total > 0;
  return (
    <section className="card user-card" aria-labelledby={titleId}>
      <div className="card__head">
        <h2 id={titleId}>Activity</h2>
        {/* All their entries, the latest first (D-216). */}
        {any ? (
          <div className="actions">
            <ExportButtons
              path={(format) => auditExportPath({ actor_id: userId }, format)}
              busy={exporting.busy}
              run={exporting.run}
              what="their activity"
            />
          </div>
        ) : null}
      </div>
      <p className="muted">
        What they did on the platform, the latest first: sign-ins, tasks, recordings, calls,
        participants and checks.
      </p>
      <ErrorNotice error={exporting.error} />
      {state.status === "loading" ? <LoadingState label="Loading activity" /> : null}
      {state.status === "failed" ? <ErrorState error={state.error} onRetry={reload} /> : null}
      {state.status === "loaded" && state.data.items.length === 0 ? (
        <p className="muted">No activity yet.</p>
      ) : null}
      {state.status === "loaded" && state.data.items.length > 0 ? (
        <>
          <DataTable label="Their activity">
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Action</th>
                <th scope="col">About</th>
                <th scope="col">Change</th>
              </tr>
            </thead>
            <tbody>
              {state.data.items.map((e) => (
                <tr key={e.id}>
                  <td className="nowrap">{when(e.created_at)}</td>
                  <td>{actionLabel(e.action)}</td>
                  <td>
                    {e.entity_type === "task" && e.entity_id ? (
                      <Link to={`/tasks/${e.entity_id}`}>Task</Link>
                    ) : (
                      labelFor(RECORD_TYPES, e.entity_type)
                    )}
                  </td>
                  <td>
                    <AuditChange before={e.before} after={e.after} />
                  </td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <Pagination
            label="Pages of activity"
            page={page}
            pageSize={PAGE_SIZE}
            total={state.data.total}
            onPage={setPage}
          />
        </>
      ) : null}
    </section>
  );
}
