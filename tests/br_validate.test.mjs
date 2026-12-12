// browser profile (github-mcp #161, docs/BROWSER.md): the step-list checker, no browser needed. Run: node --test tests/br_validate.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { validate, same, ACTIONS, keepPaths, readPort, chromeArgs } from "../profiles/browser/br.mjs";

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

// #161 follow-up: a browser kept open across commands ("keep": name).
test("keep / close: valid shapes", () => {
  assert.deepEqual(validate({ keep: "main", steps: [{ goto: "https://example.com" }] }), []);
  assert.deepEqual(validate({ keep: "main", viewport: [800, 600], steps: [{ url: 1 }] }), []);
  assert.deepEqual(validate({ keep: "main", close: true, steps: [] }), [], "close-only file needs no steps");
  assert.deepEqual(validate({ keep: "a.b_c-1", close: false, steps: [{ url: 1 }] }), []);
});

test("keep / close: refused shapes", () => {
  assert.match(validate({ keep: "../x", steps: [{ url: 1 }] })[0], /keep must be a plain name/);
  assert.match(validate({ keep: "", steps: [{ url: 1 }] })[0], /keep must be a plain name/);
  assert.match(validate({ keep: 1, steps: [{ url: 1 }] })[0], /keep must be a plain name/);
  assert.match(validate({ close: true, steps: [] })[0], /close only works with keep/);
  assert.match(validate({ keep: "m", close: "yes", steps: [] })[0], /close must be true or false/);
  assert.match(validate({ keep: "m", steps: [] })[0], /non-empty/, "empty steps only with close");
  assert.match(validate({ keep: "m", close: false, steps: [] })[0], /non-empty/);
  assert.ok(validate({ keep: "m", device: "Pixel 7", steps: [{ url: 1 }] }).some((e) => /device cannot be combined with keep/.test(e)));
  assert.ok(validate({ keep: "m", init: "1", steps: [{ url: 1 }] }).some((e) => /init cannot be combined with keep/.test(e)));
  assert.deepEqual(validate({ device: "Pixel 7", init: "1", steps: [{ url: 1 }] }), [], "without keep both stay allowed");
});

test("keepPaths / readPort / chromeArgs", () => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), "brk-"));
  const k = keepPaths("main", base);
  assert.equal(k.dir, path.join(base, "main"));
  assert.equal(k.state, path.join(base, "main.json"));
  fs.mkdirSync(k.dir);
  assert.equal(readPort(k.dir), null, "no file yet");
  fs.writeFileSync(path.join(k.dir, "DevToolsActivePort"), "41234\n/devtools/browser/abc\n");
  assert.equal(readPort(k.dir), 41234);
  fs.writeFileSync(path.join(k.dir, "DevToolsActivePort"), "nope\n");
  assert.equal(readPort(k.dir), null);
  fs.writeFileSync(path.join(k.dir, "DevToolsActivePort"), "70000\n");
  assert.equal(readPort(k.dir), null, "out of range");
  const a = chromeArgs("/u", [800, 600]);
  for (const x of ["--headless=new", "--no-sandbox", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1", "--user-data-dir=/u", "--window-size=800,600"])
    assert.ok(a.includes(x), x);
  assert.ok(chromeArgs("/u").includes("--window-size=1280,800"));
});
