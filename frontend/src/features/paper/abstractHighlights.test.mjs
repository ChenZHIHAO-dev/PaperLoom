import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const source = readFileSync(new URL("./abstractHighlights.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 },
});
const { abstractHighlights } = await import("data:text/javascript;base64," + Buffer.from(outputText).toString("base64"));

const context = "We evaluate two workloads under the same runtime configuration. ".repeat(6);
test("highlights are complete, verbatim, unique per cue", () => {
  const text = context + "However, memory is limited. We propose smaller buffers. We propose a scheduler. Results show faster decoding.";
  const hits = abstractHighlights(text);
  assert.deepEqual(hits.map(h => h.label), ["problem", "method", "result"]);
  for (const hit of hits) assert.ok(text.includes(hit.sentence));
});
test("one cue, truncated results or short abstracts retain the original view", () => {
  assert.deepEqual(abstractHighlights(context + "We propose an algorithm. Results show"), []);
  assert.deepEqual(abstractHighlights("We propose a method. Results show faster decoding."), []);
  assert.deepEqual(abstractHighlights(context), []);
});
test("Chinese sentences retain punctuation and original numbers", () => {
  const text = "实验使用两个公开数据集，控制各组输入的长度。".repeat(16) + "本文提出一种分块算法。实验表明吞吐提升了 12%。";
  assert.deepEqual(abstractHighlights(text).map(h => h.sentence), ["本文提出一种分块算法。", "实验表明吞吐提升了 12%。"]);
});
