import { apiRequest, query, seg, type Page } from "./client";

export interface User {
  id: string;
  email: string;
  display_name: string;
  status: "ACTIVE" | "DISABLED";
  roles: string[];
  mfa_enabled: boolean;
  password_set: boolean;
  last_login_at: string | null;
  created_at: string;
  /** The moderator's phone seat at TxContact; their phone calls go through it (D-101). */
  telephony_agent_id?: string | null;
  /** Whether that seat's password is saved (D-130); never the password itself. */
  telephony_has_password?: boolean;
}

export interface ImportRow {
  line: number;
  email: string;
  display_name: string;
  roles: string[];
  errors: string[];
}

export interface Setting {
  key: string;
  value: number | null;
  min_value: number;
  max_value: number;
  updated_at: string;
}

export const ROLE_LABELS: Record<string, string> = {
  SUPER_ADMIN: "Super Admin",
  PROJECT_ADMIN: "Project Admin",
  MODERATOR: "Moderator",
  QC_EXECUTIVE: "QC Executive",
  CLIENT_VIEWER: "Client Viewer",
  SQC: "SQC",
};
export const ROLE_CODES = Object.keys(ROLE_LABELS);

export const listUsers = (params: Record<string, string | number | undefined>) =>
  apiRequest<Page<User>>(`/api/v1/users${query(params)}`);
export const getUser = (id: string) => apiRequest<User>(`/api/v1/users/${seg(id)}`);

/** A task this person had a part in, on their page (D-214). */
export interface WorkedOn {
  task_id: string;
  task_code: string;
  project_id: string;
  project_code: string;
  project_name: string;
  recording_mode: string;
  status: string;
  /** CREATED, MODERATOR, QC_EXECUTIVE, STATUS_CHANGED, in that order. */
  parts: string[];
  /** Holds it now, as moderator or QC executive. */
  assigned_now: boolean;
  /** The last time they made, took, left or moved it. */
  last_at: string;
}
export const userTasks = (id: string, page: number, pageSize: number) =>
  apiRequest<Page<WorkedOn>>(
    `/api/v1/users/${seg(id)}/tasks${query({ page, page_size: pageSize })}`,
  );
/** Every task of theirs as a file, with all its details and their part (D-216); audited. */
export const userTasksExportPath = (id: string, format: "xlsx" | "csv") =>
  `/api/v1/users/${seg(id)}/tasks/export${query({ format })}`;
export const createUser = (body: { email: string; display_name: string; roles: string[] }) =>
  apiRequest<{ user: User; invite_sent: boolean }>("/api/v1/users", { method: "POST", body });
export const updateUser = (id: string, body: { email?: string; display_name?: string }) =>
  apiRequest<User>(`/api/v1/users/${seg(id)}`, { method: "PATCH", body });
export const setUserStatus = (id: string, active: boolean) =>
  apiRequest<User>(`/api/v1/users/${seg(id)}/${active ? "enable" : "disable"}`, { method: "POST" });
export const setUserRoles = (id: string, roles: string[]) =>
  apiRequest<User>(`/api/v1/users/${seg(id)}/roles`, { method: "PUT", body: { roles } });
export const sendPasswordLink = (id: string) =>
  apiRequest<{ sent: boolean }>(`/api/v1/users/${seg(id)}/send-password-link`, { method: "POST" });
export const revokeUserSessions = (id: string) =>
  apiRequest<{ sessions_revoked: number }>(`/api/v1/users/${seg(id)}/sessions/revoke`, {
    method: "POST",
  });
/** For someone who lost their authenticator: two-step sign-in off, signed out everywhere
 * (D-106). */
export const resetUserMfa = (id: string) =>
  apiRequest<{ sessions_revoked: number }>(`/api/v1/users/${seg(id)}/mfa/reset`, {
    method: "POST",
  });
export const previewImport = (csv: string) =>
  apiRequest<{ rows: ImportRow[]; valid_count: number; invalid_count: number }>(
    "/api/v1/users/import/preview",
    { method: "POST", body: { csv } },
  );
export const confirmImport = (csv: string) =>
  apiRequest<{ created: number; skipped: ImportRow[]; invites_failed: number }>(
    "/api/v1/users/import/confirm",
    { method: "POST", body: { csv } },
  );
export const getSettings = () => apiRequest<Setting[]>("/api/v1/settings");
export const updateSettings = (values: Record<string, number>) =>
  apiRequest<Setting[]>("/api/v1/settings", { method: "PATCH", body: { values } });
