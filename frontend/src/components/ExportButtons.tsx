// A list as a file (D-216): Excel or CSV, made by the server from the same filters as the list on
// the screen, every page of it, and noted in the audit log. The page runs the download through its
// own useAction, so a refusal shows in the page's error notice.
import { apiDownload } from "../api/client";
import { Button } from "./form/Button";

export type ExportFormat = "xlsx" | "csv";

export function ExportButtons({
  path,
  busy,
  run,
  what,
  disabled = false,
}: {
  /** Where the file is, for a format. */
  path: (format: ExportFormat) => string;
  /** The key useAction marks busy ("xlsx" or "csv" while a download runs). */
  busy: string | null;
  run: (action: () => Promise<unknown>, key: string) => Promise<boolean>;
  /** What the file holds, for screen readers where a page has more than one pair ("their tasks"). */
  what?: string;
  disabled?: boolean;
}) {
  const button = (format: ExportFormat, words: string) => (
    <Button
      variant="secondary"
      icon={format === "xlsx" ? "table" : "fileCsv"}
      busy={busy === format}
      disabled={disabled || (busy !== null && busy !== format)}
      aria-label={what ? `${words} of ${what}` : undefined}
      onClick={() => void run(() => apiDownload(path(format)), format)}
    >
      {words}
    </Button>
  );
  return (
    <>
      {button("xlsx", "Export Excel")}
      {button("csv", "Export CSV")}
    </>
  );
}
