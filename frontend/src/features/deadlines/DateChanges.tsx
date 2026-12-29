import { History } from "lucide-react";
import type { Conference } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { sourceZone, trackName } from "./conferenceUtils";
import "./changes.css";

export function DateChangeBadge({ item }: { item: Conference }) {
  const { tr } = usePreferences();
  if (!item.recent_date_change) return null;
  return (
    <span className="venue-change-badge">
      <History size={13} aria-hidden="true" />
      {tr("近期改期", "Date changed")}
    </span>
  );
}

export function DateChanges({ item }: { item: Conference }) {
  const { locale, tr } = usePreferences();
  if (!item.date_changes?.length) return null;
  return (
    <details className="venue-changes" key={item.id}>
      <summary>
        {tr("改期记录", "Date changes")} ({item.date_changes.length})
        <DateChangeBadge item={item} />
      </summary>
      <ol>
        {item.date_changes.map((change, index) => (
          <li key={index}>
            <strong>
              {change.edition_year}{" "}
              {trackName(change.track.replace(/^\d{4} · /, ""), locale)} ·{" "}
              {(locale === "zh" ? change.label_zh : change.label_en) || change.type}
            </strong>
            <div className="venue-change-pair">
              <span>
                <span className="sr-only">{tr("原日期", "Previous date")}</span>
                {change.before}
              </span>
              <span aria-hidden="true">→</span>
              <strong>
                <span className="sr-only">{tr("新日期", "New date")}</span>
                {change.after}
              </strong>
            </div>
            <small>
              {sourceZone(change.timezone, locale)}
              {change.precision === "date" && tr(" · 仅公布日期", " · Date only")}
              {" · "}
              <a href={change.source_url} target="_blank" rel="noreferrer">
                {change.source_kind === "official"
                  ? tr("官网", "Official site")
                  : tr("社区日历", "Community calendar")}
              </a>
              {" · "}
              {tr("检测于", "Detected")}{" "}
              <time dateTime={change.detected_at}>
                {new Date(change.detected_at).toLocaleDateString(
                  locale === "zh" ? "zh-CN" : "en-GB",
                )}
              </time>
            </small>
          </li>
        ))}
      </ol>
    </details>
  );
}
