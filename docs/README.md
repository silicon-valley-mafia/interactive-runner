# Interactive runner — documentation

A **general-purpose interactive worker** on a GitHub-hosted runner. A session keeps a runner up and
runs the commands that a person or an AI agent commits to a **session branch**; output is committed back.
Nothing here is tool-specific: tools (e.g. OpenLane) are added by **profiles / hooks** on top.

```
 agent / person                          GitHub-hosted runner (one job = one session)
 ─────────────────                       ──────────────────────────────────────────────
 commit cmd/001-x.sh  ─┐                 ┌─ worker/irun.py polls the branch every N s
                       ├─ branch irun/<session> ─┤  runs the command (host or container,
 read out/001-x.txt  ◄─┘                 └─ via profile / exec hook) and commits out/, files/, status.json
```

| layer | what | where |
|---|---|---|
| 1. worker (generic) | session loop, protocol, limits, container, SSH, virtual screen (GUI), private source | `worker/`, `.github/workflows/session.yml` |
| 2. customization | profile (`setup.sh` + `exec.sh`), caller setup / exec hook, image | `profiles/`, caller repo |
| 3. integration | a tool's profile + a design repo that starts sessions with it (OpenLane 1 = built) | `profiles/openlane1`, design repos |

## Documents

| file | read it for |
|---|---|
| [USAGE.md](USAGE.md) | starting a session (Actions tab, agent via MCP, other repos), several sessions at once |
| [PROTOCOL.md](PROTOCOL.md) | the exact branch protocol: cmd/ ctl/ out/ files/ status.json |
| [GUI.md](GUI.md) | `gui: true`: screenshots, keys, mouse, Alt+Tab, windows — for people, LLMs and agents |
| [CUSTOMIZE.md](CUSTOMIZE.md) | profiles, setup scripts, exec hooks, images — how to add a tool (OpenLane requirements R1–R8) |
| [OPENLANE.md](OPENLANE.md) | `profile: openlane1` — OpenLane 1 step by step with resume, metrics, layout pictures, KLayout DRC, save / restore |
| [BROWSER.md](BROWSER.md) | `profile: browser` — browser checks as a JSON step list (open, tap, fill, screenshot, expect), phone emulation |
| [LIMITS.md](LIMITS.md) | runner sizes, time limits, costs, GitHub terms, security |
| [DESIGN.md](DESIGN.md) | architecture, decisions, tests, open items |

## Status (2026-12-05)

- Worker built and **verified live**: 26 unit tests, 18/18 mutants killed; self-test run 47354395638 = two sessions
  at the same time (runner + example profile, and `python:3.12-slim` container), each driven over git by a client
  job like an agent — all checks PASS, command round trip 5–11 s.
- Profiles: `example`, and since 2026-12-04 **`openlane1`** (OPENLANE.md) — R1–R8 built, live-verified on the
  counter design and part of the self-test (third live session); merged 2026-12-05 (PR #1), self-test on main
  run 47460069787 green 9/9. OpenLane 1 only — no `openlane2` / LibreLane profile (owner decision 2026-12-05).
- Round 3 (2026-12-04): **GUI** (virtual screen, `.gui` command files, `irun-gui`; GUI.md) and **private source**
  (`private_repo` + `private_token`: a licensed kit cloned read-only, only in private repos; USAGE.md §6).
  Self-test run 47373841009 green 7/7 (38 unit tests; live Alt+Tab, click, typing, screenshots, container display,
  private-source refusal + read-only token-free clone).
