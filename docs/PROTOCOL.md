# Session branch protocol (schema 1)

One session = one branch `irun/<session>` (prefix configurable) in the repo whose workflow started it.
The branch is an orphan branch holding only control files; the code stays on your normal branches.

## Who writes what

| path | writer | meaning |
|---|---|---|
| `cmd/<name>.<ext>` | client | a command. Runs **once**, in **sorted file-name order** (use `001-`, `002-` …) |
| `ctl/STOP` | client | end the session (a running command is stopped too) |
| `ctl/cancel-<name>` | client | stop the running command `<name>` |
| `ctl/extend-<anything>` | client | file content = extra minutes (default 30, max 360 per file); each file counts once; capped by the job limit |
| `out/<name>.txt` | runner | stdout + stderr (last `output_max_kb`, default 1 MB). `[running]` at start, refreshed every `live_output_seconds` while running |
| `out/<name>.json` | runner | result — appears when the command is finished (see below) |
| `files/<name>/…` | runner | copies of files the command put in `$IR_FILES` (≤ 5 MB each, ≤ 25 MB per command; PDK/foundry/layout file types are never copied, see below) |
| `status.json` | runner | session state (below) |
| `README.md` | runner | short version of this page |

The client only writes `cmd/` and `ctl/`, the runner only the rest, so concurrent pushes never conflict
(each side rebases and retries).

## Command files

- Name: `A-Z a-z 0-9 . _ -`, starts with a letter or digit, ≤ 100 chars. `<name>` = file name without the last
  extension (`001-synth.sh` → `001-synth`). Two files with the same `<name>` → the second gets `out/<name>.dup.json`
  with an `error`; bad names get `out/<sanitized>.rejected.json`.
- Interpreter by extension: `.sh`/`.bash` → bash, `.py` → python3, `.tcl` → tclsh, `.pl` → perl, `.gui` → GUI
  actions (needs `gui: true`; always on the runner, never through the exec hook; ends with
  `files/<name>/screen.png` — see GUI.md); anything else is executed directly (needs a `#!` line).
- Working directory: the session `workdir` (default: the checked-out repo). Files persist between commands.
- `$IR_ENV` is sourced before **every** command (any type): `echo 'export X=1' >> "$IR_ENV"` keeps `X` for later
  commands. Use POSIX `export NAME=value` lines.
- Environment: `IR_CMD_NAME`, `IR_CMD_FILE`, `IR_FILES`, `IR_ENV`, `IR_WORKDIR`, `IR_SESSION`, `IR_STATE` and every
  other `IR_*` setting. The job token (`GH_TOKEN`, `GITHUB_TOKEN`, runtime tokens) and `PRIVATE_TOKEN` are **removed**.
  With `gui: true`: `DISPLAY`, `IR_GUI=on`, `IR_GUI_SIZE`, and `irun-gui` on the `PATH`. With `private_repo`:
  `IR_PRIVATE_DIR` (read-only checkout), `IR_PRIVATE_COMMIT`.
- A command that was already answered (`out/<name>.json` exists) is never run again — also after a resume.

## `out/<name>.json`

```json
{"name": "001-synth", "file": "001-synth.sh", "exit": 0, "seconds": 12.4,
 "started": "2026-12-04T14:00:00Z", "finished": "2026-12-04T14:00:12Z",
 "timed_out": false, "cancelled": false, "output_bytes": 5310, "output_truncated": false, "peak_rss_mb": 412.3,
 "files": [{"path": "report.txt", "bytes": 120, "sha256": "…"},
           {"path": "top.gds", "bytes": 9000000, "sha256": "…", "skipped": "denied (PDK/foundry or layout file type; see IR_FILES_DENY)"},
           {"path": "big.log", "bytes": 9000000, "sha256": "…", "skipped": "too large"}]}
```

- `sha256` + `bytes` are given for **every** file, also skipped ones, so a client can verify a copy fetched another way
  (artifact, chunked read) without reading the bytes through a chat.
- `peak_rss_mb`: peak memory of the command (largest process of its tree). `null` in container mode — use
  `status.json` → `resources.mem_used_peak_gb` there.
- **Deny-list:** files whose name matches `IR_FILES_DENY` are never committed (default: PDK / foundry kit and layout
  types — `*.lib *.lef *.tlef *.gds* *.oas *.mag *.spice *.cdl` KLayout/Magic/Calibre rule and tech files
  (`*.lyp *.lyt *.lydrc *.lylvs *.drc *.lvs *.rul *.rules *.tech *.tf`), extraction decks, `*.db *.odb *.def`).
  Many foundry licences forbid redistribution, and a commit to a public repo is redistribution. Layouts and
  databases belong in the job artifact instead. Set `IR_FILES_DENY=none` only for open PDK work where you want them.
- **Private-source copies:** with `private_repo`, every kit file is hashed at clone time (`IR_PRIVATE_HASHES`); an
  exported file whose sha256 equals any kit file is never committed, whatever its name or extension (e.g. a Verilog
  cell model copied as `cells.v`): `"skipped": "denied (identical to a private-source file)"`. Edited or partial
  copies are not caught — and nothing stops a command from printing kit text into `out/<name>.txt`.

Rejected files: `{"name", "file", "exit": null, "error", "finished"}`.
A timed-out or cancelled command has `"timed_out"`/`"cancelled": true` and the kill signal's exit code: `-15` on the
runner, `143` (128 + 15) in container mode. Its whole process group is stopped (also inside the container).

## `status.json`

```json
{"schema": 1, "session": "debug-1", "branch": "irun/debug-1", "state": "ready",
 "reason": null, "run": "https://github.com/o/r/actions/runs/1", "profile": null, "image": null,
 "workdir": "/home/runner/work/r/r", "started": "…", "ends_by": "…", "idle_ends_by": "…",
 "poll_seconds": 10, "live_output_seconds": 60, "command_timeout_s": 1800,
 "commands": {"done": 3, "running": null, "last": "003-x"},
 "ssh": null, "runner": {"os": "linux", "cpus": 4, "mem_gb": 15.6, "disk_free_gb": 86.8},
 "resources": {"mem_used_peak_gb": 2.4, "disk_free_min_gb": 80.1},
 "gui": {"display": ":99", "size": "1600x1000x24"},
 "private_source": {"repo": "owner/kit", "commit": "…", "dir": "…"}, "updated": "…"}
```

`gui` / `private_source` are `null` when not used.

`resources` = session peaks sampled every ~0.2 s while a command runs (whole machine, so container commands count):
use it to spot memory pressure early (an out-of-memory kill shows up as exit `-9`/`137`).

`state`: `ready` (waiting) → `running` (a command runs) → `ended` (`reason`: `STOP`, `time limit`, `idle for N min`).
`updated` is refreshed at least every 5 min (heartbeat) and on every change. If `updated` is much older than that
and `state` is not `ended`, the job died (cancelled / out of time): start a new session.

## Timing

- A new command is picked up within `poll_seconds` (default 10) — round trip ≈ 10–20 s + the command's run time.
- After the session starts it is `ready` within ~1–2 min (runner start + checkout + setup + image pull).
- Session ends at the first of: `ctl/STOP`, `session_minutes` (+ extensions), `idle_minutes` without commands
  (default 30; 0 = off), the job limit minus 10 min.

## Resume and reuse

Starting a session with a name whose branch already exists **resumes** it: answered commands are skipped,
old `STOP` and `extend` files are ignored. The new runner is a fresh machine — files from the old session's
workdir are gone (commit what you need via `$IR_FILES`). If the old session is still alive (`state` ready/running
and `updated` < 15 min ago) the new one refuses to start ("still served by another runner").

## Input files: `in/` (since 2026-12-11)

Files committed under `in/` on the session branch are copied into the work directory (sub-folders kept, overwriting)
before **every** command; symlinks are ignored. Use it for files that must not land on `main` of a public repo
(docs/PRIVACY.md): commit `in/...` together with the `cmd/` file that needs them. The job log shows
`in/: N file(s) copied to the work directory`.
