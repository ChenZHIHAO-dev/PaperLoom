import { memo, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { ComponentProps } from "react";
import Markdown from "react-markdown";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { usePreferences } from "../settings/preferences";
import { sourceMathOptions, sourceSegments } from "./source-math";
import "katex/dist/katex.min.css";
import "./source-text.css";

const remarkPlugins = [remarkMath];
const rehypePlugins: NonNullable<ComponentProps<typeof Markdown>["rehypePlugins"]> = [[rehypeKatex, sourceMathOptions]];

function Formula({ tex, display }: { tex: string; display: boolean }) {
  const { tr } = usePreferences();
  const element = useRef<HTMLSpanElement>(null);
  const [wide, setWide] = useState(false);
  useLayoutEffect(() => {
    const node = element.current;
    if (!node) return;
    let live = true;
    const container = node.closest(".reading-source-text");
    const formula = node.querySelector(".katex");
    const rendered = node.querySelector(".katex-html");
    const measure = () => {
      if (!live) return;
      const available = container?.clientWidth ?? 0;
      const width = Math.max(rendered?.getBoundingClientRect().width ?? 0, formula?.scrollWidth ?? 0);
      const overflowing = available > 0 && width > available + 2;
      setWide((previous) => previous === overflowing ? previous : overflowing);
    };
    measure();
    const observer = new ResizeObserver(measure);
    if (container) observer.observe(container);
    if (formula) observer.observe(formula);
    if (rendered) observer.observe(rendered);
    void document.fonts.ready.then(measure);
    return () => { live = false; observer.disconnect(); };
  }, [tex, display]);
  return <span ref={element} className={`reading-source-math ${display ? "is-display" : "is-inline"}${wide ? " is-scrollable" : ""}`} data-math-display={display ? "block" : "inline"} tabIndex={wide ? 0 : undefined} role={wide ? "region" : undefined} aria-label={wide ? tr("原文公式", "Source equation") : undefined}>
    <Markdown skipHtml remarkPlugins={remarkPlugins} rehypePlugins={rehypePlugins} urlTransform={() => undefined} components={{ p: ({ children }) => <>{children}</>, a: ({ children }) => <span>{children}</span>, img: ({ alt }) => <span>{alt}</span> }}>{display ? `$$\n${tex}\n$$` : `$${tex}$`}</Markdown>
  </span>;
}

/** Only mathematics is typeset; all other source content stays literal text. */
function SourceText({ text }: { text: string }) {
  const segments = useMemo(() => sourceSegments(text), [text]);
  return <div className="reading-source-text">{segments.map((segment, index) => segment.kind === "math"
    ? <Formula key={index} tex={segment.tex} display={segment.display} />
    : <span className="reading-source-plain" key={index}>{segment.text}</span>)}</div>;
}

export default memo(SourceText);
