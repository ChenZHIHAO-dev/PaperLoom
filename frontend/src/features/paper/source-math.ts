import katex from "katex";

export type SourceSegment =
  | { kind: "text"; text: string }
  | { kind: "math"; text: string; tex: string; display: boolean };

export const sourceMathOptions = { trust: false, strict: "ignore" as const, maxExpand: 1000, maxSize: 10 };
const strongMath = /\\(?:[dt]?frac|sum|prod|[io]{0,2}int|sqrt|begin|left|right|[Bb]igg?|bigg?|hat|bar|vec|mathbf|mathrm|mathcal|operatorname|alpha|beta|gamma|delta|epsilon|lambda|mu|sigma|theta|phi|omega|lVert|rVert|langle|rangle|cdot|circ|times)\b/;
const proseWords = /\b(?:is|of|to|in|as|an|or|at|by|if|we|be|on|and|the|for|with|this|that|from|where|when)\b/i;

function escaped(text: string, index: number) {
  let preceding = 0;
  while (index > 0 && text[--index] === "\\") preceding++;
  return preceding % 2 === 1;
}

function braceEnd(text: string, start: number) {
  let depth = 0;
  for (let index = start; index < text.length; index++) {
    if (escaped(text, index)) continue;
    if (text[index] === "{") depth++;
    if (text[index] === "}" && --depth === 0) return index + 1;
  }
  return -1;
}

function omitGroups(text: string, pattern: RegExp) {
  let plain = "", previous = 0;
  for (let match = pattern.exec(text); match; match = pattern.exec(text)) {
    const end = braceEnd(text, pattern.lastIndex - 1);
    if (end < 0) break;
    plain += text.slice(previous, match.index) + " ";
    previous = end; pattern.lastIndex = end;
  }
  return plain + text.slice(previous);
}

function standalone(text: string) {
  if (!strongMath.test(text) && !(/[_^](?:\{|\w)/.test(text) && /[=<>]/.test(text))) return false;
  if (/<\/?[a-z][^>]*>/i.test(text)) return false;
  let plain = omitGroups(text, /\\(?:text(?:rm|sf|tt)?|mathrm|mathbf|mathit|mathsf|mathtt|mathcal|operatorname|begin|end)\*?\s*\{/g);
  plain = omitGroups(plain, /[_^]\s*\{/g).replace(/\\(?:[a-zA-Z]+|.)/g, " ");
  return !(/[a-zA-Z]{3,}/.test(plain) || proseWords.test(plain) || /[\u3400-\u9fff\u3040-\u30ff]/.test(plain));
}

function valid(tex: string, display: boolean) {
  if (!tex.trim() || tex.length > 20000) return false;
  try { katex.renderToString(tex, { ...sourceMathOptions, displayMode: display, throwOnError: true }); return true; }
  catch { return false; }
}

function closeDelimiter(text: string, delimiter: string, start: number) {
  for (let index = text.indexOf(delimiter, start); index >= 0; index = text.indexOf(delimiter, index + delimiter.length)) {
    if (!escaped(text, index) && (delimiter !== "$" || (text[index - 1] !== "$" && text[index + 1] !== "$"))) return index;
  }
  return -1;
}

function plainSegments(text: string, atStart: boolean, atEnd: boolean): SourceSegment[] {
  const trimmed = text.trim();
  if (atStart && atEnd && standalone(trimmed) && valid(trimmed, true)) {
    const start = text.indexOf(trimmed);
    return [
      ...(start ? [{ kind: "text" as const, text: text.slice(0, start) }] : []),
      { kind: "math", text: trimmed, tex: trimmed, display: true },
      ...(start + trimmed.length < text.length ? [{ kind: "text" as const, text: text.slice(start + trimmed.length) }] : []),
    ];
  }
  const lines = text.split(/(\r?\n)/);
  return lines.map((line, index) => {
    const fullLine = (index > 0 || atStart) && (index < lines.length - 1 || atEnd);
    return fullLine && !/^\r?\n$/.test(line) && standalone(line.trim()) && valid(line.trim(), true)
      ? { kind: "math" as const, text: line, tex: line.trim(), display: true }
      : { kind: "text" as const, text: line };
  });
}

/** Display-only math spans; every stored character stays in segment.text. */
export function sourceSegments(text: string): SourceSegment[] {
  const segments: SourceSegment[] = [];
  let start = 0, index = 0;
  function plain(end: number) {
    if (end > start) segments.push(...plainSegments(text.slice(start, end), start === 0 || text[start - 1] === "\n", end === text.length || text[end] === "\n"));
  }
  while (index < text.length) {
    if (text[index] === "`" && !escaped(text, index)) {
      // Source code remains literal, including dollar signs and TeX examples.
      const ticks = /^`+/.exec(text.slice(index))![0];
      const end = text.indexOf(ticks, index + ticks.length);
      plain(index);
      const stop = end < 0 ? text.length : end + ticks.length;
      segments.push({ kind: "text", text: text.slice(index, stop) });
      start = index = stop; continue;
    }
    const open = !escaped(text, index) ? text.startsWith("$$", index) ? "$$" : text.startsWith("\\[", index) ? "\\[" : text.startsWith("\\(", index) ? "\\(" : text[index] === "$" ? "$" : null : null;
    if (!open) { index++; continue; }
    const close = open === "\\[" ? "\\]" : open === "\\(" ? "\\)" : open;
    const end = closeDelimiter(text, close, index + open.length);
    if (end < 0) { index += open.length; continue; }
    const tex = text.slice(index + open.length, end);
    const display = open === "$$" || open === "\\[";
    if ((!display && (/^\s|\s$/.test(tex) || /\n\s*\n/.test(tex))) || !valid(tex, display)) { index += open.length; continue; }
    plain(index);
    const stop = end + close.length;
    segments.push({ kind: "math", text: text.slice(index, stop), tex: tex.trim(), display });
    start = index = stop;
  }
  plain(text.length);
  return segments;
}
