// interactive-runner `browser` profile: run a browser check written as a JSON step list (TODO github-mcp #161).
// Used by exec.sh for every cmd/<name>.json, or by hand: `br <file.json>` (bin/br) inside any command.
//
// File format (all keys optional except steps):
//   { "device": "Pixel 7",                 // a Playwright device name (phone emulation: touch, size, user agent)
//     "viewport": [1280, 800],             // without device
//     "timeout_ms": 15000,                 // per step (waits, clicks)
//     "init": "window.X = 1",              // JS run in every page before its own scripts (stubs)
//     "continue": false,                   // true = keep going after a failed step
//     "keep": "main",                      // reuse ONE browser across commands (same page, cookies, JS state)
//     "close": true,                       // with keep: close that kept browser after the steps (steps may be [])
//     "steps": [ {"goto": "https://..."}, {"tap": "button.send"}, {"screenshot": "after"} ] }
// Steps (one key each, plus optional "as": label in the report):
//   goto URL | wait CSS-or-ms | click CSS | tap CSS | dblclick CSS | hover CSS | fill [CSS, text] | type [CSS, text]
//   press KEY (focused element) | select [CSS, value] | check CSS | uncheck CSS | upload [CSS, path]
//   text CSS | count CSS | value CSS | attr [CSS, name] | style [CSS, property] | eval JS-expression | url | title
//   screenshot NAME or {name, full, selector} | html NAME | pdf NAME
//   expect {count:[CSS,n]} | {text:[CSS,substring]} | {visible:CSS} | {hidden:CSS} | {eval:[JS, value]} | {url:substring}
// Output: one JSON line per step {i, step, ok, value | error, ms}, then {"summary": ...}. Files go to $IR_FILES.
// Exit code: 0 all ok, 1 a step or expectation failed, 2 the file itself is invalid.
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";

export const ACTIONS = {
  goto: "string", wait: "string|number", click: "string", tap: "string", dblclick: "string", hover: "string",
  fill: "pair", type: "pair", press: "string", select: "pair", check: "string", uncheck: "string", upload: "pair",
  text: "string", count: "string", value: "string", attr: "pair", style: "pair", eval: "string", url: "any", title: "any",
  screenshot: "shot", html: "name", pdf: "name", expect: "expect",
};
const EXPECTS = { count: "pair", text: "pair", visible: "string", hidden: "string", eval: "pair", url: "string" };
const NAME_RE = /^[A-Za-z0-9._-]{1,80}$/;

function shapeOk(kind, v) {
  if (kind === "any") return true;
  if (kind === "string") return typeof v === "string" && v !== "";
  if (kind === "string|number") return (typeof v === "string" && v !== "") || (Number.isFinite(v) && v >= 0 && v <= 600000);
  if (kind === "pair") return Array.isArray(v) && v.length === 2 && typeof v[0] === "string" && v[0] !== "";
  if (kind === "name") return typeof v === "string" && NAME_RE.test(v);
  if (kind === "shot") return (typeof v === "string" && NAME_RE.test(v)) || (v && typeof v === "object" && NAME_RE.test(String(v.name || "")));
  return false;
}

/** Checks a parsed file. Returns a list of problems (empty = ok). Pure: no browser needed. */
export function validate(doc) {
  const errs = [];
  if (!doc || typeof doc !== "object" || Array.isArray(doc)) return ["the file must be a JSON object with a steps list"];
  if (doc.keep !== undefined && !(typeof doc.keep === "string" && NAME_RE.test(doc.keep))) return ["keep must be a plain name (A-Z a-z 0-9 . _ -)"];
  if (doc.close !== undefined && typeof doc.close !== "boolean") return ["close must be true or false"];
  if (doc.close && doc.keep === undefined) return ["close only works with keep (it closes a kept browser)"];
  const closeOnly = doc.close === true && Array.isArray(doc.steps) && doc.steps.length === 0;
  if (!Array.isArray(doc.steps) || (!doc.steps.length && !closeOnly)) return ["steps must be a non-empty list"];
  if (doc.steps.length > 500) errs.push("at most 500 steps");
  if (doc.viewport !== undefined && !(Array.isArray(doc.viewport) && doc.viewport.length === 2 && doc.viewport.every((n) => Number.isInteger(n) && n > 0 && n <= 8000)))
    errs.push("viewport must be [width, height]");
  if (doc.device !== undefined && typeof doc.device !== "string") errs.push("device must be a device name");
  if (doc.timeout_ms !== undefined && !(Number.isFinite(doc.timeout_ms) && doc.timeout_ms > 0 && doc.timeout_ms <= 600000)) errs.push("timeout_ms must be 1..600000");
  if (doc.init !== undefined && typeof doc.init !== "string") errs.push("init must be JavaScript text");
  // A kept browser is one real window shared by later commands: per-file device emulation or init scripts would pile up.
  if (doc.keep !== undefined && doc.device !== undefined) errs.push("device cannot be combined with keep (use viewport)");
  if (doc.keep !== undefined && doc.init !== undefined) errs.push("init cannot be combined with keep");
  doc.steps.forEach((s, i) => {
    if (!s || typeof s !== "object" || Array.isArray(s)) { errs.push(`step ${i + 1}: must be an object`); return; }
    const keys = Object.keys(s).filter((k) => k !== "as");
    if (keys.length !== 1) { errs.push(`step ${i + 1}: exactly one action (have: ${keys.join(", ") || "none"})`); return; }
    const k = keys[0];
    if (!(k in ACTIONS)) { errs.push(`step ${i + 1}: unknown action "${k}"`); return; }
    if (ACTIONS[k] === "expect") {
      const e = s.expect;
      const ek = e && typeof e === "object" && !Array.isArray(e) ? Object.keys(e) : [];
      if (ek.length !== 1 || !(ek[0] in EXPECTS)) errs.push(`step ${i + 1}: expect needs one of ${Object.keys(EXPECTS).join(" / ")}`);
      else if (!shapeOk(EXPECTS[ek[0]], e[ek[0]])) errs.push(`step ${i + 1}: expect.${ek[0]} has the wrong shape`);
      return;
    }
    if (!shapeOk(ACTIONS[k], s[k])) errs.push(`step ${i + 1}: ${k} has the wrong shape (${ACTIONS[k]})`);
  });
  return errs;
}

/** Same value? Numbers / strings / booleans compared loosely by JSON, so "3" from text matches 3 only when asked as text. */
export function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

// ---------- kept browser (#161): one Chromium started detached, reached over CDP by every command that names it ----------
export function keepPaths(name, base = process.env.IR_BR_KEEP || path.join(os.homedir(), "irun-browser-keep")) {
  return { dir: path.join(base, name), state: path.join(base, `${name}.json`) };
}
/** Port from Chromium's <user-data-dir>/DevToolsActivePort (first line), or null. */
export function readPort(userDir) {
  try {
    const n = Number(fs.readFileSync(path.join(userDir, "DevToolsActivePort"), "utf8").split("\n")[0].trim());
    return Number.isInteger(n) && n > 0 && n < 65536 ? n : null;
  } catch { return null; }
}
export function chromeArgs(userDir, viewport) {
  const [w, h] = viewport || [1280, 800];
  return ["--headless=new", "--no-sandbox", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
    `--user-data-dir=${userDir}`, "--no-first-run", "--no-default-browser-check", `--window-size=${w},${h}`, "about:blank"];
}
function alive(pid) { try { process.kill(pid, 0); return true; } catch { return false; } }
async function openKept(chromium, name, viewport) {
  const { dir, state } = keepPaths(name);
  let st = null;
  try { st = JSON.parse(fs.readFileSync(state, "utf8")); } catch { /* none yet */ }
  if (st && st.port && alive(st.pid)) {
    try { return { browser: await chromium.connectOverCDP(`http://127.0.0.1:${st.port}`, { timeout: 10000 }), reused: true, st }; }
    catch { try { process.kill(st.pid); } catch { /* gone */ } }
  }
  fs.mkdirSync(dir, { recursive: true });
  try { fs.unlinkSync(path.join(dir, "DevToolsActivePort")); } catch { /* none */ }
  // detached = own process group: the runner's kill of a finished / cancelled command does not reach it
  const child = spawn(chromium.executablePath(), chromeArgs(dir, viewport), { detached: true, stdio: "ignore" });
  child.unref();
  let port = null;
  for (let i = 0; i < 200 && !port; i++) { await new Promise((r) => setTimeout(r, 100)); port = readPort(dir); }
  if (!port) { try { process.kill(child.pid); } catch { /* gone */ } throw new Error("kept browser did not start (no DevToolsActivePort after 20 s)"); }
  st = { name, pid: child.pid, port, started: new Date().toISOString() };
  fs.writeFileSync(state, JSON.stringify(st));
  return { browser: await chromium.connectOverCDP(`http://127.0.0.1:${port}`, { timeout: 10000 }), reused: false, st };
}
function closeKept(name, st) {
  try { process.kill(st.pid); } catch { /* gone */ }
  try { fs.unlinkSync(keepPaths(name).state); } catch { /* gone */ }
}

async function runStep(p, s, ctx) {
  const k = Object.keys(s).find((x) => x !== "as"), v = s[k], t = ctx.timeout;
  const out = (name, ext) => path.join(ctx.dir, `${name}${ext}`);
  switch (k) {
    case "goto": await p.goto(v, { timeout: Math.max(t, 30000), waitUntil: "load" }); return p.url();
    case "wait": if (typeof v === "number") { await p.waitForTimeout(v); return v; } await p.waitForSelector(v, { timeout: t }); return true;
    case "click": await p.click(v, { timeout: t }); return true;
    case "tap": await p.tap(v, { timeout: t }); return true;
    case "dblclick": await p.dblclick(v, { timeout: t }); return true;
    case "hover": await p.hover(v, { timeout: t }); return true;
    case "fill": await p.fill(v[0], String(v[1] ?? ""), { timeout: t }); return true;
    case "type": await p.locator(v[0]).first().pressSequentially(String(v[1] ?? ""), { timeout: t }); return true;
    case "press": await p.keyboard.press(v); return true;
    case "select": return p.selectOption(v[0], String(v[1]), { timeout: t });
    case "check": await p.check(v, { timeout: t }); return true;
    case "uncheck": await p.uncheck(v, { timeout: t }); return true;
    case "upload": await p.setInputFiles(v[0], path.resolve(String(v[1])), { timeout: t }); return true;
    case "text": return (await p.locator(v).first().innerText({ timeout: t })).slice(0, 4000);
    case "count": return p.locator(v).count();
    case "value": return p.locator(v).first().inputValue({ timeout: t });
    case "attr": return p.locator(v[0]).first().getAttribute(String(v[1]), { timeout: t });
    case "style": return p.locator(v[0]).first().evaluate((el, prop) => getComputedStyle(el).getPropertyValue(prop), String(v[1]), { timeout: t });
    case "eval": return p.evaluate(`(async () => (${v}))()`);
    case "url": return p.url();
    case "title": return p.title();
    case "screenshot": {
      const o = typeof v === "string" ? { name: v } : v;
      const f = out(o.name, ".png");
      if (o.selector) await p.locator(o.selector).first().screenshot({ path: f, timeout: t });
      else await p.screenshot({ path: f, fullPage: !!o.full });
      return path.basename(f);
    }
    case "html": { const f = out(v, ".html"); fs.writeFileSync(f, await p.content()); return path.basename(f); }
    case "pdf": { const f = out(v, ".pdf"); await p.pdf({ path: f }); return path.basename(f); }
    case "expect": {
      const [ek, ev] = Object.entries(v)[0];
      let got, ok;
      if (ek === "count") { got = await p.locator(ev[0]).count(); ok = got === Number(ev[1]); }
      else if (ek === "text") { got = (await p.locator(ev[0]).first().innerText({ timeout: t })).slice(0, 500); ok = got.includes(String(ev[1])); }
      else if (ek === "visible") { got = await p.locator(v.visible).first().isVisible(); ok = got === true; }
      else if (ek === "hidden") { got = await p.locator(v.hidden).first().isVisible(); ok = got === false; }
      else if (ek === "eval") { got = await p.evaluate(`(async () => (${ev[0]}))()`); ok = same(got, ev[1]); }
      else if (ek === "url") { got = p.url(); ok = got.includes(String(ev)); }
      if (!ok) { const e = new Error(`expected ${ek} ${JSON.stringify(ev)}, got ${JSON.stringify(got)}`); e.got = got; throw e; }
      return got;
    }
  }
  throw new Error(`unknown action ${k}`);
}

export async function run(file, { log = (o) => console.log(JSON.stringify(o)) } = {}) {
  let doc;
  try { doc = JSON.parse(fs.readFileSync(file, "utf8")); } catch (e) { log({ summary: { ok: false, error: `not JSON: ${e.message}` } }); return 2; }
  const problems = validate(doc);
  if (problems.length) { log({ summary: { ok: false, invalid: problems } }); return 2; }
  const home = process.env.IR_BR_HOME || process.cwd();
  const require = createRequire(path.join(home, "noop.js"));
  const { chromium, devices } = require("playwright");
  const dir = process.env.IR_FILES || path.join(process.cwd(), "br-files");
  fs.mkdirSync(dir, { recursive: true });
  let browser, page, kept = null;
  if (doc.keep) {
    const k = await openKept(chromium, doc.keep, doc.viewport);
    browser = k.browser;
    const bctx = browser.contexts()[0] || await browser.newContext();
    page = bctx.pages().find((x) => !x.url().startsWith("devtools:")) || await bctx.newPage();
    if (doc.viewport) await page.setViewportSize({ width: doc.viewport[0], height: doc.viewport[1] });
    kept = { name: doc.keep, reused: k.reused, pid: k.st.pid, st: k.st };
  } else {
    const ctxOpts = doc.device ? { ...(devices[doc.device] || (() => { throw new Error(`unknown device "${doc.device}"`); })()) }
      : { viewport: { width: (doc.viewport || [1280, 800])[0], height: (doc.viewport || [1280, 800])[1] } };
    browser = await chromium.launch();
    const bctx = await browser.newContext(ctxOpts);
    if (doc.init) await bctx.addInitScript(doc.init);
    page = await bctx.newPage();
  }
  const pageErrors = [], consoleErrors = [];
  page.on("pageerror", (e) => pageErrors.push(String(e).slice(0, 300)));
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text().slice(0, 300)); });
  const ctx = { dir, timeout: doc.timeout_ms || 15000 };
  let failed = 0, done = 0;
  for (let i = 0; i < doc.steps.length; i++) {
    const s = doc.steps[i], t0 = Date.now();
    const label = s.as || Object.keys(s).find((x) => x !== "as");
    try {
      const value = await runStep(page, s, ctx);
      log({ i: i + 1, step: label, ok: true, value, ms: Date.now() - t0 });
    } catch (e) {
      failed++;
      log({ i: i + 1, step: label, ok: false, error: String(e && e.message || e).split("\n")[0].slice(0, 400), ms: Date.now() - t0 });
      try { await page.screenshot({ path: path.join(dir, `fail-step${i + 1}.png`) }); } catch { /* page gone */ }
      if (!doc.continue) { done = i + 1; break; }
    }
    done = i + 1;
  }
  let keptInfo;
  if (kept) {
    keptInfo = { name: kept.name, reused: kept.reused, url: page.url(), closed: !!doc.close };
    page.removeAllListeners("pageerror"); page.removeAllListeners("console");
    if (doc.close) closeKept(kept.name, kept.st); // otherwise leave it running; this process just disconnects on exit
  } else await browser.close();
  log({ summary: { ok: failed === 0, steps_run: done, steps_total: doc.steps.length, failed, page_errors: pageErrors.slice(0, 5), console_errors: consoleErrors.slice(0, 5), files: fs.readdirSync(dir), ...(keptInfo ? { kept: keptInfo } : {}) } });
  return failed ? 1 : 0;
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) {
  const f = process.argv[2];
  if (!f) { console.error("usage: br <steps.json>"); process.exit(2); }
  run(f).then((c) => process.exit(c), (e) => { console.log(JSON.stringify({ summary: { ok: false, error: String(e && e.message || e).slice(0, 400) } })); process.exit(1); });
}
