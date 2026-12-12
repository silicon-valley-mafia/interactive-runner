# `profile: browser` — browser checks as a short JSON step list

Built 2026-12-09 (github-mcp TODO #161). Before this, every real-browser check (agent-webchat #104 / #150, the
github-mcp admin page #158) was a hand-written shell + Node + Playwright script that installed Playwright itself.
Now: start the session with `profile: browser`, commit `cmd/<name>.json`, read `out/<name>.txt`.

## Start

Actions → **Start a session** → `profile: browser` (agents: `actions_run_trigger` `start.yml` with
`inputs: {session, profile: "browser"}`). Setup installs Playwright 1.x + Chromium once and puts `br` on `PATH`.
Other commands (`.sh`, `.py`, `.gui`) work as in every session.

## A step file

```json
{
  "device": "Pixel 7",
  "steps": [
    { "goto": "https://example.com/" },
    { "wait": "textarea" },
    { "count": ".send", "as": "send buttons" },
    { "fill": ["textarea", "hello"] },
    { "screenshot": "before-send" },
    { "expect": { "count": [".send", 1] } }
  ]
}
```

Top-level keys (all optional except `steps`):

| key | meaning |
|---|---|
| `device` | Playwright device name (`"Pixel 7"`, `"iPhone 14"`, `"Desktop Chrome"` …): size, touch, user agent |
| `viewport` | `[width, height]` when no device (default 1280×800) |
| `timeout_ms` | per step (waits, clicks), default 15000 |
| `init` | JavaScript run in the page before its own scripts (stubs, fake data) |
| `continue` | `true` = keep going after a failed step (default: stop at the first failure) |

Steps (one action each; add `"as": "label"` to name it in the report):

| action | value | result |
|---|---|---|
| `goto` | URL | final URL |
| `wait` | CSS selector, or milliseconds | |
| `click` / `tap` / `dblclick` / `hover` / `check` / `uncheck` | CSS | |
| `fill` | `[CSS, text]` (replaces) | |
| `type` | `[CSS, text]` (key by key) | |
| `press` | key name (`Enter`, `Shift+Enter`, `Control+a`) on the focused element | |
| `select` | `[CSS, value]` | |
| `upload` | `[CSS, file path]` | |
| `text` / `value` / `count` | CSS | inner text (≤ 4000 chars) / input value / number of matches |
| `attr` / `style` | `[CSS, name]` | attribute / computed CSS property |
| `eval` | JS expression (may be async) | its JSON value |
| `url` / `title` | anything | current URL / title |
| `screenshot` | name, or `{name, full, selector}` | `<name>.png` in `files/<cmd>/` |
| `html` / `pdf` | name | page HTML / PDF in `files/<cmd>/` |
| `expect` | `{count:[CSS,n]}` `{text:[CSS,substring]}` `{visible:CSS}` `{hidden:CSS}` `{eval:[JS,value]}` `{url:substring}` | fails the step when not met |

## Output

`out/<name>.txt`: one JSON line per step `{i, step, ok, value | error, ms}`, then
`{"summary": {ok, steps_run, steps_total, failed, page_errors, console_errors, files}}`. A failed step also saves
`fail-step<N>.png`. Exit code: 0 ok, 1 a step / expectation failed, 2 the file is invalid (nothing ran; the summary
lists every problem with its step number).

From a `.sh` command: `br path/to/steps.json` (same runner, same output).

## Keep one browser open across commands (`keep`)

Add `"keep": "<name>"` to a step file and the browser stays open after the command: the next file with the same
`keep` name continues on the **same page** (same URL, cookies, localStorage, JS state, open dialogs). Useful for a
flow split over several commands - e.g. log in once with a `.sh` command that builds the step file from a secret,
then send any number of check files that only `"keep": "main"`.

```json
{ "keep": "main", "steps": [ { "goto": "https://example.com/" }, { "fill": ["input", "hello"] } ] }
```
```json
{ "keep": "main", "steps": [ { "expect": { "url": "example.com" } }, { "value": "input" } ] }
```
```json
{ "keep": "main", "close": true, "steps": [] }
```

- The first file with a name starts a headless Chromium (detached, so finishing or cancelling the command does not
  stop it) with its own profile folder `~/irun-browser-keep/<name>/`; later files connect to it (`IR_BR_KEEP` changes
  the folder). If it died, the next file starts a new one (`summary.kept.reused: false`).
- `"close": true` closes it after the steps (a close-only file may have `"steps": []`). It also ends with the session.
- With `keep`: `viewport` resizes the shared page; `device` and `init` are refused (they would pile up on the shared
  page - use a file without `keep` for phone emulation).
- `summary.kept` = `{name, reused, url, closed}`. Several names = several independent browsers.


- **Cache:** with `profile: browser` the session caches `~/.cache/ms-playwright` + `~/irun-browser` (actions/cache,
  key `irun-browser-<OS>-<ISO week>`, ~310 MB). Measured 2026-12-08: profile setup 29 s cold -> 5 s restore + 14 s
  (npm + apt deps check) warm. The key rolls weekly so a newer Playwright 1.x is picked up within 7 days. Caches are
  per repository (a caller repo using session.yml gets its own) and a cache saved on a feature branch is only seen by
  that branch; main's cache is seen by every branch.

- File names (`screenshot`, `html`, `pdf`) are plain names (`A-Z a-z 0-9 . _ -`): nothing is written outside
  `$IR_FILES`.
- Logins: never put passwords or access codes in a step file (the session branch is readable). Test against stubs
  (`init`), or have a `.sh` command build the step file at run time from a secret.
- Without `keep`, each command opens a fresh browser (no state between commands). Put one flow in one file, or use
  `keep` (below).

## Verified

- `tests/br_validate.test.mjs`: the step checker (4 tests, no browser).
- Live 2026-12-09, session `irun/br161-1` (run from branch `browser-profile`): a data: page flow (fill, click, text,
  style, eval, expect, screenshot, html) 11/11 OK in 1 s; an invalid file exits 2 with "step 2: unknown action" and
  "step 3: screenshot" (`../evil` refused); a `.sh` command still runs normally with `br` on `PATH`; the live
  agent-webchat page loads in Pixel 7 emulation (build stamp read, no page errors).
- Live 2026-12-13, session `irun/keep161-1` (branch `feat/161-keep-browser`), 8/8: `keep` starts a browser
  (`reused:false`); the next command finds the same page, `window.__x` and localStorage (`reused:true`); `br` from a
  `.sh` command reuses it too and `viewport` resized it (innerWidth 800); `close` ends it and the next `keep` gets a
  fresh one (`typeof __x` = undefined, about:blank); `keep` + `device` exits 2; a file without `keep` is unchanged.
