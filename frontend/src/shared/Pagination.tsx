import { useEffect, useId, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { usePreferences } from "../features/settings/preferences";
import "./Pagination.css";

/** 分页只负责导航；总数和当前页记录数必须来自相同筛选下的服务器响应。 */
export function Pagination({
  page,
  total,
  pageSize,
  itemCount,
  busy = false,
  label,
  onPageChange,
}: {
  page: number;
  total: number;
  pageSize: number;
  itemCount: number;
  busy?: boolean;
  label: string;
  onPageChange: (page: number) => void;
}) {
  const { tr } = usePreferences();
  const fieldId = useId();
  const [jump, setJump] = useState(String(page));
  const [invalid, setInvalid] = useState(false);
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  const start = total ? (page - 1) * pageSize + 1 : 0;
  const end = Math.min(total, (page - 1) * pageSize + itemCount);
  useEffect(() => {
    setJump(String(page));
    setInvalid(false);
  }, [page, total]);
  return (
    <nav className="catalog-pagination" aria-label={label}>
      <p className="pagination-range" aria-live="polite" aria-atomic="true">
        {busy
          ? tr("正在加载论文…", "Loading papers…")
          : total
            ? tr(
                `共 ${total.toLocaleString()} 篇，显示第 ${start.toLocaleString()}–${end.toLocaleString()} 篇`,
                `${total.toLocaleString()} papers · showing ${start.toLocaleString()}–${end.toLocaleString()}`,
              )
            : tr("共 0 篇论文", "0 papers")}
      </p>
      {pageCount > 1 && (
        <div className="pagination-controls">
          <button
            type="button"
            disabled={busy || page <= 1}
            onClick={() => onPageChange(page - 1)}
          >
            <ChevronLeft size={16} aria-hidden="true" />
            {tr("上一页", "Previous")}
          </button>
          <span className="pagination-position">
            {busy
              ? tr("加载中", "Loading")
              : tr(
                  `第 ${page} / ${pageCount} 页`,
                  `Page ${page} / ${pageCount}`,
                )}
          </span>
          <button
            type="button"
            disabled={busy || page >= pageCount}
            onClick={() => onPageChange(page + 1)}
          >
            {tr("下一页", "Next")}
            <ChevronRight size={16} aria-hidden="true" />
          </button>
          {pageCount > 1 && (
            <form
              className="pagination-jump"
              noValidate
              onSubmit={(event) => {
                event.preventDefault();
                const target = Number(jump);
                if (
                  !Number.isInteger(target) ||
                  target < 1 ||
                  target > pageCount
                ) {
                  setInvalid(true);
                  return;
                }
                setInvalid(false);
                if (!busy && target !== page) onPageChange(target);
              }}
            >
              <label htmlFor={fieldId}>{tr("跳至", "Go to")}</label>
              <input
                id={fieldId}
                type="number"
                inputMode="numeric"
                min={1}
                max={pageCount}
                step={1}
                value={jump}
                disabled={busy}
                aria-label={tr("跳转页码", "Page number")}
                aria-invalid={invalid}
                onChange={(event) => {
                  setJump(event.target.value);
                  setInvalid(false);
                }}
              />
              <button type="submit" disabled={busy}>
                {tr("跳转", "Go")}
              </button>
              {invalid && (
                <span className="pagination-error" role="alert">
                  {tr(
                    `请输入 1–${pageCount} 的整数页码。`,
                    `Enter a whole page number from 1 to ${pageCount}.`,
                  )}
                </span>
              )}
            </form>
          )}
        </div>
      )}
    </nav>
  );
}
