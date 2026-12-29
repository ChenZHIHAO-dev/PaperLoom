import { useLayoutEffect, useRef } from "react";
import {
  FilePenLine,
  ArrowLeft,
  ArrowRight,
  Bookmark,
  BookOpen,
  LayoutGrid,
} from "lucide-react";
import type { Paper } from "../../shared/types";
import { PublicationInfo } from "../../shared/PublicationInfo";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { swipeStep, type Direction } from "./quickReadNavigation";
import "./quick-read.css";

type Gesture = {
  x: number;
  y: number;
  start: number;
  atTop: boolean;
  atBottom: boolean;
};

export function QuickRead({
  paper,
  number,
  total,
  busy,
  step,
  showGrid,
  openPaper,
  writePost,
  toggleSaved,
}: {
  paper: Paper;
  number: number;
  total: number;
  busy: boolean;
  step: (direction: Direction) => void;
  showGrid: () => void;
  openPaper: (paper: Paper) => void;
  writePost: (id: string) => void;
  toggleSaved: (paper: Paper) => void;
}) {
  const { locale, tr } = usePreferences();
  const { user } = useAuth();
  const gesture = useRef<Gesture | null>(null);
  const body = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (body.current) body.current.scrollTop = 0;
    gesture.current = null;
  }, [paper.id]);
  const title = (locale === "zh" && paper.title_zh) || paper.title;
  const summary = (locale === "zh" && paper.summary_zh) || paper.summary_en;
  const abstract = paper.abstract?.trim();
  const saveLabel = paper.saved
    ? tr("取消收藏", "Remove from library")
    : tr("收藏论文", "Save paper");
  return (
    <article className="quick-read">
      <header>
        <button type="button" className="text-button" onClick={showGrid}>
          <LayoutGrid size={17} aria-hidden="true" />
          {tr("卡片列表", "Grid")}
        </button>
        <span role="status" aria-atomic="true">
          {number.toLocaleString(locale)} / {total.toLocaleString(locale)}
        </span>
        <button
          type="button"
          className={paper.saved ? "save-button saved" : "save-button"}
          onClick={() => !busy && toggleSaved(paper)}
          aria-disabled={busy}
          aria-label={saveLabel}
          title={saveLabel}
          aria-pressed={paper.saved}
        >
          <Bookmark
            size={20}
            aria-hidden="true"
            fill={paper.saved ? "currentColor" : "none"}
          />
        </button>
      </header>
      <progress
        aria-label={tr("速览位置", "Position in results")}
        max={total}
        value={number}
      />
      <div
        className="quick-read-body"
        tabIndex={0}
        role="region"
        aria-label={title}
        ref={body}
        onTouchStart={(event) => {
          const panel = event.currentTarget;
          const touch = event.touches[0];
          gesture.current =
            event.touches.length === 1
              ? {
                  x: touch.clientX,
                  y: touch.clientY,
                  start: event.timeStamp,
                  atTop: panel.scrollTop <= 1,
                  atBottom:
                    panel.scrollHeight - panel.clientHeight - panel.scrollTop <=
                    1,
                }
              : null;
        }}
        onTouchCancel={() => {
          gesture.current = null;
        }}
        onTouchEnd={(event) => {
          const start = gesture.current;
          gesture.current = null;
          if (
            !start ||
            event.touches.length ||
            !window.getSelection()?.isCollapsed
          )
            return;
          const touch = event.changedTouches[0];
          const direction = swipeStep(
            touch.clientX - start.x,
            touch.clientY - start.y,
            event.timeStamp - start.start,
            start.atTop,
            start.atBottom,
          );
          if (direction) step(direction);
        }}
      >
        <div className="quick-read-meta">
          <span>
            {locale === "zh" ? paper.topic_label_zh : paper.topic_label_en}
          </span>
          <span title={tr("采集来源与记录年份", "Source and record year")}>
            {paper.source} · {paper.year}
          </span>
        </div>
        <h2 aria-live="polite">{title}</h2>
        {title !== paper.title && (
          <p className="quick-read-original">{paper.title}</p>
        )}
        {paper.authors.length > 0 && (
          <p className="quick-read-authors">
            {paper.authors.slice(0, 4).join(", ")}
            {paper.authors.length > 4 && tr(" 等", " et al.")}
            {paper.author_list_complete === false &&
              tr("（作者名单不全）", " (incomplete author list)")}
          </p>
        )}
        <PublicationInfo paper={paper} />
        {user && (
          <button type="button" className="pl-write" onClick={() => writePost(paper.id)} disabled={busy}>
            <FilePenLine size={16}/>{tr("写解读", "Write a post")}
          </button>
        )}
        {summary && summary.trim() !== abstract && (
          <aside>
            <h3>
              {paper.reading_scope === "editorial_demo"
                ? tr("编辑导读", "Editorial overview")
                : tr("论文概述", "Overview")}
            </h3>
            <p>{summary}</p>
          </aside>
        )}
        <h3>
          {paper.abstract_is_excerpt
            ? tr("摘要节选", "Abstract excerpt")
            : tr("原文摘要", "Original abstract")}
        </h3>
        <p>
          {abstract ||
            tr(
              "暂未收录摘要，可在详情中查看论文来源。",
              "No abstract on file. Open details for the paper source.",
            )}
        </p>
      </div>
      <footer>
        <button
          type="button"
          disabled={number === 1}
          aria-disabled={busy || number === 1}
          onClick={() => step(-1)}
          aria-keyshortcuts="ArrowLeft"
        >
          <ArrowLeft size={17} aria-hidden="true" />
          {tr("上一篇", "Previous")}
        </button>
        <button
          type="button"
          className="button primary"
          onClick={() => openPaper(paper)}
        >
          <BookOpen size={17} aria-hidden="true" />
          {tr("论文详情", "Details")}
        </button>
        <button
          type="button"
          disabled={number === total}
          aria-disabled={busy || number === total}
          onClick={() => step(1)}
          aria-keyshortcuts="ArrowRight"
        >
          {tr("下一篇", "Next")}
          <ArrowRight size={17} aria-hidden="true" />
        </button>
      </footer>
    </article>
  );
}
