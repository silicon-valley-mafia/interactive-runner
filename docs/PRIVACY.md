# Privacy: public vs private sessions

A session's branch `irun/<session>` (your `cmd/` files, `out/` results, `files/` exports, `status.json`) is created
in the repo that **starts** the session. So the rule is simple:

| started from | who can read commands / outputs / exported files | use for |
|---|---|---|
| a **public** repo (e.g. `interactive-runner` itself, `start.yml`) | anyone, while the branch exists; a deleted branch's commits stay reachable for anyone who has the commit id | public examples, tests, textbook exercises you don't mind publishing |
| a **private** repo (copy `templates/interactive.yml`) | only people with access to that repo | your own designs, internship / company work, anything not meant to be published |

What is **not** exposed even in a public repo: the job log shows only command names, exit codes and timings (not
command output); secrets are masked; a `private_repo` kit is refused in public repos (USAGE.md section 6).

## Private designs: start from a private repo

1. Use a private repo you own (e.g. `irun-private`, or your project repo) and copy `templates/interactive.yml` to
   `.github/workflows/interactive.yml`.
2. Uncomment `require_private: true`. The session then **refuses to start** if the repo is not private (or its
   visibility cannot be read) - so making the repo public later cannot silently leak new sessions.
3. Put the design in that repo (e.g. `designs/<name>/`) and start with `workdir: designs/<name>`.

The tools (profiles, worker) are still loaded from this public repo; only your files and results stay private.
Cost: GitHub Actions minutes in private repos count against the account's monthly allowance (public repos are free);
sessions end on `ctl/STOP`, idle time or `session_minutes`, so stop them when done.

## Public sessions: not kept

- Every session started in a public repo prints a warning (job log + run summary) saying so.
- `cleanup.yml` here runs every 6 h and deletes `irun/*` branches whose last commit is older than 12 h.
- Agents should still end with `ctl/STOP` and delete the branch themselves (PROTOCOL.md).
- Workflow runs (logs) are pruned by the owner's housekeeping (newest 30 kept).

## Other public repos

`openlane-actions`, `openlane-8bit-counter`, `openlane-alu8` are public: their runs and uploaded artifacts are public
too. Run private designs through a private repo that calls the same flows.
