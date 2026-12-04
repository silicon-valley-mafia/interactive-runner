# Limits, costs, terms, security

## GitHub-hosted runner (ubuntu-latest)

| repo | CPU | RAM | free disk | minutes |
|---|---|---|---|---|
| public | 4 | 16 GB | **~87 GB** (measured 2026-12-04: 145 GB disk, 58 GB used) | free |
| private (GitHub Free) | 2 | 8 GB | not measured yet (GitHub documents 14 GB SSD) | 2,000 / month, shared by all private repos |

Read the real values of a session from `status.json` → `runner` (cpus, mem_gb, disk_free_gb).

- One job (= one session) lasts at most **6 h** (`timeout_minutes` default 350; the worker stops 10 min earlier).
- Up to 20 concurrent jobs per account on GitHub Free.
- Artifacts: 500 MB storage on private repos (GitHub Free).
- A session that is idle still uses minutes → `idle_minutes` (default 30) ends it.

## Worker limits (inputs)

| input | default |
|---|---|
| `command_timeout_s` | 1800 per command |
| `output_max_kb` | 1024 (tail kept) |
| file export | ≤ 5 MB per file, ≤ 25 MB per command (`IR_FILE_MAX_KB`, `IR_FILES_TOTAL_MB`) |
| `ctl/extend-*` | ≤ 360 min per file, never beyond the job limit |

Every command produces 2–4 commits on the session branch (more with live output). Delete old session branches.

## GitHub terms

GitHub Actions may be used for the repository's own software work: building, testing, running and debugging
the project (e.g. a chip design's flow). It must **not** be used as a general-purpose remote computer unrelated
to the repo, for crypto mining, or to serve a public service. Run sessions **in the project's own repo**
(templates/interactive.yml), for that project's work.

## PDKs and foundry kits (licences)

Open PDKs (sky130, gf180) may be used anywhere. **Licensed foundry kits** usually allow use but forbid
redistribution — committing their files (LEF, Liberty, GDS, rule decks) to any repo, or uploading them as a
public artifact or in a public log, can break the licence. Rules:

- Never put a licensed kit in a **public** repo. Keep it in its own private repo and bring it in at run time with
  `private_repo` + `private_token` (USAGE.md §6): read-only clone, token not stored.
- Run licensed-kit sessions only from a **private** repo — `private_repo` is refused otherwise.
- Screenshots (`gui: true`) are outputs too: a layout shown on screen is in the PNG. Same rule.
- The runner's deny-list (`IR_FILES_DENY`, PROTOCOL.md) blocks kit/layout file types from `files/` by default;
  it cannot stop a command from printing a file's contents to `out/<name>.txt` — don't `cat` kit files.

## Security

- Whoever can push to the session branch can run commands on the runner. On a public repo that is only people
  with write access, but **outputs are public** — never print secrets. Use a private repo for private work.
- The job token is removed from every command's environment and checkouts don't store it (`persist-credentials: false`).
  In **container mode** commands cannot reach it at all (only the workspace and the session state dir are mounted).
  On the **host** this is best-effort: commands run as the same user as the worker, which keeps the token in its own
  git config, so a determined command could find it. The token only has the caller's permissions (`contents: write`)
  and expires when the job ends. Use container mode when commands are not fully trusted.
- The caller decides permissions (`contents: write` is all the worker needs). Don't pass extra secrets into
  sessions unless a command really needs them (they would be readable by every command).
- SSH (tmate) only accepts the SSH keys published on the starting user's GitHub account.
