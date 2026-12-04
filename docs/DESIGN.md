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
| host glue | `worker/ir.sh` | profile loading, container start/stop, tmate SSH |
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

## Open

- OpenLane integration (CUSTOMIZE.md plan) — second step, with the Coach.
- tmate SSH not yet tested live (needs an SSH key on Deepesh's GitHub account).
- Self-hosted machine: `LocalTransport` / git transport work anywhere with Python + git; no workflow for it yet.
