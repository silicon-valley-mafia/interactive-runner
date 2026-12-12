# Interactive runner session `keep161-1`

Commit a script to `cmd/` and the runner runs it within ~10 s.
Protocol: https://github.com/silicon-valley-mafia/interactive-runner/blob/main/docs/PROTOCOL.md

| path | written by | meaning |
|---|---|---|
| `cmd/<name>.sh` / `.py` / any executable | you | runs once, in sorted order, cwd = `/home/runner/work/interactive-runner/interactive-runner` |
| `out/<name>.txt` | runner | output (refreshed every 60 s while running) |
| `out/<name>.json` | runner | exit, seconds, timed_out, cancelled, files |
| `files/<name>/` | runner | files the command copied into `$IR_FILES` |
| `ctl/STOP` | you | end the session |
| `ctl/cancel-<name>` | you | stop the running command |
| `ctl/extend-<anything>` | you | content = extra minutes |
| `status.json` | runner | state, deadline, running command |

`.sh` commands source `$IR_ENV` first: `echo 'export X=1' >> "$IR_ENV"` keeps X for later commands.
