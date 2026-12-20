import { useState } from "react";
import {
  GitBranch,
  LayoutGrid,
  Link,
  List,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import type { ConferenceList } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { CalendarDownload } from "./CalendarDownload";
import { followedCalendarUrl, type ConferenceFilters } from "./api";
import type {
  DisplayMode,
  PlanningView,
  TimezoneChoice,
} from "./planningLocation";
import { researchTags } from "./venuePreferences";

interface Props {
  view: PlanningView;
  onView: (view: PlanningView) => void;
  filters: ConferenceFilters;
  onFilters: (patch: Partial<ConferenceFilters>) => void;
  query: string;
  onQuery: (query: string) => void;
  data: ConferenceList;
  mode: DisplayMode;
  onMode: (mode: DisplayMode) => void;
  priority: boolean;
  onPriority: (value: boolean) => void;
  timezone: TimezoneChoice;
  onTimezone: (value: TimezoneChoice) => void;
  onShare: () => void;
  shareState: "copied" | "failed" | null;
  followed: string[];
}
export function ConferenceControls(p: Props) {
  const { tr, locale } = usePreferences();
  const [expanded, setExpanded] = useState(false);
  const statuses = (
    <div
      className="venue-status-tabs"
      aria-label={tr("日期状态", "Date status")}
    >
      {[
        ["upcoming", tr("即将截止", "Upcoming")],
        ["all", tr("全部", "All")],
        ["expired", tr("已截止", "Closed")],
        ["unknown", tr("日期待公布", "Dates pending")],
      ].map(([value, label]) => (
        <button
          key={value}
          aria-pressed={p.filters.status === value}
          className={p.filters.status === value ? "selected" : ""}
          onClick={() => p.onFilters({ status: value })}
        >
          {label}
        </button>
      ))}
    </div>
  );
  return (
    <div className="deadline-controls">
      <div className="deadline-control-primary">
        <div
          className="conference-directory-tabs"
          aria-label={tr("会议与期刊", "Conferences and journals")}
        >
          {(
            [
              ["ccf", tr("CCF 会议", "CCF conferences")],
              ["systems", tr("体系结构与 AI Infra", "Architecture & AI Infra")],
              ["followed", tr("我的关注", "Following")],
              ["journals", tr("期刊", "Journals")],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              className={p.view === value ? "selected" : ""}
              aria-pressed={p.view === value}
              onClick={() => p.onView(value)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="deadline-control-display">
          <div
            className="venue-display-toggle"
            aria-label={tr("显示方式", "Display mode")}
          >
            <button
              aria-pressed={p.mode === "cards"}
              onClick={() => p.onMode("cards")}
            >
              <LayoutGrid size={16} aria-hidden="true" />
              {tr("卡片", "Cards")}
            </button>
            <button
              aria-pressed={p.mode === "table"}
              onClick={() => p.onMode("table")}
            >
              <List size={16} aria-hidden="true" />
              {tr("表格", "Table")}
            </button>
            {p.filters.kind === "conference" && (
              <button
                aria-pressed={p.mode === "timeline"}
                onClick={() => p.onMode("timeline")}
              >
                <GitBranch size={16} aria-hidden="true" />
                {tr("时间轴", "Timeline")}
              </button>
            )}
          </div>
          {p.view === "followed" && p.followed.length > 0 && (
            <CalendarDownload
              compact
              url={followedCalendarUrl(p.followed, locale)}
              label={tr(
                `导出全部关注日历 (${p.followed.length})`,
                `Export followed calendar (${p.followed.length})`,
              )}
            />
          )}
          <button
            className="deadline-share-button"
            aria-label={tr("复制链接", "Copy link")}
            title={
              p.shareState === "copied"
                ? tr("链接已复制", "Link copied")
                : p.shareState === "failed"
                  ? tr("请复制地址栏链接", "Copy the address bar link")
                  : tr("复制当前页面链接", "Copy this view link")
            }
            onClick={p.onShare}
          >
            <Link size={18} aria-hidden="true" />
          </button>
          {p.shareState && (
            <span className="sr-only" role="status">
              {p.shareState === "copied"
                ? tr("链接已复制", "Link copied")
                : tr("请复制地址栏链接", "Copy the address bar link")}
            </span>
          )}
        </div>
      </div>
      <div className="deadline-control-conditions">
        {p.view === "systems" ? (
          <div
            className="venue-tag-controls"
            aria-label={tr(
              "研究方向（多选匹配任一方向）",
              "Research tags (match any)",
            )}
          >
            {researchTags.map(([id, zh, en]) => {
              const values = p.filters.tags?.split(",").filter(Boolean) || [],
                active = values.includes(id);
              return (
                <button
                  key={id}
                  aria-pressed={active}
                  className={active ? "selected" : ""}
                  onClick={() =>
                    p.onFilters({
                      tags: (active
                        ? values.filter((v) => v !== id)
                        : [...values, id]
                      ).join(","),
                    })
                  }
                >
                  {locale === "zh" ? zh : en}
                </button>
              );
            })}
          </div>
        ) : p.view !== "followed" ? (
          <div className="deadline-directory-fields">
            <label>
              {tr("领域", "Field")}
              <select
                value={p.filters.field}
                onChange={(e) => p.onFilters({ field: e.target.value })}
              >
                <option value="all">{tr("全部领域", "All fields")}</option>
                {(
                  p.data.fields || [
                    {
                      id: "ai",
                      label_zh: "人工智能",
                      label_en: "Artificial intelligence",
                    },
                  ]
                ).map((field) => (
                  <option key={field.id} value={field.id}>
                    {locale === "zh" ? field.label_zh : field.label_en}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {tr("级别", "Rank")}
              <select
                value={p.filters.rank}
                onChange={(e) => p.onFilters({ rank: e.target.value })}
              >
                {[
                  ["A,B", "CCF A + B"],
                  ["A", "CCF A"],
                  ["B", "CCF B"],
                  ["C", "CCF C"],
                  ["all", tr("全部级别", "All ranks")],
                  ["unranked", tr("未收录 CCF", "Outside CCF")],
                ].map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        ) : (
          <span className="deadline-follow-note">
            {tr("关注保存在此设备", "Following on this device")}
          </span>
        )}
        <form
          className="conference-search"
          role="search"
          onSubmit={(event) => {
            event.preventDefault();
            p.onFilters({ query: p.query.trim() });
          }}
        >
          <Search size={17} aria-hidden="true" />
          <input
            type="search"
            value={p.query}
            onChange={(e) => p.onQuery(e.target.value)}
            placeholder={tr(
              "搜索简称或会议名称",
              "Search acronym or venue name",
            )}
            aria-label={tr("搜索会议或期刊", "Search conferences or journals")}
          />
          <button type="submit">{tr("搜索", "Search")}</button>
        </form>
      </div>
      <div className="deadline-control-planning">
        {p.filters.kind === "conference" && statuses}
        <button
          className="deadline-filters-toggle"
          aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}
        >
          <SlidersHorizontal size={16} aria-hidden="true" />
          {tr("筛选与排序", "Filters and sorting")}
        </button>
        <div className={`deadline-extra-filters ${expanded ? "expanded" : ""}`}>
          {p.filters.kind === "conference" && (
            <>
              <label className="deadline-check">
                <input
                  type="checkbox"
                  checked={!!p.filters.new_submission_only}
                  onChange={(e) =>
                    p.onFilters({ new_submission_only: e.target.checked })
                  }
                />
                {tr("仅看可新投", "New submissions only")}
              </label>
              <label className="deadline-check">
                <input
                  type="checkbox"
                  checked={!!p.filters.official_only}
                  onChange={(e) =>
                    p.onFilters({ official_only: e.target.checked })
                  }
                />
                {tr("仅看官网核验", "Official only")}
              </label>
            </>
          )}
          <label className="deadline-check">
            <input
              type="checkbox"
              checked={p.priority}
              onChange={(e) => p.onPriority(e.target.checked)}
            />
            {tr("置顶已关注", "Followed first")}
          </label>
          <label>
            {tr("排序", "Order")}
            <select
              value={p.filters.sort}
              onChange={(e) =>
                p.onFilters({
                  sort: e.target.value as ConferenceFilters["sort"],
                })
              }
            >
              <option value="rank">{tr("CCF 级别", "CCF rank")}</option>
              <option value="deadline">
                {tr("最近截稿", "Next deadline")}
              </option>
              <option value="conference_date">
                {tr("会议日期", "Meeting date")}
              </option>
            </select>
          </label>
          {p.filters.kind === "conference" && (
            <>
              <label>
                {tr("时区", "Timezone")}
                <select
                  aria-label={tr("显示时区", "Display timezone")}
                  value={p.timezone}
                  onChange={(e) =>
                    p.onTimezone(e.target.value as TimezoneChoice)
                  }
                >
                  <option value="local">{tr("本地", "Local")}</option>
                  <option value="Asia/Shanghai">
                    {tr("北京时间", "Beijing time")}
                  </option>
                  <option value="Etc/GMT+12">AoE (UTC-12)</option>
                  <option value="UTC">UTC</option>
                  <option value="America/Los_Angeles">
                    {tr("太平洋时间", "Pacific time")}
                  </option>
                </select>
              </label>
              <label>
                {tr("范围", "Window")}
                <select
                  aria-label={tr("时间范围", "Time window")}
                  title={
                    p.filters.status !== "upcoming"
                      ? tr("选择即将截止后可用", "Available for Upcoming")
                      : undefined
                  }
                  value={p.filters.days}
                  disabled={p.filters.status !== "upcoming"}
                  onChange={(e) =>
                    p.onFilters({
                      days: Number(e.target.value) as ConferenceFilters["days"],
                    })
                  }
                >
                  <option value="0">{tr("不限", "Any")}</option>
                  {[30, 90, 180].map((days) => (
                    <option key={days} value={days}>
                      {tr(`${days} 天`, `${days} days`)}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
