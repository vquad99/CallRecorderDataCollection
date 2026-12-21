import { Icon } from "./Icon";
import { Button } from "./form/Button";

export function Pagination({
  page,
  pageSize,
  total,
  onPage,
  label = "Pages",
}: {
  page: number;
  pageSize: number;
  total: number;
  onPage: (page: number) => void;
  /** Its name for screen readers: each of two lists on one page needs its own (D-214). */
  label?: string;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <nav className="pagination" aria-label={label}>
      <Button variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        <Icon name="previous" size={14} />
        Previous
      </Button>
      <span aria-live="polite">
        Page {page} of {pages} ({total} total)
      </span>
      <Button variant="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Next
        <Icon name="next" size={14} />
      </Button>
    </nav>
  );
}
