import { useCallback, useEffect, useRef, useState } from "react";
import { MessageSquareText } from "lucide-react";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { ChatWorkspace } from "./ChatWorkspace";
import "./chat.css";

export function ChatPage({ conversationId, onSelect, onConfigure }: {
  conversationId: string | null; onSelect: (id: string | null) => void; onConfigure: () => void;
}) {
  const { user, openLogin } = useAuth();
  const { tr } = usePreferences();
  const [expired, setExpired] = useState(false);
  const login = useRef(openLogin);
  login.current = openLogin;
  const owner = user ? `${user.id}:${user.role ?? "user"}` : null;
  const previousOwner = useRef(owner);
  const changedOwner = previousOwner.current !== null && previousOwner.current !== owner;
  useEffect(() => {
    if (previousOwner.current !== null && previousOwner.current !== owner) onSelect(null);
    previousOwner.current = owner;
    setExpired(false);
  }, [owner, user, onSelect]);
  const expire = useCallback(() => { setExpired(true); onSelect(null); login.current(); }, [onSelect]);
  return <section className="chat-page">
    {user && !expired ? <ChatWorkspace key={owner!} conversationId={changedOwner ? null : conversationId} onSelect={onSelect} onConfigure={onConfigure} onExpired={expire} /> : <>
      <header className="page-heading"><h1>{tr("AI 对话", "AI chat")}</h1><MessageSquareText size={24} className="heading-icon" /></header>
      <div className="chat-sign-in"><p>{expired ? tr("登录状态已失效，请重新登录。", "Your session expired. Sign in again.") : tr("登录后开始并保存自己的对话。", "Sign in to start and save your own chats.")}</p><button className="button secondary" type="button" onClick={openLogin}>{tr("登录", "Sign in")}</button></div>
    </>}
  </section>;
}
