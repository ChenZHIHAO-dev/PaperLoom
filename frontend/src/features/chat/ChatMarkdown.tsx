import { memo, useId, useLayoutEffect, useRef, useState } from "react";
import type { ComponentProps } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { usePreferences } from "../settings/preferences";
import "katex/dist/katex.min.css";
import "./chat-markdown.css";

const remarkPlugins = [remarkGfm, remarkMath];
const rehypePlugins: NonNullable<React.ComponentProps<typeof Markdown>["rehypePlugins"]> = [
  [rehypeKatex, { trust: false, strict: "ignore", maxExpand: 1000, maxSize: 10 }],
];

// Only React nodes from Markdown/KaTeX; source HTML and remote images are not rendered.
function safeLink(value: string): string | undefined {
  if (value.startsWith("#user-content-")) return value;
  if (!/^https?:\/\//i.test(value)) return undefined;
  try {
    const url = new URL(value);
    return url.username || url.password || url.pathname.startsWith("/api/") ? undefined : url.href;
  } catch { return undefined; }
}

function InlineMath({ children, className, ...props }: ComponentProps<"span">) {
  const { tr } = usePreferences();
  const element = useRef<HTMLSpanElement>(null);
  const [overflowing, setOverflowing] = useState(false);
  useLayoutEffect(() => {
    const node = element.current;
    if (!node) return;
    const formula = node.querySelector(".katex-html");
    const container = node.closest("p, li, td, th, blockquote, .chat-markdown");
    let live = true;
    const measure = () => {
      if (!live) return;
      // Ink overhang/fractional rounding on short superscripts is not real overflow.
      const available = container?.clientWidth ?? 0;
      const width = Math.max(formula?.getBoundingClientRect().width ?? 0, node.scrollWidth);
      const wide = !node.parentElement?.classList.contains("katex-display")
        && available > 0 && width > available + 2;
      setOverflowing((previous) => previous === wide ? previous : wide);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    if (container) observer.observe(container);
    if (formula) observer.observe(formula);
    void document.fonts.ready.then(measure);
    return () => { live = false; observer.disconnect(); };
  }, [children]);
  return <span {...props} ref={element} className={`${className}${overflowing ? " chat-math-scroll" : ""}`}
    tabIndex={overflowing ? 0 : undefined} role={overflowing ? "region" : undefined}
    aria-label={overflowing ? tr("公式", "Equation") : undefined}>{children}</span>;
}

function ChatMarkdown({ text, language }: { text: string; language: "zh" | "en" }) {
  const { tr } = usePreferences();
  const footnotePrefix = `user-content-${useId().replace(/[^a-z0-9]/gi, "")}-`;
  return <div className="chat-answer-text chat-markdown" lang={language === "zh" ? "zh-CN" : "en"}>
    <Markdown
      skipHtml
      remarkPlugins={remarkPlugins}
      rehypePlugins={rehypePlugins}
      remarkRehypeOptions={{ clobberPrefix: footnotePrefix, footnoteLabel: tr("注释", "Notes"), footnoteBackLabel: tr("返回正文", "Back to answer") }}
      urlTransform={safeLink}
      components={{
        h1: ({ children }) => <h4 data-markdown-heading="1">{children}</h4>,
        h2: ({ children, id, className }) => <h4 id={id ? `${footnotePrefix}${id}` : undefined} className={className} data-markdown-heading="2">{children}</h4>,
        h3: ({ children }) => <h5>{children}</h5>,
        h4: ({ children }) => <h6>{children}</h6>,
        h5: ({ children }) => <h6>{children}</h6>,
        h6: ({ children }) => <h6>{children}</h6>,
        a: ({ href, id, children, ...props }) => href
          ? <a href={href} id={id} {...(href.startsWith("#") ? { "aria-describedby": props["aria-describedby"] ? `${footnotePrefix}${props["aria-describedby"]}` : undefined, "aria-label": props["aria-label"] } : { target: "_blank", rel: "noopener noreferrer", referrerPolicy: "no-referrer" })}>{children}</a>
          : <span>{children}</span>,
        img: ({ alt }) => <span className="chat-markdown-image-label">{alt || tr("图片", "Image")}</span>,
        pre: ({ children }) => <pre tabIndex={0} aria-label={tr("代码块", "Code block")}>{children}</pre>,
        table: ({ children }) => <div className="chat-markdown-table" role="region" tabIndex={0} aria-label={tr("回答中的表格", "Table in answer")}><table>{children}</table></div>,
        span: ({ node: _node, className, children, ...props }) => className?.split(" ").includes("katex-display")
          ? <span {...props} className={className} tabIndex={0} role="region" aria-label={tr("公式", "Equation")}>{children}</span>
          : className?.split(" ").includes("katex")
          ? <InlineMath {...props} className={className}>{children}</InlineMath>
          : <span {...props} className={className}>{children}</span>,
      }}
    >{text}</Markdown>
  </div>;
}

export default memo(ChatMarkdown);
