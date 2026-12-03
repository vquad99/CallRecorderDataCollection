// Projects the user can see (PROJ-001, PROJ-012). The search, the status and the page live in the
// address (?search=...&status=ACTIVE&page=2), so opening a project and coming back with the
// browser's Back button keeps them (FEA-07), as on the Tasks page. Archived projects are left out
// of the list; a small archive icon opens them in a view of their own, ?archived=1 (D-172).
import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";

import { listProjects } from "../../api/projects";
import { useAuth } from "../../auth/AuthContext";
import { DataTable } from "../../components/DataTable";
import { Button, IconButton } from "../../components/form/Button";
import { Select } from "../../components/form/Select";
import { TextField } from "../../components/form/TextField";
import { Icon } from "../../components/Icon";
import { SuccessNotice } from "../../components/Notice";
import { PageHeader } from "../../components/PageHeader";
import { Pagination } from "../../components/Pagination";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { StatusBadge } from "../../components/StatusBadge";
import { useDebounced } from "../../hooks/useDebounced";
import { useResource } from "../../hooks/useResource";
import { labelFor, MODE_LABELS, PROJECT_STATUS_LABELS } from "../../lib/labels";

const PAGE_SIZE = 25;

/** The address of one view of the list, keeping what is searched. */
const listAddress = (archived: boolean, search: string) => {
  const next = new URLSearchParams();
  if (archived) next.set("archived", "1");
  if (search) next.set("search", search);
  const query = next.toString();
  return query ? `/projects?${query}` : "/projects";
};

export function ProjectsPage() {
  const { can } = useAuth();
  // Set by New project after a save (D-084); kept while the list is filtered.
  const handed = (useLocation().state as { created?: string } | null)?.created ?? null;
  const [created] = useState(handed);
  const [params, setParams] = useSearchParams();
  const search = params.get("search") ?? "";
  // An old address with ?status=ARCHIVED opens the archived view too.
  const archived = params.get("archived") === "1" || params.get("status") === "ARCHIVED";
  const status = archived ? "" : (params.get("status") ?? "");
  const page = Math.max(1, Math.trunc(Number(params.get("page") ?? "1")) || 1);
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
  const [typed, setTyped] = useState(search);
  // The address keeps the search once typing pauses (O7).
  const settled = useDebounced(typed.trim());
  useEffect(() => {
    if (settled !== search) setFilter({ search: settled });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled]);
  const { state, reload } = useResource(
    () =>
      listProjects({
        search: search || undefined,
        status: archived ? "ARCHIVED" : status || undefined,
        hide_archived: archived || status ? undefined : "true",
        page,
        page_size: PAGE_SIZE,
      }),
    [search, status, archived, page],
  );
  const filtered = search !== "" || status !== "";
  const clearFilters = () => {
    setTyped("");
    setFilter({ search: "", status: "" });
  };
  const statusOptions = Object.entries(PROJECT_STATUS_LABELS)
    .filter(([value]) => value !== "ARCHIVED")
    .map(([value, label]) => ({ value, label }));

  return (
    <section aria-labelledby="projects-title" className="stack">
      {/* New project in the page's buttons, so on a phone it is a full row as on every page (D-159).
          Beside it, small, the way to the archived projects and back (D-172). */}
      <PageHeader
        id="projects-title"
        title={archived ? "Archived projects" : "Projects"}
        lead={
          archived
            ? "Closed projects, read only. Open one to reopen it."
            : "Your projects and their status. Open one to manage it."
        }
        actions={
          archived ? (
            <Link className="button button--secondary" to={listAddress(false, search)}>
              <Icon name="previous" size={16} />
              Back to projects
            </Link>
          ) : (
            <>
              <IconButton icon="archive" label="Archived projects" to={listAddress(true, search)} />
              {can("projects.create") ? (
                <Link className="button button--primary" to="/projects/new">
                  <Icon name="plus" size={16} weight="bold" />
                  New project
                </Link>
              ) : null}
            </>
          )
        }
      />
      <SuccessNotice message={created} />
      {/* The filters in a framed bar of their own, Clear filters last, as on every list (D-158). */}
      <div className="filters" role="group" aria-label="Filters">
        <TextField
          label="Search"
          type="search"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
        />
        {archived ? null : (
          <Select
            label="Status"
            value={status}
            onChange={(e) => setFilter({ status: e.target.value })}
            options={[{ value: "", label: "All" }, ...statusOptions]}
          />
        )}
        {filtered || typed !== "" ? (
          <Button variant="secondary" icon="filterX" onClick={clearFilters}>
            Clear filters
          </Button>
        ) : null}
      </div>
      {state.status === "loading" ? <LoadingState label="Loading projects" /> : null}
      {state.status === "failed" ? <ErrorState error={state.error} onRetry={reload} /> : null}
      {state.status === "loaded" && state.data.items.length === 0 ? (
        filtered ? (
          <EmptyState
            title="No projects match"
            message={archived ? "Try another search." : "Try another search or status."}
          />
        ) : archived ? (
          <EmptyState
            title="No archived projects"
            message="A project you archive shows here, out of the main list."
          />
        ) : can("projects.create") ? (
          <EmptyState
            title="No projects yet"
            message="Create the first one with New project; it starts as a draft."
          />
        ) : (
          <EmptyState title="No projects" message="You are not a member of any project yet." />
        )
      ) : null}
      {state.status === "loaded" && state.data.items.length > 0 ? (
        <>
          <DataTable>
            <thead>
              <tr>
                <th scope="col">Code</th>
                <th scope="col">Name</th>
                <th scope="col">Status</th>
                <th scope="col">Recording type</th>
              </tr>
            </thead>
            <tbody>
              {state.data.items.map((p) => (
                <tr key={p.id}>
                  <td className="mono">
                    <Link to={`/projects/${p.id}`}>{p.code}</Link>
                  </td>
                  <td>{p.name}</td>
                  <td>
                    <StatusBadge
                      status={p.status}
                      label={labelFor(PROJECT_STATUS_LABELS, p.status)}
                    />
                  </td>
                  <td>
                    {[
                      p.allows_telephony ? MODE_LABELS.TELEPHONY : "",
                      p.allows_face_to_face ? MODE_LABELS.FACE_TO_FACE : "",
                    ]
                      .filter(Boolean)
                      .join(", ") || "-"}
                  </td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={page}
            pageSize={PAGE_SIZE}
            total={state.data.total}
            onPage={(n) => setFilter({ page: n > 1 ? String(n) : "" })}
          />
        </>
      ) : null}
    </section>
  );
}
