import { memo, useLayoutEffect, useMemo, useRef } from "react";
import SourceText from "../../paper/SourceText";
import { sourceSegments } from "../../paper/source-math";
import { usePreferences } from "../../settings/preferences";
import "./translation-text.css";

export interface TranslationEquation {
  /** The exact standalone line in the stored translation. */
  line: string;
  data: string;
  width: number;
  height: number;
}

type TextBlock = { kind: "paragraph" | "heading" | "list" | "math" | "equation" | "code"; text: string; label?: string };
const emptyEquations: readonly TranslationEquation[] = [];
const equationNumber = /(?:\(\s*\d+(?:\.\d+)*[a-z]?\s*\)|（\s*\d+(?:\.\d+)*[a-z]?\s*）)[.。]?\s*$/i;
const mathRelation = /[=<>≠≤≥≈≃≡∼∝∈∉⊂⊆∑∫√→↔]/;
const cjk = /[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]/;
const proseWords = /\b(?:is|are|was|were|the|this|that|where|when|which|denotes|represents|means|we|of|with|and|then)\b/i;
const sectionName = /^(?:摘要|关键词|关键字|引言|背景|研究背景|相关工作|方法|方法论|实验|实验设置|实验结果|结果|讨论|结论|总结|局限性|致谢|参考文献|附录|abstract|keywords|introduction|background|related work|method(?:ology)?|experiments?|experimental settings?|results?|discussion|conclusions?|limitations?|acknowledg(?:e)?ments?|references|appendix)\s*[：:]?$/i;
const fenceStart = /^\s*(```+|~~~+)/;

function possiblePdfEquation(text: string) {
  const line = text.trim();
  return line.length <= 400 && equationNumber.test(line) && mathRelation.test(line)
    && !cjk.test(line) && !/^[-*#]/.test(line) && !line.includes("$") && !line.includes("\\") && !line.includes("`");
}

/** Read original equation crops only for plausible flattened PDF equation lines. */
export function hasLiteralEquation(text: string) {
  let fence = "";
  let displayEnd = "";
  for (const line of text.split(/\r?\n/)) {
    const marker = line.match(fenceStart)?.[1];
    if (marker) {
      if (!fence) fence = marker;
      else if (marker[0] === fence[0] && marker.length >= fence.length && line.trim() === marker) fence = "";
      continue;
    }
    if (fence) continue;
    if (displayEnd) {
      if (line.includes(displayEnd)) displayEnd = "";
      continue;
    }
    const trimmed = line.trim();
    if (trimmed.startsWith("$$") || trimmed.startsWith("\\[")) {
      const closing = trimmed.startsWith("$$") ? "$$" : "\\]";
      if (!trimmed.slice(2).includes(closing)) displayEnd = closing;
      continue;
    }
    if (possiblePdfEquation(line)) return true;
  }
  return false;
}

function headingText(line: string, compact: boolean) {
  const explicit = /^#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?$/.exec(line);
  if (explicit) return explicit[1].trim();
  const bold = /^\*\*([^*]+)\*\*$/.exec(line);
  if (bold && bold[1].length <= 100 && !/[。！？.!?]$/.test(bold[1])) return bold[1];
  if (compact || line.length > 100 || /[。！？!?。.;；]$/.test(line)) return null;
  if (sectionName.test(line)) return line;
  const numbered = /^(\d+(?:\.\d+)+\.?)\s+(.+)$/.exec(line);
  if (numbered && !/[=<>≤≥≠]/.test(numbered[2])) return line;
  const named = /^\d+\.?\s+(.+)$/.exec(line);
  return named && sectionName.test(named[1]) ? line : null;
}

function literalEquation(line: string) {
  if (line.length > 400 || cjk.test(line) || proseWords.test(line) || !mathRelation.test(line)) return false;
  if (line.includes("$") || line.includes("\\") || line.includes("`")) return false;
  if (/^[-*#]|<\/?[a-z][^>]*>/i.test(line)) return false;
  // Keep an uncertain PDF expression literal. Explicit TeX is handled by sourceSegments.
  return possiblePdfEquation(line) || line.length <= 180 && !/[a-zA-Z]{5,}/.test(line);
}

function joinWrapped(previous: string, next: string) {
  const last = previous.slice(-1);
  const first = next[0];
  // A newline between adjacent Chinese characters is a visual wrap.
  const chineseBoundary = /[\u3400-\u9fff\u3000-\u303f\uff00-\uffef]/;
  return previous + (chineseBoundary.test(last) && chineseBoundary.test(first) ? "" : " ") + next;
}

function appendProse(raw: string, blocks: TextBlock[], crops: ReadonlyMap<string, TranslationEquation>, compact: boolean) {
  let paragraph = "";
  function flush() {
    if (paragraph) blocks.push({ kind: "paragraph", text: paragraph });
    paragraph = "";
  }
  for (const sourceLine of raw.split(/\r?\n/)) {
    const line = sourceLine.trim();
    if (!line) {
      flush();
      continue;
    }
    if (crops.has(line)) {
      flush();
      blocks.push({ kind: "equation", text: line });
      continue;
    }
    const previous = blocks.at(-1);
    if (!paragraph && previous && (previous.kind === "math" || previous.kind === "equation")
      && equationNumber.test(line) && line.match(equationNumber)?.[0] === line) {
      previous.label = line;
      continue;
    }
    if ((line.startsWith("$") && line.endsWith("$")) || (line.startsWith("\\(") && line.endsWith("\\)"))) {
      const isolated = sourceSegments(line);
      if (isolated.length === 1 && isolated[0].kind === "math") {
        flush();
        blocks.push({ kind: "math", text: "$$\n" + isolated[0].tex + "\n$$" });
        continue;
      }
    }
    const heading = headingText(line, compact);
    if (heading) {
      flush();
      blocks.push({ kind: "heading", text: heading });
      continue;
    }
    if (literalEquation(line)) {
      flush();
      blocks.push({ kind: "equation", text: line });
      continue;
    }
    if (/^(?:[-*+•]\s+|\d+[.)]\s+)/.test(line)) {
      flush();
      blocks.push({ kind: "list", text: line });
      continue;
    }

    // Blank lines and completed sentences mark paragraphs in both older and
    // new responses. Join actual soft wraps without inventing content.
    if (paragraph && (/[。！？.!?]["'”’」』）)]?$/.test(paragraph) || /^[ \t]{2,}/.test(sourceLine))) flush();
    paragraph = paragraph ? joinWrapped(paragraph, line) : line;
  }
  flush();
}

function appendPlain(raw: string, blocks: TextBlock[], crops: ReadonlyMap<string, TranslationEquation>, compact: boolean) {
  // sourceSegments has already separated valid display math. A remaining
  // complete standalone display block is invalid TeX; keep it visible as
  // literal notation rather than incorporating it into an indented paragraph.
  const displays = /(^|\n)([ \t]*(?:\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\])[ \t]*)(?=\n|$)/g;
  let position = 0;
  for (const match of raw.matchAll(displays)) {
    const start = match.index + match[1].length;
    appendProse(raw.slice(position, start), blocks, crops, compact);
    blocks.push({ kind: "equation", text: match[2].trim() });
    position = match.index + match[0].length;
  }
  appendProse(raw.slice(position), blocks, crops, compact);
}

function appendMathAndProse(raw: string, blocks: TextBlock[], crops: ReadonlyMap<string, TranslationEquation>, compact: boolean) {
  let prose = "";
  function flush() {
    appendPlain(prose, blocks, crops, compact);
    prose = "";
  }
  for (const segment of sourceSegments(raw)) {
    if (segment.kind === "math" && segment.display) {
      flush();
      const line = segment.text.trim();
      blocks.push({ kind: crops.has(line) ? "equation" : "math", text: line });
    } else {
      // Inline notation stays intact for SourceText, including its delimiters.
      prose += segment.kind === "math" ? segment.text.replace(/\r?\n/g, " ") : segment.text;
    }
  }
  flush();
}

function translationBlocks(text: string, crops: ReadonlyMap<string, TranslationEquation>, compact: boolean) {
  const blocks: TextBlock[] = [];
  const lines: string[] = [];
  let code: string[] = [];
  let fence = "";
  function flush() {
    appendMathAndProse(lines.join("\n"), blocks, crops, compact);
    lines.length = 0;
  }
  for (const line of text.split(/\r?\n/)) {
    const marker = line.match(fenceStart)?.[1];
    if (fence) {
      code.push(line);
      if (marker && marker[0] === fence[0] && marker.length >= fence.length && line.trim() === marker) {
        blocks.push({ kind: "code", text: code.join("\n") });
        code = [];
        fence = "";
      }
      continue;
    }
    if (marker) {
      flush();
      fence = marker;
      code = [line];
      continue;
    }
    lines.push(line);
  }
  if (code.length) blocks.push({ kind: "code", text: code.join("\n") });
  flush();
  return blocks;
}

function TranslationTextView({ text, equations = emptyEquations, compact = false }: {
  text: string;
  equations?: readonly TranslationEquation[];
  compact?: boolean;
}) {
  const { tr } = usePreferences();
  const root = useRef<HTMLDivElement>(null);
  const crops = useMemo(() => new Map(equations
    .filter(({ line, width, height, data }) => typeof line === "string" && width > 0 && height > 0
      && Number.isFinite(width) && Number.isFinite(height) && typeof data === "string"
      && data.startsWith("iVBORw0KGgo") && /^[A-Za-z0-9+/]+={0,2}$/.test(data))
    .map((equation) => [equation.line.trim(), equation])), [equations]);
  const blocks = useMemo(() => translationBlocks(text, crops, compact), [text, crops, compact]);

  useLayoutEffect(() => {
    const node = root.current;
    if (!node) return;
    let live = true;
    const scrollRegions = [...node.querySelectorAll<HTMLElement>("[data-translation-scroll]")];
    // One observer for literal equations, source crops and code, regardless of
    // how many formulas are present. SourceText handles its own KaTeX overflow.
    function measure() {
      if (!live) return;
      for (const region of scrollRegions) {
        if (region.scrollWidth > region.clientWidth + 2) {
          region.tabIndex = 0;
          region.setAttribute("role", "region");
        } else {
          region.removeAttribute("tabindex");
          region.removeAttribute("role");
        }
      }
    }
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    for (const region of scrollRegions) observer.observe(region);
    void document.fonts.ready.then(measure);
    return () => { live = false; observer.disconnect(); };
  }, [blocks]);

  return <div ref={root} className="reader-translation-text" data-compact={compact || undefined}>
    {blocks.map((block, index) => {
      if (block.kind === "heading") return <div key={index} className="translation-text-heading" role="heading" aria-level={4}><SourceText text={block.text} /></div>;
      if (block.kind === "math") return <div key={index} className="translation-text-equation" data-label={!!block.label || undefined}>
        <SourceText text={block.text} />
        {block.label && <span className="translation-text-equation-label">{block.label}</span>}
      </div>;
      if (block.kind === "equation") {
        const crop = crops.get(block.text);
        return <div key={index} className="translation-text-equation translation-text-equation-scroll" data-translation-scroll
          aria-label={tr("论文公式", "Paper equation")}>
          <div className="translation-text-equation-inner">
            {crop ? <img className="translation-text-equation-image" src={"data:image/png;base64," + crop.data}
              alt={block.text} width={crop.width} height={crop.height}
              style={{ width: Math.max(1, Math.round(crop.width / 1.9)), height: "auto" }} decoding="async" />
              : <span className="translation-text-equation-literal">{block.text}</span>}
            {block.label && <span className="translation-text-equation-label"> {block.label}</span>}
          </div>
        </div>;
      }
      if (block.kind === "code") return <pre key={index} className="translation-text-code" data-translation-scroll
        aria-label={tr("代码片段", "Code excerpt")}>{block.text}</pre>;
      return <div key={index} className={block.kind === "list" ? "translation-text-list" : "translation-text-paragraph"}>
        <SourceText text={block.text} />
      </div>;
    })}
  </div>;
}

export const TranslationText = memo(TranslationTextView);
