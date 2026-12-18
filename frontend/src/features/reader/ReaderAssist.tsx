import { useCallback, useMemo, useState } from "react";
import { Sparkles } from "lucide-react";
import { ActionDialog } from "../analysis/ActionDialog";
import type { ActionRequest } from "../analysis/types";
import { ChatWorkspace } from "../chat/ChatWorkspace";
import { ReadingAnalysis } from "../paper/ReadingAnalysis";
import { usePreferences } from "../settings/preferences";

export function ReaderAnalysis({ paperId, signedIn, openLogin, configure }: {
  paperId: string;
  signedIn: boolean;
  openLogin: () => void;
  configure: () => void;
}) {
  const { tr } = usePreferences();
  const [revision, setRevision] = useState(0);
  const [request, setRequest] = useState<ActionRequest | null>(null);
  const close = useCallback(() => setRequest(null), []);

  return <div className="reader-analysis">
    {signedIn && <div className="reader-analysis-actions"><button className="button secondary" type="button"
      onClick={() => setRequest({ scope: "personal", action: "generate", paper_id: paperId })}>
      <Sparkles size={16} />{tr("生成解读", "Generate review")}
    </button></div>}
    <ReadingAnalysis paperId={paperId} readRevision={revision} />
    {request && <ActionDialog request={request} onExpired={openLogin} onClose={close} onConfigure={configure} onComplete={() => {
      setRequest(null);
      setRevision((value) => value + 1);
    }} />}
  </div>;
}

export function ReaderChat({ paperId, title, signedIn, openLogin, configure, prompt, visible }: {
  paperId: string;
  title: string;
  signedIn: boolean;
  openLogin: () => void;
  configure: () => void;
  prompt?: { revision: number; text: string };
  visible: boolean;
}) {
  const { tr } = usePreferences();
  const [conversation, setConversation] = useState<string | null>(null);
  const context = useMemo(() => ({ id: paperId, title, has_full_text: false, analysis_status: null }), [paperId, title]);
  return signedIn ? <div className="chat-page reader-chat"><ChatWorkspace contextPaper={context} prefill={prompt} visible={visible}
    conversationId={conversation} onSelect={setConversation} onExpired={openLogin} onConfigure={configure} /></div> :
    <div className="reader-panel-empty">
      <p>{tr("登录后可围绕当前论文提问。", "Sign in to ask about this paper.")}</p>
      <button className="button secondary" type="button" onClick={openLogin}>{tr("登录", "Sign in")}</button>
    </div>;
}
