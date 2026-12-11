# Privacy: public, but not permanently

Sessions run in this **public** repo, because Actions minutes are free in public repos (private repos spend the
account's monthly allowance). Owner decision 2026-12-11: that is fine as long as private material is public only
**temporarily** - session branches and logs may exist for a while and are then deleted.

## Rules for agents

1. **Never commit private files to `main`** (or any normal branch) of a public repo. Send them on the session branch:
   commit them under **`in/`** on `irun/<session>`, e.g. `in/alu.v`, `in/alu_tb.v` (sub-folders allowed). Before
   every command the runner copies `in/` into the work directory, so `sim run alu.v alu_tb.v` just works.
   Start such sessions with `workdir: .` or an empty folder, and commit `in/` files together with (or before) the
   `cmd/` file that uses them.
2. Read what you need (`out/`, `files/`), then commit `ctl/STOP` and **delete the branch**.
3. Do not put secrets, tokens or licensed kits (PDK) in `in/` - those never go public, not even briefly
   (a licensed kit uses `private_repo` and a private repo, USAGE.md section 6).

## What is public, and for how long

| what | visible | removed by |
|---|---|---|
| session branch `irun/<session>` (`in/`, `cmd/`, `out/`, `files/`, `status.json`) | while it exists | the agent (delete branch), else `cleanup.yml`: 1 h after the session ended, at most 7 h |
| job log of the session run | command names, exit codes, timings only - never command output | `cleanup.yml` deletes completed session runs after 1 h |
| run summary | session name + a reminder that the repo is public | with the run |

`cleanup.yml` runs every hour (manual run: `ended_hours`, `max_age_hours`, `dry_run`).

Limit: GitHub keeps the commits of a deleted branch for a while, reachable only by their exact commit id (for
someone who saw it while the branch existed). That is the "temporarily public" the owner accepted; anything that must
never be public at all does not belong in a public session.

## If something must never be public

A private repo works the same way (copy `templates/interactive.yml`, uncomment `require_private: true`, which refuses
to start if the repo is not private), but it **costs Actions minutes** - only on the owner's explicit request.
`silicon-valley-mafia/irun-private` is set up for that and is not used by default.
