import { useEffect, useRef, useState } from "react";
import { Check, Copy, X } from "lucide-react";
import { usePreferences } from "../settings/preferences";
import { VisionImages, VisualCoverage } from "../../shared/VisionImages";
import { chatFailure, isActiveTurn, turnState } from "./copy";
import { ChatAnswer } from "./ChatAnswer";
import { ChatDocumentList } from "./ChatDocuments";
import type { ChatTurn } from "./types";

async function copyText(text: string) {
  if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); return; }
  const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const input = document.createElement("textarea");
  input.value = text; input.readOnly = true; input.style.position = "fixed"; input.style.left = "-9999px";
  document.body.appendChild(input); input.select();
  try { if (!document.execCommand("copy")) throw new Error("copy_failed"); }
  finally { input.remove(); if (previous?.isConnected) previous.focus(); }
}

function Turn({ turn, busy, onCancel, onExpired }: { turn: ChatTurn; busy: boolean; onCancel: (turn: ChatTurn) => void; onExpired: () => void }) {
  const { tr } = usePreferences();
  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);
  const active = isActiveTurn(turn);
  useEffect(() => { if (copied) { const timer = setTimeout(() => setCopied(false), 2000); return () => clearTimeout(timer); } }, [copied]);
  return <section className="chat-turn" data-turn-id={turn.id} data-turn-status={turn.status}>
    <div className="chat-question"><h3>{tr("你", "You")}</h3>{turn.user_text && <p>{turn.user_text}</p>}<VisionImages images={turn.images ?? []} label={tr("已发送图片", "Sent images")} /><ChatDocumentList documents={turn.documents ?? []} onExpired={onExpired} /></div>
    <div className="chat-answer">
      <div className="chat-answer-heading"><h3>AI</h3><span role={active ? "status" : undefined}>{turnState(turn.status, tr)}</span></div>
      {turn.assistant_text && <ChatAnswer text={turn.assistant_text} language={turn.language} />}
      {turn.status === "failed" || turn.status === "interrupted" ? <p className="chat-turn-error" role="status">{chatFailure(turn.error_code || turn.status, tr)}</p> : null}
      {!turn.assistant_text && active && <p className="chat-muted">{turn.status === "preparing" ? tr("正在准备论文材料…", "Preparing paper material…") : turn.status === "queued" ? tr("请求已排队。", "The request is queued.") : tr("等待模型返回文本…", "Waiting for model text…")}</p>}
      {turn.visuals && <VisualCoverage manifest={turn.visuals} />}
      <div className="chat-turn-actions">
        {turn.assistant_text && <button className="chat-text-button" type="button" onClick={() => { setCopyFailed(false); void copyText(turn.assistant_text).then(() => setCopied(true)).catch(() => setCopyFailed(true)); }}>{copied ? <Check size={15} /> : <Copy size={15} />}{copied ? tr("已复制", "Copied") : active ? tr("复制已返回文本", "Copy received text") : tr("复制回答", "Copy answer")}</button>}
        {turn.can_cancel && ["queued", "preparing"].includes(turn.status) && <button className="button secondary" type="button" disabled={busy} onClick={() => onCancel(turn)}><X size={15} />{tr("取消待执行", "Cancel pending")}</button>}
        {!active && <small>{turn.model}{turn.model ? " · " : ""}{turn.usage_known ? `${turn.total_tokens ?? "—"} tokens` : tr("Token 未报告", "Tokens not reported")}</small>}
      </div>
      {copyFailed && <p className="chat-muted" role="status">{tr("复制未完成，可选中文本手动复制。", "Copy failed. Select the text to copy it manually.")}</p>}
    </div>
  </section>;
}

export function ChatMessages({ turns, busy, onCancel, onExpired, paperContext = false }: { turns: ChatTurn[]; busy: boolean; onCancel: (turn: ChatTurn) => void; onExpired: () => void; paperContext?: boolean }) {
  const { tr } = usePreferences();
  const container = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const [atBottom, setAtBottom] = useState(true);
  const last = turns.at(-1);
  useEffect(() => { if (pinned.current && container.current) container.current.scrollTop = container.current.scrollHeight; }, [turns.length, last?.assistant_text, last?.status]);
  useEffect(() => {
    if (!content.current) return;
    // Markdown, formula fonts and attachment previews can finish after the turn update.
    const observer = new ResizeObserver(() => {
      if (pinned.current && container.current) container.current.scrollTop = container.current.scrollHeight;
    });
    observer.observe(content.current);
    return () => observer.disconnect();
  }, []);
  return <div className="chat-message-region">
    <div className="chat-messages" ref={container} tabIndex={0} aria-label={tr("对话消息", "Conversation messages")} onScroll={(event) => { const node = event.currentTarget; pinned.current = node.scrollHeight - node.scrollTop - node.clientHeight < 80; setAtBottom(pinned.current); }}>
      <div ref={content}>{turns.length ? turns.map((turn) => <Turn key={turn.id} turn={turn} busy={busy} onCancel={onCancel} onExpired={onExpired} />) : <div className="chat-empty"><h3>{tr("开始新对话", "Start a new chat")}</h3><p>{paperContext ? tr("围绕当前论文提问。", "Ask about this paper.") : tr("输入问题，或先选择一篇论文。", "Ask a question, or choose a paper first.")}</p></div>}</div>
    </div>
    {!atBottom && <button className="button secondary chat-latest" type="button" onClick={() => { if (container.current) container.current.scrollTop = container.current.scrollHeight; pinned.current = true; setAtBottom(true); }}>{tr("回到最新", "Latest messages")}</button>}
  </div>;
}
