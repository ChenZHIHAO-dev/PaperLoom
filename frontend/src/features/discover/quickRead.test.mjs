import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const { outputText } = ts.transpileModule(
  readFileSync(new URL("./quickReadNavigation.ts", import.meta.url), "utf8"),
  {
    compilerOptions: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.ES2022,
    },
  },
);
const { paperStep, swipeStep } = await import(
  "data:text/javascript;base64," + Buffer.from(outputText).toString("base64")
);

test("a filtered queue crosses page boundaries in both directions and stops at the partial last page", () => {
  assert.equal(paperStep(1, 0, -1, 50, 51), null);
  assert.deepEqual(paperStep(1, 49, 1, 50, 51), { page: 2, index: 0 });
  assert.deepEqual(paperStep(2, 0, -1, 50, 51), { page: 1, index: 49 });
  assert.equal(paperStep(2, 0, 1, 50, 51), null);
  assert.equal(paperStep(1, 0, 1, 50, 1), null);
});

test("long abstracts scroll until a new swipe starts at the matching edge", () => {
  assert.equal(swipeStep(5, -160, 260, true, false), null);
  assert.equal(swipeStep(5, 160, 260, false, true), null);
  assert.equal(swipeStep(5, -160, 260, false, true), 1);
  assert.equal(swipeStep(5, 160, 260, true, false), -1);
});

test("short abstracts accept either direction and ignore diagonal, short and slow movements", () => {
  assert.equal(swipeStep(0, -94, 200, true, true), 1);
  assert.equal(swipeStep(0, 94, 200, true, true), -1);
  assert.equal(swipeStep(86, -90, 200, true, true), null);
  assert.equal(swipeStep(0, 30, 180, true, true), null);
  assert.equal(swipeStep(0, -180, 1100, true, true), null);
});
