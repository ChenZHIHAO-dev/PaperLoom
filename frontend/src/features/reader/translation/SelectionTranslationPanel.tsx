import { useState } from "react";
import { Languages } from "lucide-react";
import SourceText from "../../paper/SourceText";
import { usePreferences } from "../../settings/preferences";
import type { ReaderSelection, ReaderSnapshot } from "../types";
import type { TranslationLanguage } from "./api";
import { defaultTranslationLanguage } from "./copy";
import { TranslationAllowance, TranslationLanguageField, TranslationTaskState } from "./TranslationControls";
import { TranslationText } from "./TranslationText";
import { useTranslationSession } from "./useTranslationSession";

interface SelectionProps {
  snapshot: ReaderSnapshot;
  owner: number;
  selection: ReaderSelection;
  visible: boolean;
  showAllowance: boolean;
  accountRevision: number;
  onChanged: () => void;
  configure: () => void;
}

export function SelectionTranslationPanel(props: SelectionProps) {
  const { snapshot, owner, selection } = props;
  const key = JSON.stringify([snapshot.kind, snapshot.id, snapshot.document.version, owner, selection.page, selection.quote]);
  return <SelectionScope key={key} {...props} />;
}

function SelectionScope(props: SelectionProps) {
  const { snapshot, selection, visible } = props;
  const { tr } = usePreferences();
  const [language, setLanguage] = useState(() => defaultTranslationLanguage(selection.quote));
  const version = snapshot.document.version;
  const valid = !!version && !!selection.quote.trim() && Array.from(selection.quote).length <= 3000;
  return <div className="reader-translation reader-selection-translation">
    <div className="reader-translation-quote-heading"><strong>{tr("原文", "Source")}</strong></div>
    {visible && <blockquote className="reader-translation-quote"><SourceText text={selection.quote} /></blockquote>}
    {valid && version ? <SelectionContent key={language} {...props} version={version} language={language} setLanguage={setLanguage} />
      : <p className="reader-translation-error" role="alert">{tr("当前选区无法翻译，请重新选择原文（最多 3000 字符）。", "This selection cannot be translated. Select the source again (up to 3,000 characters).")}</p>}
  </div>;
}

function SelectionContent({ snapshot, owner, selection, configure, version, language, setLanguage, visible, showAllowance, accountRevision, onChanged }: SelectionProps & {
  version: string;
  language: TranslationLanguage;
  setLanguage: (language: TranslationLanguage) => void;
}) {
  const { tr } = usePreferences();
  const session = useTranslationSession({
    target: snapshot, owner, version, language, page: selection.page, selection: true,
    enabled: visible, accountRevision, onChanged,
  });
  const { overview, job, busy, active, loading, loadError } = session;
  const translated = job?.status === "completed" ? job.text : null;
  const cacheOnly = overview && (!overview.configured || overview.budget.remaining <= 0);
  const retry = job?.status === "failed" || job?.status === "interrupted" || job?.status === "cancelled" || !!session.actionError;
  return <>
    <div className="reader-translation-toolbar">
      <TranslationLanguageField language={language} onChange={setLanguage} disabled={busy || active} />
      {!translated && <button className="button primary" type="button" disabled={!overview || loading || !!loadError || busy || active}
        onClick={() => void session.submit({ mode: "selection", page: selection.page, quote: selection.quote })}>
        <Languages size={17} />{cacheOnly ? tr("查看已有译文", "Load saved translation") : retry ? tr("重试翻译", "Retry translation") : tr("翻译", "Translate")}
      </button>}
    </div>
    {(showAllowance || (overview && !overview.configured)) && <TranslationAllowance overview={overview} configure={configure} />}
    {overview?.configured && overview.budget.remaining <= 0 && <p className="reader-translation-muted">{tr("今日请求额度已用尽。仍可查看已保存的译文。", "Today's allowance is exhausted. Saved translations are still accessible.")}</p>}
    {loading && !overview && <p className="reader-translation-muted" role="status">{tr("正在读取模型状态…", "Checking model status…")}</p>}
    <TranslationTaskState session={session} format={snapshot.document.format} configure={configure} hideCompleted={!!translated} />
    {visible && translated && <article className="reader-translation-result">
      <h3>{tr("译文", "Translation")}</h3>
      <TranslationText text={translated} compact />
    </article>}
  </>;
}
