import { usePreferences } from "../settings/preferences";
const PAGE_SIZE = 12;
export function VenuePagination({
  page,
  total,
  count,
  busy,
  onChange,
}: {
  page: number;
  total: number;
  count: number;
  busy: boolean;
  onChange: (page: number) => void;
}) {
  const { tr } = usePreferences(),
    pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  return (
    <nav
      className="venue-pagination"
      aria-label={tr("会议与期刊分页", "Venue pagination")}
    >
      <span aria-live="polite">
        {busy
          ? tr("加载中…", "Loading…")
          : tr(
              `共 ${total} 项${count ? `，第 ${(page - 1) * PAGE_SIZE + 1}–${(page - 1) * PAGE_SIZE + count} 项` : ""}`,
              `${total} ${total === 1 ? "venue" : "venues"}${count ? ` · ${(page - 1) * PAGE_SIZE + 1}–${(page - 1) * PAGE_SIZE + count}` : ""}`,
            )}
      </span>
      {pages > 1 && (
        <div>
          <button
            disabled={busy || page === 1}
            onClick={() => onChange(page - 1)}
          >
            {tr("上一页", "Previous")}
          </button>
          <span>
            {page} / {pages}
          </span>
          <button
            disabled={busy || page >= pages}
            onClick={() => onChange(page + 1)}
          >
            {tr("下一页", "Next")}
          </button>
        </div>
      )}
    </nav>
  );
}
