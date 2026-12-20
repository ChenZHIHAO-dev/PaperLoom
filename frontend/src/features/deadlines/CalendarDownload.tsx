import { useEffect, useRef, useState } from "react";
import { Download, LoaderCircle } from "lucide-react";
import { usePreferences } from "../settings/preferences";

/** A failed calendar response is feedback, never a downloaded JSON file. */
export function CalendarDownload({
  url,
  label,
  compact = false,
  disabled = false,
}: {
  url: string;
  label: string;
  compact?: boolean;
  disabled?: boolean;
}) {
  const { tr } = usePreferences();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<"empty" | "failed" | null>(null);
  const request = useRef<AbortController | null>(null);
  const generation = useRef(0);
  useEffect(() => {
    generation.current++;
    request.current?.abort();
    request.current = null;
    setBusy(false);
    setError(null);
    return () => {
      generation.current++;
      request.current?.abort();
    };
  }, [url]);

  async function download() {
    if (request.current || disabled) return;
    const controller = new AbortController();
    request.current = controller;
    const turn = ++generation.current;
    setBusy(true);
    setError(null);
    const timer = window.setTimeout(() => controller.abort(), 20000);
    try {
      const response = await fetch(url, {
        credentials: "same-origin",
        signal: controller.signal,
        headers: { Accept: "text/calendar" },
      });
      if (response.status === 409) {
        if (generation.current === turn) setError("empty");
        return;
      }
      if (
        !response.ok ||
        response.headers
          .get("Content-Type")
          ?.split(";", 1)[0]
          .trim()
          .toLowerCase() !== "text/calendar"
      )
        throw new Error("Invalid calendar response");
      const blob = await response.blob();
      const content = await blob.text();
      if (
        !content.startsWith("BEGIN:VCALENDAR") ||
        !content.trimEnd().endsWith("END:VCALENDAR")
      )
        throw new Error("Invalid calendar document");
      if (generation.current !== turn) return;
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      const filename = response.headers
        .get("Content-Disposition")
        ?.match(/filename="?([a-zA-Z0-9_.-]+\.ics)"?/)?.[1];
      link.download = filename || "PaperLoom-calendar.ics";
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch {
      if (generation.current === turn) setError("failed");
    } finally {
      window.clearTimeout(timer);
      if (generation.current === turn) {
        request.current = null;
        setBusy(false);
      }
    }
  }

  return (
    <span className={`calendar-download ${compact ? "compact" : ""}`}>
      <button
        className={compact ? "venue-header-calendar" : "button secondary"}
        onClick={download}
        disabled={disabled || busy}
        aria-label={busy ? tr("正在导出日历", "Exporting calendar") : label}
        aria-busy={busy}
        title={label}
      >
        {busy ? (
          <LoaderCircle size={compact ? 18 : 16} aria-hidden="true" />
        ) : (
          <Download size={compact ? 18 : 16} aria-hidden="true" />
        )}
        {!compact && (busy ? tr("正在导出…", "Exporting…") : label)}
      </button>
      {error && (
        <span className="calendar-download-error" role="alert">
          <span>
            {error === "empty"
              ? tr(
                  "所选会议暂无已公布日期可导出。",
                  "The selected venues have no announced dates to export.",
                )
              : tr(
                  "日历导出失败，请重试。",
                  "Calendar export failed. Please retry.",
                )}
          </span>
          <button className="text-button" onClick={download} disabled={busy}>
            {tr("重试", "Retry")}
          </button>
        </span>
      )}
    </span>
  );
}
