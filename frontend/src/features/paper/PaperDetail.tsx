import { useEffect, useState } from "react";
import {
  Bookmark,
  Check,
  Download,
  ExternalLink,
  FileText,
  NotebookPen,
  Quote,
  BookOpen,
} from "lucide-react";
import type { Paper } from "../../shared/types";
import { usePreferences } from "../settings/preferences";
import { useAuth } from "../auth/AuthProvider";
import { Dialog } from "../../shared/Dialog";
import { Failure, Loading } from "../../shared/State";
import { PublicationInfo } from "../../shared/PublicationInfo";
import { loadPaper, saveNote } from "./api";
import { useFeatureNotice } from "../../shared/FeatureNotice";
export function PaperDetail({
  id,
  onClose,
  toggleSaved,
  onNoteSaved,
}: {
  id: string;
  onClose: () => void;
  toggleSaved: (p: Paper) => Promise<boolean | null>;
  onNoteSaved: () => void;
}) {
  const { locale, tr } = usePreferences();
  const { user, openLogin } = useAuth();
  const notifyPending = useFeatureNotice();
  const [paper, setPaper] = useState<Paper | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [tab, setTab] = useState<"overview" | "abstract" | "notes">("overview");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [noteDone, setNoteDone] = useState(false);
  const [noteError, setNoteError] = useState("");
  useEffect(() => {
    let live = true;
    setPaper(null);
    setError(false);
    loadPaper(id)
      .then((p) => {
        if (live) {
          setPaper(p);
          setNote(p.note || "");
        }
      })
      .catch(() => {
        if (live) setError(true);
      });
    return () => {
      live = false;
    };
  }, [id, attempt, user?.id]);
  async function bookmark() {
    if (!paper) return;
    const saved = await toggleSaved(paper);
    if (saved !== null) setPaper({ ...paper, saved });
  }
  async function submitNote() {
    if (!user) {
      openLogin();
      return;
    }
    if (!paper) return;
    setSaving(true);
    setNoteError("");
    try {
      await saveNote(paper.id, note);
      loadPaper(paper.id)
        .then(setPaper)
        .catch(() => {});
      setNoteDone(true);
      onNoteSaved();
      setTimeout(() => setNoteDone(false), 2200);
    } catch {
      setNoteError(
        tr(
          "笔记未能保存，请重试。",
          "Your note could not be saved. Please retry.",
        ),
      );
    } finally {
      setSaving(false);
    }
  }
  const hasReview = paper && Object.values(paper.reading || {}).some(Boolean);
  return (
    <Dialog
      onClose={onClose}
      label={tr("论文详情", "Paper details")}
      className="paper-dialog"
    >
      <div className="paper-topbar">
        <FileText size={18} aria-hidden="true" />
        <span title={paper?.title}>
          {paper
            ? locale === "zh"
              ? paper.title_zh || paper.title
              : paper.title
            : tr("论文详情", "Paper details")}
        </span>
      </div>
      {error ? (
        <Failure
          label={tr("论文暂时无法打开。", "This paper could not be opened.")}
          retry={() => setAttempt(attempt + 1)}
        />
      ) : !paper ? (
        <Loading label={tr("正在打开论文…", "Opening paper…")} />
      ) : (
        <>
          <div className="detail-heading">
            <div className="detail-source">
              <FileText size={15} />
              <span>
                {paper.source}
                {paper.arxiv_id ? ` / ${paper.arxiv_id}` : ""}
              </span>
              <span className="detail-year">{paper.year}</span>
            </div>
            <h1>
              {locale === "zh" ? paper.title_zh || paper.title : paper.title}
            </h1>
            {locale === "zh" &&
              paper.title_zh &&
              paper.title_zh !== paper.title && (
                <p className="original-title">{paper.title}</p>
              )}
            <p className="detail-authors">
              {paper.authors.length
                ? paper.authors.join(", ")
                : tr("作者信息尚未导入", "Author details not imported")}
              {paper.authors.length > 0 &&
              (paper as Paper & { author_list_complete?: boolean })
                .author_list_complete === false
                ? " et al."
                : ""}
            </p>
            <PublicationInfo paper={paper} />
            <div className="detail-actions">
              <button className="button primary" onClick={notifyPending}>
                <BookOpen size={17} />
                {tr("进入阅读", "Open reader")}
              </button>
              <button
                className={`button secondary ${paper.saved ? "is-saved" : ""}`}
                onClick={bookmark}
              >
                <Bookmark
                  size={17}
                  fill={paper.saved ? "currentColor" : "none"}
                />
                {paper.saved
                  ? tr("已收藏", "Saved")
                  : tr("收藏论文", "Save paper")}
              </button>
              <a
                className="button secondary"
                href={paper.url}
                target="_blank"
                rel="noreferrer"
              >
                <ExternalLink size={16} />
                {tr("论文原页", "Source page")}
              </a>
              {paper.pdf_url && (
                <a
                  className="button secondary"
                  href={paper.pdf_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  <FileText size={16} />
                  PDF
                </a>
              )}
            </div>
          </div>
          <div className="detail-tabs" role="tablist">
            {(["overview", "abstract", "notes"] as const).map((key, i) => (
              <button
                key={key}
                role="tab"
                aria-selected={tab === key}
                className={tab === key ? "selected" : ""}
                onClick={() => setTab(key)}
              >
                {
                  [
                    tr("技术解读", "Technical review"),
                    tr("摘要与来源", "Abstract & sources"),
                    tr("我的笔记", "My notes"),
                  ][i]
                }
              </button>
            ))}
          </div>
          <div className="detail-body">
            {tab === "overview" ? (
              <>
                <p className="scope-note">
                  <Quote size={16} />
                  {(locale === "zh"
                    ? paper.review_scope_zh
                    : paper.review_scope_en) ||
                    (paper.reading_scope === "metadata_only"
                      ? tr(
                          "当前仅有书目或摘要，尚未整理全文分析。",
                          "Only metadata or an abstract is available. Full-text analysis has not been prepared.",
                        )
                      : paper.reading_scope === "editorial_demo"
                        ? tr(
                            "编辑整理的技术阅读笔记。",
                            "Editorial technical reading notes.",
                          )
                        : tr(
                            "基于原论文整理的技术解读。",
                            "Technical review based on the source paper.",
                          ))}
                </p>
                {paper.reading_scope === "metadata_only" && !hasReview ? (
                  <section className="reading-pending">
                    <FileText size={24} />
                    <h2>{tr("技术解读待整理", "Technical review pending")}</h2>
                    <p>
                      {tr(
                        "当前仅有书目或摘要，暂未整理方法与实验分析。",
                        "This record currently contains metadata or an abstract. Method and experiment analysis is not available yet.",
                      )}
                    </p>
                    <button
                      className="button secondary"
                      onClick={() => setTab("abstract")}
                    >
                      {tr("查看摘要与来源", "View abstract and source")}
                    </button>
                  </section>
                ) : (
                  <div className="reading-grid">
                    {["problem", "evidence", "method", "validation"].map(
                      (key, i) => (
                        <section className="reading-section" key={key}>
                          <span className="reading-number">{i + 1}</span>
                          <h2>
                            {
                              [
                                tr("研究动机", "Motivation"),
                                tr("问题依据", "Problem evidence"),
                                tr("方法设计", "Method design"),
                                tr("实验验证", "Experimental validation"),
                              ][i]
                            }
                          </h2>
                          <p>
                            {paper.reading?.[`${key}_${locale}`] ||
                              tr(
                                "尚未整理全文分析，请先查看摘要与来源。",
                                "Full-text analysis is not yet available. View the abstract and source.",
                              )}
                          </p>
                          {paper.reading_sources?.some(
                            (source) => source.field === key,
                          ) ? (
                            <div className="reading-source-links">
                              {paper.reading_sources
                                .filter((source) => source.field === key)
                                .map((source) => (
                                  <a
                                    className="source-link"
                                    key={source.url + source.label}
                                    href={source.url}
                                    target="_blank"
                                    rel="noreferrer"
                                  >
                                    <Quote size={12} />
                                    {source.label}
                                    <ExternalLink size={12} />
                                  </a>
                                ))}
                            </div>
                          ) : (
                            <button
                              className="source-link"
                              onClick={() => setTab("abstract")}
                            >
                              <Quote size={12} />
                              {tr("查看摘要与来源", "View abstract & source")}
                            </button>
                          )}
                        </section>
                      ),
                    )}
                  </div>
                )}
                {paper.conditions &&
                  (
                    ["models", "hardware", "workloads", "metrics"] as const
                  ).some((key) => {
                    const value = paper.conditions?.[key];
                    return Array.isArray(value) ? value.length > 0 : !!value;
                  }) && (
                    <section className="experiment-conditions">
                      <h2>{tr("实验条件", "Experiment conditions")}</h2>
                      <dl>
                        {(
                          [
                            "models",
                            "hardware",
                            "workloads",
                            "metrics",
                          ] as const
                        )
                          .filter(
                            (key) =>
                              paper.conditions?.[key] &&
                              (!Array.isArray(paper.conditions[key]) ||
                                paper.conditions[key].length > 0),
                          )
                          .map((key) => (
                            <div key={key}>
                              <dt>
                                {
                                  {
                                    models: tr("模型", "Models"),
                                    hardware: tr("设备", "Hardware"),
                                    workloads: tr("工作负载", "Workloads"),
                                    metrics: tr("指标", "Metrics"),
                                  }[key]
                                }
                              </dt>
                              <dd>
                                {Array.isArray(paper.conditions?.[key])
                                  ? paper.conditions[key].join(
                                      locale === "zh" ? "；" : "; ",
                                    )
                                  : paper.conditions?.[key]}
                              </dd>
                            </div>
                          ))}
                      </dl>
                      {paper.conditions.source_url && (
                        <a
                          className="text-link"
                          href={paper.conditions.source_url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {paper.conditions.source_label ||
                            tr("实验来源", "Experiment source")}
                          <ExternalLink size={13} />
                        </a>
                      )}
                    </section>
                  )}
                <div className="detail-tags">
                  {paper.tags.map((tag) => (
                    <span key={tag}>{tag}</span>
                  ))}
                </div>
              </>
            ) : tab === "abstract" ? (
              <section className="abstract-panel">
                <span className="section-label">
                  {paper.abstract_is_excerpt
                    ? tr("原摘要节选", "Source abstract excerpt")
                    : tr("原摘要", "Source abstract")}
                </span>
                <p>
                  {paper.abstract ||
                    tr(
                      "该条目仅含书目信息，请访问原站。",
                      "This record has bibliographic data only. Visit the source.",
                    )}
                </p>
                <a
                  className="text-link"
                  href={paper.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {tr(
                    "在原站查看论文与摘要",
                    "View the paper and abstract at the source",
                  )}{" "}
                  <ExternalLink size={14} />
                </a>
                <PublicationInfo paper={paper} details />
              </section>
            ) : (
              <section className="notes-panel">
                <div className="notes-heading">
                  <NotebookPen size={20} />
                  <h2>{tr("阅读笔记", "Reading notes")}</h2>
                </div>
                <p>
                  {tr(
                    "记录方法分析、相关问题与实验计划。",
                    "Record method analysis, research questions, and experiment plans.",
                  )}
                </p>
                <label className="sr-only" htmlFor="paper-note">
                  {tr("阅读笔记", "Reading note")}
                </label>
                <textarea
                  id="paper-note"
                  disabled={!user}
                  value={note}
                  onChange={(e) => {
                    setNote(e.target.value);
                    setNoteDone(false);
                  }}
                  placeholder={
                    user
                      ? tr("输入阅读笔记…", "Write a reading note…")
                      : tr(
                          "登录后，记下自己的理解。",
                          "Sign in to add your own reading note.",
                        )
                  }
                  maxLength={12000}
                />
                {noteError && (
                  <p role="alert" className="form-error">
                    {noteError}
                  </p>
                )}
                <div className="note-actions">
                  <span>{tr("仅自己可见", "Private to you")}</span>
                  <button
                    className="button primary"
                    onClick={submitNote}
                    disabled={saving}
                  >
                    {noteDone ? <Check size={16} /> : <NotebookPen size={16} />}{" "}
                    {noteDone
                      ? tr("已保存", "Saved")
                      : saving
                        ? tr("保存中…", "Saving…")
                        : !user
                          ? tr("登录后写笔记", "Sign in to write")
                          : tr("保存笔记", "Save note")}
                  </button>
                </div>
              </section>
            )}
          </div>
          <footer className="detail-footer">
            <span>{paper.venue || paper.source}</span>
            {user ? (
              <a href={`/api/v1/export?format=bibtex&ids=${paper.id}`}>
                <Download size={14} />
                BibTeX
              </a>
            ) : (
              <button className="text-button" onClick={openLogin}>
                {tr("登录后导出引用", "Sign in to export")}
              </button>
            )}
          </footer>
        </>
      )}
    </Dialog>
  );
}
