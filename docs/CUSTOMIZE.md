# Customizing: profiles, setup scripts, exec hooks, images

The worker is generic. Everything tool-specific plugs in through four hooks, applied in this order:

| # | hook | input | runs | typical use |
|---|---|---|---|---|
| 1 | profile setup | `profile: <name>` → `profiles/<name>/setup.sh` | once, on the runner, before the session | install a tool, pull its image, download a PDK, export settings |
| 2 | caller setup | `setup: path/in/your/repo.sh` | once, after 1 | project-specific preparation |
| 3 | image | `image:` (or `IR_IMAGE` exported by 1/2) | one long-lived container for the whole session | run all commands inside a tool image; state inside it persists |
| 4 | exec hook | `exec_hook:` (yours) or `profiles/<name>/exec.sh` | for **every** command: `bash <hook> <command file>` | run commands through the tool's own wrapper |

Without any of them, commands run directly on the runner (Ubuntu, with sudo).

## Setup scripts (1, 2)

Run with bash in the caller checkout. To pass settings on, append `NAME=value` lines to `$GITHUB_ENV`:

```bash
# profiles/mytool/setup.sh
pip install --quiet mytool==1.2
echo "IR_IMAGE=ghcr.io/me/mytool:1.2" >> "$GITHUB_ENV"     # switch to container mode
echo "IR_MYTOOL_HOME=/opt/mytool"     >> "$GITHUB_ENV"     # every IR_* reaches commands (also in the container)
```

Settings a setup script may override this way: `IR_IMAGE`, `IR_CONTAINER_OPTIONS`, `IR_CONTAINER_USER`,
`IR_SESSION_MINUTES`, `IR_IDLE_MINUTES`, `IR_CMD_TIMEOUT`, `IR_POLL_S`, `IR_LIVE_S`, `IR_OUT_MAX_KB`, `IR_EXEC_HOOK`.

## Image (3)

`docker run -d … sleep infinity` once; each command = `docker exec -w <workdir>`. The repo checkout and the
runner temp dir are mounted at the **same paths** inside, so `$IR_FILES`, `$IR_ENV` and your files just work.
`container_options` adds mounts/env; `container_user` picks the user (default: the image's, usually root — files
it creates in the checkout are then root-owned). Images without bash can use `.py` or `#!` commands.

## Exec hook (4)

Called as `bash <hook> <command file>` with the command's environment; its output and exit code become the
command's. To add something around the normal behaviour, end with:

```bash
exec python3 "$IR_HOME/worker/irun.py" --exec-default "$1"
```

(`--exec-default` = host or container execution with `$IR_ENV` sourcing — see `profiles/example/exec.sh`.)
A caller `exec_hook` replaces the profile's.

## Writing a profile

```
profiles/<name>/
  setup.sh    optional
  exec.sh     optional
```

Add a row to `profiles/README.md`, and a self-test job (copy the `host` + `host-client` pair in
`.github/workflows/selftest.yml`, with a driver suite that checks the tool).

## OpenLane integration (`openlane1` built 2026-12-04 — [OPENLANE.md](OPENLANE.md); `openlane2` next)

Goal: replace openlane-actions' own session loop with this worker, keeping its flow steps.

| piece | OpenLane 1 (default) | OpenLane 2 / LibreLane |
|---|---|---|
| setup.sh | `make get-openlane` + `make pdk` (pinned ref), copy the design to `designs/<name>` | `pip install openlane==…`, pre-fetch PDK with the job token |
| image | none (OL1's own Makefile starts its container per command) | `IR_IMAGE=ghcr.io/efabless/openlane2:<ver>` + PDK mount via `IR_CONTAINER_OPTIONS` |
| exec.sh | `make -f Makefile -f ci.mk ci_exec` with `CI_CMD` (no `-ti`) | default (`--exec-default`) |
| workdir | `/openlane/designs/<name>` inside | the design dir |

**Decided (Coach review, 2026-12-04):** the profiles live **here** (`profiles/openlane1`, `profiles/openlane2`), so
every session — including a second Coach session — just sets `profile: openlane1`. `openlane-actions` stays the batch
"full flow + metrics" repo and should call the same profile so the two cannot drift. OpenLane 1 stays the default.

Requirements for the OpenLane profiles (from the review):

| # | requirement |
|---|---|
| R1 | PDK from outside the repo: open PDKs via ciel/volare; licensed kits via a secret / private source at run time, never committed (see LIMITS.md). **Built (round 3):** `private_repo` + `private_token` → `$IR_PRIVATE_DIR` read-only (USAGE.md §6); the OpenLane profile points the PDK root at it |
| R2 | step-by-step flow control (prep → synthesis → floorplan → …) via `flow.tcl -interactive` |
| R3 | save / restore state (e.g. OpenROAD `.odb` + run folder to the artifact) so a 6-h job limit does not lose progress |
| R4 | standard exports per step: metrics, DRC count, setup/hold slack, cell count; GDS/DEF as artifact with sha256 |
| R5 | a rendered layout PNG per stage (KLayout batch) — viewable from chat, unlike GDS |
| R6 | KLayout DRC as a selectable signoff step (router DRC = 0 is not signoff) |
| R7 | learning log per command: command, exit, key log lines, run time (not full logs) |
| R8 | watch memory: report peak RSS / session peaks (done in the worker) |

How `openlane1` meets them (details and measured numbers in [OPENLANE.md](OPENLANE.md)):

| # | built as | verified |
|---|---|---|
| R1 | `make pdk` (ciel) for open PDKs; `IR_OL_PDK_FROM_PRIVATE` points `PDK_ROOT` at the read-only private source | open PDK live; private kit untested (no kit yet) |
| R2 | `ol step <stage>…` — OpenLane's own interactive commands, one stage list | live + self-test |
| R3 | state saved after every stage, resumed by the next process; `ol save` / `ol restore` for a later session | live + self-test (save → delete → restore → step) |
| R4 | `metrics.json` after every step: DRC / LVS / antenna, setup + hold slack, cells, area; sha256 of final GDS / DEF / netlists | live + self-test |
| R5 | KLayout batch PNG per step + caption with % drawn (empty render = warning) | live + self-test |
| R6 | `ol kdrc` / stage `kdrc`: the PDK's full `sky130A_mr.drc` on the signoff GDS | live + self-test incl. negative control |
| R7 | `learn.md`: command, exit, seconds, key lines of every command | live + self-test |
| R8 | worker `status.json` resources | worker self-test |

The image-per-command design above was replaced: OpenLane 1 also runs in ONE long-lived container (same mounts /
user as `make mount`), because the run state then stays put between commands. The `ci.mk` exec route of
openlane-actions is no longer needed here.
