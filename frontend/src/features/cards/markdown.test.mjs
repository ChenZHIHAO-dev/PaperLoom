import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("./markdown.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ES2022,
  },
});
const {
  bodyOf,
  metadataOf,
  parseNote,
  splitNotes,
  tagsFrom,
  template,
  noteForModel,
} = await import(
  "data:text/javascript;base64," + Buffer.from(outputText).toString("base64")
);

test("blank template has no placeholder values to publish", () => {
  assert.deepEqual(parseNote(template), {});
  assert.deepEqual(tagsFrom("MoE, moe，#KV Cache；推理加速"), [
    "MoE",
    "KV Cache",
    "推理加速",
  ]);
});

test("three sections, links and paragraphs survive Windows text import", () => {
  const text = [
    "# 研究标题",
    "英文原标题：A Study: Results",
    "会议：MLSys",
    "年份：2027",
    "标签：MoE、KV Cache",
    "原文链接：https://example.org/overview?id=123",
    "## 01 为什么研究这个问题",
    "问题内容。",
    "## 02 作者如何解决",
    "首先分组。",
    "",
    "其次调度。",
    "## 03 实验结果怎么样",
    "与基线对照。",
  ].join("\r\n");
  assert.deepEqual(parseNote(text), {
    title_zh: "研究标题",
    title_en: "A Study: Results",
    venue: "MLSys",
    year: 2027,
    tags: ["MoE", "KV Cache"],
    url: "https://example.org/overview?id=123",
    motivation: "问题内容。",
    method: "首先分组。\n\n其次调度。",
    results: "与基线对照。",
  });
});

test("a decision-card file is split locally without merging separate papers or private fields", () => {
  const papers = splitNotes(
    [
      "# reading list",
      '## S1 · First <a id="s1"></a>',
      "- **发表状态**　arXiv 2025 预印本，2026 修订",
      "- **来源**　[Article](https://example.com/1)",
      "- **本地**　private path",
      "  continued private path",
      "- **瓶颈**　memory",
      "- **机制**　reuse",
      "- **执行**　dispatch",
      "- **硬件**　A100",
      "- **指标与定位**　Table 1",
      "- **边界**　personal limits",
      "- **下一步**　private note",
      "## S2 · Second",
      "- **瓶颈**　network",
    ].join("\n"),
  );
  assert.equal(papers.length, 2);
  assert.doesNotMatch(noteForModel(papers[0]), /private|personal|Second/);
  assert.match(noteForModel(papers[0]), /Table 1/);
  assert.deepEqual(parseNote(papers[0].text), {
    title_en: "First",
    venue: "arXiv",
    year: 2025,
    url: "https://example.com/1",
    motivation: "memory",
    method: "reuse\ndispatch",
    results: "A100\nTable 1",
  });
  assert.deepEqual(parseNote(papers[1].text), {
    title_en: "Second",
    motivation: "network",
  });
});

test("template preserves subsections and code that resembles metadata", () => {
  const method = "### 模块\n\n```py\n# example\nyear: 2024\n```";
  assert.deepEqual(
    parseNote(
      template.replace("02 作者如何解决", "02 作者如何解决\n" + method),
    ),
    { method },
  );
});

test("freeform body wins over legacy sections and metadata is optional", () => {
  assert.equal(bodyOf({ markdown: "one block", method: "old" }), "one block");
  assert.match(bodyOf({ method: "mechanism" }), /02 作者如何解决\n\nmechanism/);
  assert.deepEqual(metadataOf("notes"), {});
  assert.deepEqual(
    metadataOf("# Demo\n会议：MLSys\n年份：2026\n标签：MoE,FP4"),
    {
      title_en: "Demo",
      title_zh: "Demo",
      venue: "MLSys",
      year: 2026,
      tags: ["MoE", "FP4"],
    },
  );
});
