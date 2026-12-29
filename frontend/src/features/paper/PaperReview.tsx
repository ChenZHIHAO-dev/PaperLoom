import { useCallback, useState } from "react";
import { Sparkles } from "lucide-react";
import { ActionDialog } from "../analysis/ActionDialog";
import type { ActionRequest } from "../analysis/types";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { ReadingAnalysis } from "./ReadingAnalysis";
import { abstractHighlights } from "./abstractHighlights";

/** This is an extract of the original abstract, independent of any saved review. */
function AbstractPreview({ text, excerpt }: { text: string; excerpt: boolean }) {
  const { tr } = usePreferences();
  if (!text.trim()) return <p className="reading-analysis-status">
    {tr("目前只有书目信息，可从论文原页查看正文或在阅读器关联 PDF。", "Only metadata is available. Visit the source or link a PDF in the reader.")}
  </p>;
  const sentences = abstractHighlights(text);
  return <section className="abstract-preview">
    <h2>{excerpt ? tr("原摘要节选", "Abstract excerpt") : tr("原摘要", "Original abstract")}</h2>
    {sentences.length ? <>
      <p className="reading-analysis-status">{tr("按关键词摘录的原句", "Original sentences selected by keywords")}</p>
      {sentences.map(({ label, sentence }) => <blockquote key={label}>
        <strong>{label === "method" ? tr("方法", "Method") : label === "result" ? tr("结果", "Results") : tr("问题", "Problem")}</strong>
        {sentence}
      </blockquote>)}
      <details><summary>{tr("展开原文", "Show source text")}</summary><p>{text}</p></details>
    </> : <p>{text}</p>}
  </section>;
}

export function PaperReview({ paperId, configure, openLogin, abstract, excerpt }: {
  paperId: string;
  configure: () => void;
  openLogin: () => void;
  abstract?: string | null;
  excerpt?: boolean;
}) {
  const { tr } = usePreferences();
  const { user } = useAuth();
  const [revision, setRevision] = useState(0);
  const [request, setRequest] = useState<ActionRequest | null>(null);
  const close = useCallback(() => setRequest(null), []);
  const expired = useCallback(() => { setRequest(null); openLogin(); }, [openLogin]);
  const action = <div className="paper-review-actions">
    <button type="button" className="button secondary" onClick={() => {
      if (!user) return openLogin();
      setRequest({ scope: "personal", action: "generate", paper_id: paperId });
    }}><Sparkles size={16} aria-hidden="true" />
      {user ? tr("生成解读", "Generate review") : tr("登录后生成解读", "Sign in to generate a review")}
    </button>
    <small>{tr("确认前可查看材料和预计请求数", "Preview material and request count before confirming")}</small>
  </div>;
  return <>
    <ReadingAnalysis paperId={paperId} readRevision={revision} action={action}
      fallback={abstract === undefined ? null : <AbstractPreview text={abstract ?? ""} excerpt={!!excerpt} />} />
    {request && user && <ActionDialog request={request} onExpired={expired} onClose={close}
      onConfigure={configure} onComplete={() => { close(); setRevision((value) => value + 1); }} />}
  </>;
}
