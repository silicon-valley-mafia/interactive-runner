// browser profile (github-mcp #161, docs/BROWSER.md): the step-list checker, no browser needed. Run: node --test tests/br_validate.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { validate, same, ACTIONS } from "../profiles/browser/br.mjs";

test("a normal phone check is valid", () => {
  assert.deepEqual(validate({ device: "Pixel 7", steps: [
    { goto: "https://example.com" }, { wait: "textarea" }, { wait: 500 }, { tap: "button" }, { fill: ["textarea", "hi"] },
    { type: ["textarea", "x"] }, { press: "Enter" }, { count: ".a" }, { style: [".a", "color"] }, { eval: "1+1" },
    { screenshot: "after" }, { screenshot: { name: "full", full: true } }, { html: "page" },
    { expect: { count: [".a", 1] } }, { expect: { text: ["body", "hi"] } }, { expect: { eval: ["1+1", 2] } },
    { expect: { url: "example" } }, { expect: { visible: "body" } }, { url: true, as: "where" },
  ] }), []);
});

test("file-level problems", () => {
  assert.match(validate(null)[0], /JSON object/);
  assert.match(validate([])[0], /JSON object/);
  assert.match(validate({ steps: [] })[0], /non-empty/);
  assert.ok(validate({ steps: [{ url: 1 }], viewport: [0, 10] }).some((e) => /viewport/.test(e)));
  assert.ok(validate({ steps: [{ url: 1 }], timeout_ms: 0 }).some((e) => /timeout_ms/.test(e)));
  assert.ok(validate({ steps: [{ url: 1 }], device: 7 }).some((e) => /device/.test(e)));
  assert.ok(validate({ steps: Array(501).fill({ url: 1 }) }).some((e) => /500/.test(e)));
});

test("step problems name the step", () => {
  const e = validate({ steps: [{ goto: "u" }, { clik: "x" }, { tap: "a", click: "b" }, { fill: "x" }, { screenshot: "../evil" },
    { expect: { colour: 1 } }, { expect: { count: "x" } }, { wait: -1 }, {}] });
  assert.equal(e.length, 8);
  assert.match(e[0], /step 2: unknown action "clik"/);
  assert.match(e[1], /step 3: exactly one action/);
  assert.match(e[2], /step 4: fill/);
  assert.match(e[3], /step 5: screenshot/, "path in a file name refused");
  assert.match(e[4], /step 6: expect needs/);
  assert.match(e[5], /step 7: expect.count/);
  assert.match(e[6], /step 8: wait/);
  assert.match(e[7], /step 9: exactly one action/);
});

test("same() and the action list", () => {
  assert.equal(same(2, 2), true);
  assert.equal(same("2", 2), false);
  assert.equal(same({ a: 1 }, { a: 1 }), true);
  for (const k of ["goto", "tap", "fill", "screenshot", "expect", "eval"]) assert.ok(k in ACTIONS, k);
});
