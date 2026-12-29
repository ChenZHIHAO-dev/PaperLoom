import { useMemo, useState } from "react";
import { ChatWorkspace } from "../chat/ChatWorkspace";
import { usePreferences } from "../settings/preferences";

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
