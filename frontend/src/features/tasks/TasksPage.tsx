// Tasks the user can see: all in their projects for task managers, only their own otherwise
// (TASK-005, TASK-011). The same list sits on a project's Tasks tab, fixed to that project (D-117)
// and, for a project that records one type, to that type (D-153). The filters live in the address
// (?status=AUDIO_QC&project=...), so a link from the dashboard opens the list already filtered and
// the browser's Back button keeps them. People who assign tasks also see who holds each task and
// its two people (UXW-05). D-158: the filters are a framed bar of their own with Clear filters.
import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";

import { listAllProjects, type ProjectSummary } from "../../api/projects";
import { listTasks, tasksExportPath, transitionTask, type TaskListItem } from "../../api/work";
import { useAuth } from "../../auth/AuthContext";
import { DataTable } from "../../components/DataTable";
import { ExportButtons } from "../../components/ExportButtons";
import { Button } from "../../components/form/Button";
import { Select } from "../../components/form/Select";
import { TextField } from "../../components/form/TextField";
import { Icon } from "../../components/Icon";
import { ErrorNotice, SuccessNotice } from "../../components/Notice";
import { PageHeader } from "../../components/PageHeader";
import { Pagination } from "../../components/Pagination";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { StatusBadge } from "../../components/StatusBadge";
import { useAction } from "../../hooks/useAction";
import { useDebounced } from "../../hooks/useDebounced";
import { toApiError, useResource } from "../../hooks/useResource";
import { day } from "../../lib/format";
import { labelFor, MODE_LABELS, PRIORITY_LABELS, TASK_STATUS_LABELS } from "../../lib/labels";
import { PageActions, PageLead } from "../projects/ProjectDetailPage";
import type { RecordingMode } from "../projects/recordingType";
import "./tasks.css";

const PAGE_SIZE = 25;

/** Both people of a task by code ("P000196 · P000197"). */
const pairOf = (t: TaskListItem) =>
  t.participant_a_code && t.participant_b_code
    ? `${t.participant_a_code} · ${t.participant_b_code}`
    : "-";

/** A row's project: its code in monospace (D-159) with its name beside it (D-217). */
function ProjectCell({ project }: { project: ProjectSummary | undefined }) {
  if (!project) return <td className="mono">-</td>;
  return (
    <td className="tasks-table__project">
      <span className="mono">{project.code}</span>
      {project.name ? <span className="muted"> · {project.name}</span> : null}
    </td>
  );
}

export function TasksPage({
  fixedProjectId,
  fixedMode = null,
}: {
  fixedProjectId?: string;
  /** The project's one recording type (D-153): no type to filter by, and the type's column only
   * for a task of another type (made before the project kept to one). */
  fixedMode?: RecordingMode | null;
} = {}) {
  const { can } = useAuth();
  const inProject = fixedProjectId !== undefined;
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const mode = fixedMode ? "" : (params.get("mode") ?? "");
  const projectId = fixedProjectId ?? params.get("project") ?? "";
  const page = Number(params.get("page") ?? "1") || 1;
  /** Change filters in the address; any change of filter starts again at page 1. */
  const setFilter = (patch: Record<string, string>) =>
    setParams(
      (now) => {
        const next = new URLSearchParams(now);
        for (const [key, value] of Object.entries(patch)) {
          if (value) next.set(key, value);
          else next.delete(key);
        }
        if (!("page" in patch)) next.delete("page");
        return next;
      },
      { replace: true },
    );
  const [typed, setTyped] = useState(params.get("search") ?? "");
  const search = params.get("search") ?? "";
  // The address keeps the search once typing pauses (O7).
  const settled = useDebounced(typed.trim());
  useEffect(() => {
    if (settled !== search) setFilter({ search: settled });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled]);
  // The address changed from elsewhere (a participant's Sessions link, Back): the box follows it.
  // Set while rendering, as React advises for state that follows a value.
  const [followed, setFollowed] = useState(search);
  if (search !== followed) {
    setFollowed(search);
    if (search !== settled) setTyped(search);
  }
  // Any filter chosen (not the project a project's own Tasks tab is fixed to): Clear filters
  // takes them all off and starts again at page 1 (D-158, as on the other pages).
  const narrowed = Boolean(typed.trim() || search || status || mode || (!inProject && projectId));
  const clearFilters = () => {
    setTyped("");
    setFilter({ search: "", status: "", mode: "", ...(inProject ? {} : { project: "" }) });
  };
  // Every project the person can see, past the first 100 too (PERF-09): the filter and the
  // project of each row, each its code with its name beside it (D-217, the client asked).
  const projects = useResource(
    () =>
      inProject
        ? Promise.resolve({ items: [], total: 0, page: 1, page_size: 100 })
        : listAllProjects(),
    [inProject],
  );
  const tasks = useResource(
    () =>
      listTasks({
        project_id: projectId,
        status,
        mode,
        search: search || undefined,
        page,
        page_size: PAGE_SIZE,
      }),
    [projectId, status, mode, search, page],
  );
  const projectOf = new Map(
    projects.state.status === "loaded" ? projects.state.data.items.map((p) => [p.id, p]) : [],
  );
  // Many tasks at once (D-093): approve the ones waiting for the SQC check, each through the
  // single-task checks. The recordings' files are per project, on the project's Export tab
  // (D-094); the list itself is a file again (D-216, the owner's request): ExportButtons below.
  // The SQC approves several checked recordings at once (D-178; the admins did before).
  const canSelect = can("sqc.review");
  // The selection belongs to the list it was made in: another filter or page starts empty.
  const listKey = JSON.stringify([projectId, status, mode, search, page]);
  const [selection, setSelection] = useState<{ key: string; ids: string[] }>({ key: "", ids: [] });
  const selected = selection.key === listKey ? selection.ids : [];
  const setSelected = (ids: string[]) => setSelection({ key: listKey, ids });
  // A message handed over by the page before (for example "Task T000012 deleted.").
  const handed = (useLocation().state as { message?: string } | null)?.message ?? null;
  const { busy, error, message, run } = useAction(tasks.reload, handed);
  const rows: TaskListItem[] = tasks.state.status === "loaded" ? tasks.state.data.items : [];
  // Who holds each task and which two people it records: for people who assign tasks (a
  // moderator's list holds only their own tasks).
  const showsPeople = can("tasks.assign");
  const showsMode = !fixedMode || rows.some((t) => t.recording_mode !== fixedMode);
  const chosen = rows.filter((t) => selected.includes(t.id));
  const waiting = chosen.filter((t) => t.status === "SQC_REVIEW");
  const toggle = (id: string) =>
    setSelected(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  const approveSelected = () =>
    run(async () => {
      let done = 0;
      const failed: string[] = [];
      for (const t of waiting) {
        try {
          await transitionTask(t.id, "APPROVED", "", "");
          done += 1;
        } catch (err) {
          failed.push(`${t.task_code}: ${toApiError(err).message}`);
        }
      }
      const skipped = chosen.length - waiting.length;
      setSelected([]);
      return (
        `${done} approved.` +
        (skipped ? ` ${skipped} skipped: not waiting for the SQC check.` : "") +
        (failed.length ? ` Not approved: ${failed.join("; ")}.` : "")
      );
    }, "approve");

  // The list under its filters as a file, every page and all its details (D-216): for the
  // people who assign tasks. A download of its own, so the list does not load again.
  const exporting = useAction();
  const exportButtons = can("tasks.assign") ? (
    <ExportButtons
      path={(format) =>
        tasksExportPath(
          { project_id: projectId, status, mode, search: search || undefined },
          format,
        )
      }
      busy={exporting.busy}
      run={exporting.run}
    />
  ) : null;
  // A moderator makes tasks from the people they added, for themself (D-174).
  const newTask =
    can("tasks.assign") || can("tasks.create_own") ? (
      <Link
        className="button button--primary"
        to={inProject ? `/tasks/new?project=${projectId}` : "/tasks/new"}
      >
        <Icon name="plus" size={16} weight="bold" />
        New task
      </Link>
    ) : null;
  // The main button last (D-159).
  const actions =
    exportButtons || newTask ? (
      <>
        {exportButtons}
        {newTask}
      </>
    ) : null;

  return (
    <section aria-labelledby={inProject ? undefined : "tasks-title"} className="stack">
      {inProject ? (
        // D-158: on the project's title row, as on the Tasks page: the count under the title, New
        // task on the right.
        <>
          {tasks.state.status === "loaded" ? (
            <PageLead>
              {tasks.state.data.total === 1
                ? "1 task in this project"
                : `${tasks.state.data.total} tasks in this project`}
            </PageLead>
          ) : null}
          {actions ? <PageActions>{actions}</PageActions> : null}
        </>
      ) : (
        // D-159: New task in the title row's actions, so on a phone it fills its row as every
        // page's buttons do (and as on the project's Tasks tab).
        <PageHeader
          id="tasks-title"
          title="Tasks"
          lead="Recording tasks and the step each one is at."
          actions={actions}
        />
      )}
      {/* D-158: the page's filters, a framed bar of their own, as on every other page. */}
      <div className="filters" role="group" aria-label="Filters">
        <TextField
          label="Task or participant code"
          type="search"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
        />
        {inProject ? null : (
          <Select
            label="Project"
            value={projectId}
            onChange={(e) => setFilter({ project: e.target.value })}
            options={[
              { value: "", label: "All projects" },
              ...(projects.state.status === "loaded"
                ? projects.state.data.items.map((p) => ({
                    value: p.id,
                    label: `${p.code} · ${p.name}`,
                  }))
                : []),
            ]}
          />
        )}
        <Select
          label="Status"
          value={status}
          onChange={(e) => setFilter({ status: e.target.value })}
          options={[
            { value: "", label: "All" },
            ...Object.entries(TASK_STATUS_LABELS).map(([value, label]) => ({ value, label })),
          ]}
        />
        {fixedMode ? null : (
          <Select
            label="Recording type"
            value={mode}
            onChange={(e) => setFilter({ mode: e.target.value })}
            options={[
              { value: "", label: "All" },
              ...Object.entries(MODE_LABELS).map(([value, label]) => ({ value, label })),
            ]}
          />
        )}
        {narrowed ? (
          <Button variant="secondary" icon="filterX" onClick={clearFilters}>
            Clear filters
          </Button>
        ) : null}
      </div>
      {canSelect && selected.length > 0 ? (
        <div className="card bulkbar" role="group" aria-label="Actions for selected tasks">
          <strong>{selected.length} selected</strong>
          <Button
            icon="verified"
            busy={busy === "approve"}
            disabled={waiting.length === 0 || busy !== null}
            onClick={() => void approveSelected()}
          >
            Approve selected ({waiting.length})
          </Button>
          <Button
            variant="secondary"
            icon="close"
            disabled={busy !== null}
            onClick={() => setSelected([])}
          >
            Clear selection
          </Button>
        </div>
      ) : null}
      <SuccessNotice message={message} />
      <ErrorNotice error={error ?? exporting.error} />
      {tasks.state.status === "loading" ? <LoadingState label="Loading tasks" /> : null}
      {tasks.state.status === "failed" ? (
        <ErrorState error={tasks.state.error} onRetry={tasks.reload} />
      ) : null}
      {tasks.state.status === "loaded" && tasks.state.data.items.length === 0 ? (
        <EmptyState
          title="No tasks"
          message="Nothing matches, or nothing is assigned to you yet."
        />
      ) : null}
      {tasks.state.status === "loaded" && tasks.state.data.items.length > 0 ? (
        <>
          <DataTable className="tasks-table">
            <thead>
              <tr>
                {canSelect ? (
                  <th scope="col">
                    <input
                      type="checkbox"
                      aria-label="Select every task on this page"
                      checked={rows.length > 0 && chosen.length === rows.length}
                      onChange={(e) => setSelected(e.target.checked ? rows.map((t) => t.id) : [])}
                    />
                  </th>
                ) : null}
                <th scope="col">Task</th>
                {inProject ? null : <th scope="col">Project</th>}
                {showsPeople ? <th scope="col">Participants</th> : null}
                {showsMode ? <th scope="col">Recording type</th> : null}
                <th scope="col">Status</th>
                {showsPeople ? <th scope="col">Moderator</th> : null}
                <th scope="col">Priority</th>
                <th scope="col">Due</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id}>
                  {canSelect ? (
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Select ${t.task_code}`}
                        checked={selected.includes(t.id)}
                        onChange={() => toggle(t.id)}
                      />
                    </td>
                  ) : null}
                  <td>
                    <Link className="code" to={`/tasks/${t.id}`}>
                      {t.task_code}
                    </Link>
                  </td>
                  {inProject ? null : <ProjectCell project={projectOf.get(t.project_id)} />}
                  {showsPeople ? <td className="tasks-table__pair">{pairOf(t)}</td> : null}
                  {showsMode ? (
                    <td>
                      <span className="cell-icon">
                        <Icon name={t.recording_mode === "TELEPHONY" ? "phone" : "mic"} size={15} />
                        {labelFor(MODE_LABELS, t.recording_mode)}
                      </span>
                    </td>
                  ) : null}
                  <td>
                    <StatusBadge status={t.status} label={labelFor(TASK_STATUS_LABELS, t.status)} />
                  </td>
                  {showsPeople ? (
                    <td className="tasks-table__who">
                      {t.moderator_name ?? <span className="muted">Not assigned</span>}
                    </td>
                  ) : null}
                  <td>
                    <span className={`priority priority--${t.priority.toLowerCase()}`}>
                      {labelFor(PRIORITY_LABELS, t.priority)}
                    </span>
                  </td>
                  <td>{t.due_at ? day(t.due_at) : "-"}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={page}
            pageSize={PAGE_SIZE}
            total={tasks.state.data.total}
            onPage={(n) => setFilter({ page: String(n) })}
          />
        </>
      ) : null}
    </section>
  );
}
