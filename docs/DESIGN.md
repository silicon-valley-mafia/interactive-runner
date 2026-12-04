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

## Tests

- `tests/test_irun.py`: 23 unit tests with `LocalTransport` (order, exit codes, env persistence, token hidden,
  timeout kills the process tree, cancel, live output, idle/time limit/extend/hard cap, names, file caps,
  exec hooks incl. `--exec-default`, resume, busy guard, container argv). Mutation check: 12/12 killed.
- `.github/workflows/selftest.yml`: two live sessions at the same time (runner + example profile + caller setup;
  `python:3.12-slim` container), each driven over git by `tests/driver.py` like an agent; then branches deleted.

## Open

- OpenLane integration (CUSTOMIZE.md plan) — second step, with the Coach.
- tmate SSH not yet tested live (needs an SSH key on Deepesh's GitHub account).
- Self-hosted machine: `LocalTransport` / git transport work anywhere with Python + git; no workflow for it yet.
