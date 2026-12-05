# Design notes

## Why

Deepesh (2026-12-04): a multi-purpose interactive runner, customizable to OpenLane; worker first, integration
second; the VLSI Coach may need a second interactive runner, so several must work at once. It grew out of the
OpenLane-only session loop in `openlane-actions` (scripts/ol.sh `session`), which is the first thing to migrate.

## Architecture

| part | file | job |
|---|---|---|
| worker | `worker/irun.py` (stdlib Python) | session loop, protocol, limits, file export, status |
| transports | `GitTransport` / `LocalTransport` in irun.py | branch on GitHub / plain folder (tests, future self-hosted) |
| host glue | `worker/ir.sh` | profile loading, private source, virtual screen, container start/stop, tmate SSH |
| GUI actions | `worker/gui.sh` (+ `worker/bin/irun-gui`) | screenshots, keys, mouse, windows; `.gui` command files |
| workflow | `.github/workflows/session.yml` | reusable entry point; inputs → `IR_*` settings |
| profiles | `profiles/<name>/` | tool-specific setup + exec hook |

## Decisions

| # | decision | why |
|---|---|---|
| D1 | git branch as the channel | every agent with GitHub file tools can use it; no open ports, no tunnel; history = log |
| D2 | orphan branch with control files only | keeps code branches clean; small clone |
| D3 | client writes cmd/ ctl/, runner writes the rest | concurrent pushes rebase without conflicts |
| D4 | each command runs once, sorted order, result file = "done" | simple, idempotent, survives resume |
| D5 | one long-lived container per session | state inside the image persists between commands; faster than a container per command |
| D6 | job token removed from commands | a command can't push or call the API as the workflow |
| D7 | profiles + exec hooks instead of tool code in the worker | second/third tool needs no worker change |
| D8 | Python stdlib, no packages | runs on any runner image; unit-testable without git |
| D9 | live output by re-committing `out/<name>.txt` | agents see progress on long flows with the same file tools |
| D10 | resume by session name, busy guard 15 min | a 6-h job limit can be bridged; no two runners on one branch |
| D11 | container commands run in their own session (`setsid`, python3/perl fallback) + in-container group kill | killing the `docker exec` client does NOT stop the process inside; found live 2026-12-04 (cancelled command kept ticking) |
| D12 | checkouts with `persist-credentials: false`; container mounts only workspace + state dir | commands must not find the job token in `.git/config` or the worker's branch checkout |
| D13 | the **runner** enforces a deny-list for PDK/foundry/layout file types in `files/` (not each profile) | Coach review 2026-12-04: licensed kits must never be redistributed; one place to get it right |
| D14 | sha256 + bytes for every exported file | agents cannot safely move binaries through chat; checksums let them verify a copy fetched another way |
| D15 | per-command `peak_rss_mb` (wait4) + session `resources` peaks | memory kills during placement must be visible early |
| D16 | OpenLane integration = profiles in this repo; openlane-actions reuses them | Coach review: one protocol in one place; a second session only sets `profile:` |
| D17 | `$IR_ENV` is sourced for every command type, not only `.sh` | found in the first MCP-driven session (a `.py` command did not see a value) |
| D18 | GUI = Xvfb + openbox + xdotool, driven through the same branch protocol (screenshots as `files/`) | Deepesh 2026-12-04: the viewer (person, LLM or agent) must see the screen and use Alt+Tab / clicks; no new channel or open port needed |
| D19 | `.gui` files run on the runner, never through the exec hook or container | the screen lives on the runner; a profile hook (e.g. OpenLane container) must not swallow GUI actions |
| D20 | `focus`/`waitfor` match title, then class | found live: the runner's bash prompt retitles xterm, so title-only matching timed out |
| D21 | private source: clone with a one-time auth header, read-only, refused unless the calling repo is private | Deepesh 2026-12-04: SCL lives in a private repo + PAT; licence forbids redistribution, and session outputs are committed |
| D22 | sha256 of every kit file at clone time; identical exports refused under any name; `*.sp` added to the deny-list | Coach 2026-12-04: extension deny-lists miss e.g. Verilog cell models (`.v` can't be denied — designs use it too). Rejected: refusing commands that read kit files (OpenLane must read them) |
| D23 | each screenshot prints a caption (size, screen, active window) | Coach: it can't view PNGs yet; base64 re-typed through a chat corrupts silently |
| D24 | openlane1 = ONE long-lived OpenLane container with `make mount`'s mounts / user (not `make ci_exec` per command) | run state and tool caches stay put; `IR_IMAGE` mechanism of the worker reused, no new worker code |
| D25 | step-by-step via resume: move `config.tcl` aside, `prep` the same tag, source the saved state, re-read the design config, `save_state` after each stage | OpenLane 1 `prep` refuses an existing tag without `-overwrite` (verified in its source + live); re-reading the config lets edits between steps take effect |
| D26 | KLayout signoff DRC with the PDK's `sky130A_mr.drc`, plus a negative control in the self-test | OpenLane 1 at v1.0.2 skips `RUN_KLAYOUT_DRC` for sky130A; a 0 from an untested check proves nothing |
| D27 | pictures: GDS with the PDK colours, DEF with plain colours; caption = % drawn from a PIL-free PNG reader | measured live: the PDK colour file left DEF renders 0.3% drawn (empty); agents can't view images |
| D28 | OpenLane's `metrics.csv` only after the `report` stage; slack from the newest STA report or log | mid-run OpenLane prints `[ERROR]` lines and marks the run `flow_exceptional_failure`; its `*sta.summary.rpt` only exist after that report |
| D29 | settings per design in `<design>/irun-openlane.env` (`IR_OL…` names only) instead of a new workflow input | profile setup runs before caller setup; no change to `session.yml` needed |

## Tests

- `tests/test_irun.py`: 26 unit tests with `LocalTransport` (order, exit codes, env persistence, token hidden,
  timeout kills the process tree, cancel, live output, idle/time limit/extend/hard cap, names, file caps,
  exec hooks incl. `--exec-default`, resume, busy guard, container argv, and container mode through a fake
  container CLI that — like the real one — leaves the inner process running when the client is killed).
  Mutation check: 18/18 killed. Round 2 (Coach review): 34 tests, 12/12 new mutants killed (incl. graceful TERM
  period and the already-reaped edge case).
- Lessons from the first live runs: dash (Ubuntu's `sh`) rejects `kill -- -PGID` (use `kill -TERM -PGID`); YAML
  plain scalars must not contain `: ` (a workflow-file error shows only as an instant failed run — dispatching the
  workflow returns the real message with the line number).
- `.github/workflows/selftest.yml`: two live sessions at the same time (runner + example profile + caller setup;
  `python:3.12-slim` container), each driven over git by `tests/driver.py` like an agent (incl. "cancelled command
  is really gone", "checkout stores no token", "container cannot see the worker's git dir"); then branches deleted.
  First fully green run: 47354395638 (round trips 5–11 s).

Round 3 (GUI + private source): 38 unit tests; live self-test run 47373841009 green 7/7. Lessons from the live runs:
openbox exits on GitHub runners unless started with `--sm-disable` (no WM → "_NET_ACTIVE_WINDOW not supported");
shells retitle xterm windows (D20). The private-source job proves refusal in a public repo and a read-only clone
with no token in `.git/config` (with `gh` faked to report private).

## Open

- MCP image return mode so LLM clients see screenshots directly (custom GitHub MCP `read_file_any_size`).
- Live remote desktop (noVNC behind a password / tunnel) — only for private repos.
- Private source not yet run against the real SCL repo (needs Deepesh's PAT + repo name).

- OpenLane integration (CUSTOMIZE.md plan) — second step, with the Coach.
- tmate SSH not yet tested live (needs an SSH key on Deepesh's GitHub account).
- Self-hosted machine: `LocalTransport` / git transport work anywhere with Python + git; no workflow for it yet.
