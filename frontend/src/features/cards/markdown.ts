import type { Card } from "./api";

export const template = [
  "# 中文标题",
  "英文原标题：",
  "会议：",
  "年份：",
  "标签：",
  "原文链接：",
  "",
  "## 01 为什么研究这个问题",
  "",
  "## 02 作者如何解决",
  "",
  "## 03 实验结果怎么样",
  "",
].join("\n");

export function tagsFrom(text: string) {
  const list = text
    .split(/[,，、;；\n]/)
    .map((t) => t.trim().replace(/^#/, ""))
    .filter(Boolean);
  return list.filter(
    (t, i) => list.findIndex((a) => a.toLowerCase() === t.toLowerCase()) === i,
  );
}

// A local cards.md can contain many papers. Only the selected section is imported.
export function splitNotes(markdown: string) {
  const text = markdown
    .replace(/^\uFEFF/, "")
    .replace(/\r\n?/g, "\n")
    .trim();
  const headings = [
    ...text.matchAll(/^##[ \t]+([a-z]+\d+[ \t]*[·|｜][ \t]*.+)$/gim),
  ];
  if (!headings.length) return [{ label: "", text }];
  return headings.map((h, i) => ({
    label: h[1].replace(/<a\b.*?<\/a>/gi, "").trim(),
    text: text.slice(h.index, headings[i + 1]?.index).trim(),
  }));
}

// For structured decision cards, strip local file hints and personal follow-ups
// before showing the exact note payload in the AI confirmation dialog.
export function noteForModel(note: { label: string; text: string }) {
  let privateSection = false;
  return note.text
    .split("\n")
    .filter((line) => {
      const field = line.match(/^\s*(?:[-*]\s*)?\*\*([^*]+)\*\*/);
      if (field)
        privateSection = /^(本地|边界|下一步|私人笔记)$/.test(field[1].trim());
      if (/^#{1,6}\s+/.test(line))
        privateSection = /^#{1,6}\s+(本地|边界|下一步|私人笔记)\s*$/.test(line);
      return !privateSection;
    })
    .join("\n");
}

const sections = {
  motivation:
    /^(?:为什么研究这个问题|动机|研究问题|问题|瓶颈|观察|motivation|observation|insight)$/i,
  method: /^(?:作者如何解决|方法|机制|执行|method|approach)$/i,
  results:
    /^(?:实验结果怎么样|实验|实验结果|硬件|模型与负载|指标与定位|消融|局限|experiments?|results?|ablation|limitations?)$/i,
};

export function parseNote(markdown: string) {
  const paper: Partial<Card> = {};
  let current: keyof typeof sections | undefined;
  let fence = "";
  for (const raw of markdown.split(/\r?\n/)) {
    const line = raw.trim();
    const marker = line.match(/^(~{3,}|`{3,})/)?.[1];
    if (current && (fence || marker)) {
      if (!fence) fence = marker!;
      else if (marker && marker.startsWith(fence) && marker === line)
        fence = "";
      paper[current] = (paper[current] ?? "") + "\n" + raw;
      continue;
    }
    const title = line.match(/^#\s+(.+)/);
    if (title) {
      if (title[1] !== "中文标题")
        paper[/\p{Script=Han}/u.test(title[1]) ? "title_zh" : "title_en"] =
          title[1];
      current = undefined;
      continue;
    }
    const decision = line.match(/^##\s+[a-z]+\d+\s*[·|｜]\s*(.+)/i);
    if (decision) {
      paper.title_en = decision[1].replace(/<a\b.*?<\/a>/gi, "").trim();
      current = undefined;
      continue;
    }
    const heading = line.match(/^#{2,6}\s+(.+)/);
    const field =
      line.match(/^(?:[-*]\s*)?\*\*([^*]+)\*\*\s*[:：]?\s*(.*)$/) ??
      line.match(/^(?:[-*]\s*)?([^:：]{1,24})[:：]\s*(.*)$/);
    const key = (heading?.[1] ?? field?.[1] ?? "")
      .replace(/^\d+[.、\s]*/, "")
      .replace(/[:：?？]$/, "")
      .trim();
    const value = field?.[2]?.trim() ?? "";
    const part = (Object.keys(sections) as (keyof typeof sections)[]).find(
      (k) => sections[k].test(key),
    );
    if (part) current = part;
    else if (/^(中文标题|标题|title_zh)$/i.test(key)) paper.title_zh = value;
    else if (/^(英文原标题|原标题|英文标题|title|title_en)$/i.test(key))
      paper.title_en = value;
    else if (/^(会议|venue)$/i.test(key)) paper.venue = value;
    else if (/^(年份|year)$/i.test(key) && /^\d{4}$/.test(value))
      paper.year = Number(value);
    else if (/^(标签|tags)$/i.test(key)) paper.tags = tagsFrom(value);
    else if (/^(原文链接|原文|来源|链接|url)$/i.test(key))
      paper.url = value.match(/https?:\/\/[^\s)>\]]+/)?.[0];
    else if (key === "发表状态") {
      const published = value.match(/^(.+?)\s+(\d{4})\b/);
      if (published) {
        paper.venue = published[1];
        paper.year = Number(published[2]);
      } else if (value.startsWith("arXiv")) paper.venue = "arXiv";
    } else if (
      (heading && !line.startsWith("###")) ||
      /^(本地|下一步|边界|私人笔记)$/.test(key)
    )
      current = undefined;
    else if (current)
      paper[current] = ((paper[current] ?? "") + "\n" + raw).trimStart();
    if (part && value)
      paper[part] = [paper[part], value].filter(Boolean).join("\n");
  }
  for (const k of ["motivation", "method", "results"] as const)
    if (paper[k]) paper[k] = paper[k].trim();
  return Object.fromEntries(
    Object.entries(paper).filter(([, v]) =>
      Array.isArray(v) ? v.length : !!v,
    ),
  ) as Partial<Card>;
}

// Keep old three-part cards editable as one document. New posts keep their own structure.
export function bodyOf(card: Partial<Card>) {
  if (card.markdown?.trim()) return card.markdown;
  const parts = [
    ["01 为什么研究这个问题", card.motivation],
    ["02 作者如何解决", card.method],
    ["03 实验结果怎么样", card.results],
  ];
  return parts
    .filter(([, text]) => text?.trim())
    .map(([heading, text]) => "## " + heading + "\n\n" + text)
    .join("\n\n");
}

export function metadataOf(content: string) {
  const { title_zh, title_en, venue, year, tags, url } = parseNote(content);
  const fields: Partial<Card> = {};
  const title = title_zh || title_en;
  if (title) fields.title_zh = title.slice(0, 150);
  if (title_en) fields.title_en = title_en.slice(0, 500);
  if (venue) fields.venue = venue.slice(0, 120);
  if (year && year >= 1900 && year <= 2100) fields.year = year;
  if (tags) fields.tags = tags.filter((t) => t.length <= 32).slice(0, 5);
  if (url && url.length <= 2048) fields.url = url;
  return fields;
}
