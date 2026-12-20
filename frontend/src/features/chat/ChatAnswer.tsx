import { Component, lazy, Suspense } from "react";
import type { ReactNode } from "react";

const ChatMarkdown = lazy(() => import("./ChatMarkdown"));

type AnswerProps = { text: string; language: "zh" | "en" };

function PlainAnswer({ text, language }: AnswerProps) {
  return <p className="chat-answer-loading" lang={language === "zh" ? "zh-CN" : "en"}>{text}</p>;
}

class AnswerBoundary extends Component<AnswerProps & { children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <PlainAnswer text={this.props.text} language={this.props.language} /> : this.props.children; }
}

export function ChatAnswer(props: AnswerProps) {
  return <AnswerBoundary {...props}>
    <Suspense fallback={<PlainAnswer {...props} />}><ChatMarkdown {...props} /></Suspense>
  </AnswerBoundary>;
}
