# Using the interactive runner

## 1. Start a session

**In this repo (quick tests):** Actions → "Start a session" → Run workflow. Commands then run in a checkout of
interactive-runner itself.

**In your own repo (normal case — commands see your files):**
1. Copy [`templates/interactive.yml`](../templates/interactive.yml) to `.github/workflows/interactive.yml`.
2. Start it from the Actions tab, or let an agent start it (below).
3. Optional: `profile`, `setup`, `exec_hook`, `image` (see [CUSTOMIZE.md](CUSTOMIZE.md)).

The session branch is created in the repo that runs the workflow, so a private repo's commands and outputs stay private.

## 2. Drive it as an agent (custom GitHub MCP, account silicon-valley-mafia)

| step | tool call |
|---|---|
| start | `actions_run_trigger` `run_workflow`, workflow `interactive.yml` (or `start.yml` here), ref `main`, inputs `{"session": "dbg-1"}` |
| wait until ready | `read_file_any_size` path `status.json`, ref `irun/dbg-1` → `"state": "ready"` (branch appears after ~1–2 min) |
| run a command | `commit_files` branch `irun/dbg-1`, file `cmd/001-check.sh` |
| get the result | poll `read_file_any_size` `out/001-check.json` (exists = done), then `out/001-check.txt` |
| long command | read `out/<name>.txt` while it runs (refreshed every `live_output_seconds`) |
| get a file | the command copies it to `$IR_FILES/`; read `files/<name>/<file>` |
| more time | `commit_files` `ctl/extend-1` with content `60` |
| cancel | `commit_files` `ctl/cancel-<name>` (empty) |
| end | `commit_files` `ctl/STOP` (empty) → `status.json` `"state": "ended"`; then `delete_branch` `irun/dbg-1` |

Tips: put several steps in one command file when you don't need to look in between (each round trip costs
~10–20 s). Use `set -e` in `.sh` files if a failed step should stop the rest. Many commands can be committed at
once — they run in name order.

## 3. Drive it as a person

- Same branch protocol through the GitHub web editor (add file → `cmd/001-x.sh`).
- Or SSH: start with `ssh: true` (needs an SSH key on your GitHub account, github.com/settings/keys). The
  `ssh …@…tmate.io` line is in the job summary and `status.json`; `irun-shell` opens the same shell the
  commands use (inside the container if there is one).

## 3a. Graphical programs

Start with `gui: true` to get a virtual screen; commit `cmd/<name>.gui` files (keys, mouse, Alt+Tab, `run`, …)
and read the screenshot `files/<name>/screen.png`. Full guide: [GUI.md](GUI.md).

## 4. Several sessions at once

Each session is its own job and branch, so sessions are independent: give each one a different `session` name
(e.g. `coach-a`, `coach-b`). Two sessions with the **same** name are refused while the first is alive.
Limits: GitHub Free allows 20 concurrent jobs per account (all repos); minutes are free on public repos,
2,000 min/month on private repos (both sessions count).

## 5. Ending and cleanup

Sessions end by themselves (idle 30 min by default, or `session_minutes`). Delete finished `irun/*` branches
when you no longer need their outputs. The self-test deletes its own branches.

## 6. Private source (licensed kits, e.g. SCL)

A kit that may be used but not redistributed stays in its own **private** repo and is cloned into the session at
run time, read-only. One-time setup by the kit owner:

1. GitHub → Settings → Developer settings → Fine-grained tokens → Generate: **Repository access** = only the kit
   repo, **Permissions** → Contents = **Read-only** (nothing else). Pick an expiry you are happy to renew.
2. In the **private** repo that runs the sessions (the design repo): Settings → Secrets and variables → Actions →
   New repository secret, e.g. `KIT_PAT` = the token.
3. In its `.github/workflows/interactive.yml` (from templates/):

```yaml
    with:
      private_repo: owner/kit-repo      # private_ref: v1 (optional branch/tag)
    secrets:
      private_token: ${{ secrets.KIT_PAT }}
```

The session then has `$IR_PRIVATE_DIR` (read-only checkout, also mounted read-only into a container at the same
path) and `$IR_PRIVATE_COMMIT`; `status.json` → `private_source` shows repo + commit. Rules enforced by the runner:

- **Refused unless the repo running the session is private** (outputs are committed to its branch).
- The token is used for the clone only: not written to `.git/config`, removed from every command's environment,
  masked in logs.
- Kit/layout file types are never exported to `files/` (deny-list, PROTOCOL.md), and neither is any file identical
  to a kit file (sha256 match, any name). Don't `cat` kit files into output — `out/<name>.txt` is not filtered.
- Private repos run on the smaller runner (2 CPU / 8 GB) and use the 2,000 Actions minutes/month of GitHub Free:
  keep kit sessions short (save/restore the design database between sessions) and do open-PDK (sky130) learning
  work in a public repo.
