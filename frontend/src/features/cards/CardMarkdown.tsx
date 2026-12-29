import { memo } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import "./markdown.css";

// Markdown never loads external media or executes author-supplied HTML or TeX links.
export const CardMarkdown = memo(function CardMarkdown({
  text,
}: {
  text: string;
}) {
  return (
    <div className="pl-markdown">
      <Markdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[
          [
            rehypeKatex,
            { trust: false, maxExpand: 1000, maxSize: 10, strict: "ignore" },
          ],
        ]}
        skipHtml
        disallowedElements={["img"]}
        components={{
          a: ({ href, children, id }) =>
            href?.startsWith("#user-content-") ? (
              <a href={href} id={id}>
                {children}
              </a>
            ) : href && /^https?:\/\//i.test(href) ? (
              <a href={href} target="_blank" rel="noopener noreferrer">
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
});
