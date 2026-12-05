# OpenLane 1 on the interactive runner (`profile: openlane1`)

The **customization layer** for OpenLane 1 — the only OpenLane flavour supported here (owner decision
2026-12-05: no OpenLane 2 / LibreLane profile). The worker stays
generic ([README.md](README.md)); this profile only adds the tool:

| piece | file | what it does |
|---|---|---|
| setup | `profiles/openlane1/setup.sh` | OpenLane 1 at a pinned commit, PDK via its own `make pdk` (ciel) or a private source, one long-lived OpenLane container with the same mounts / user as OpenLane's `make mount` |
| exec hook | `profiles/openlane1/exec.sh` | puts `ol` on PATH, runs the command in the container, writes the learning log |
| helper | `profiles/openlane1/bin/ol` | step-by-step flow with resume, metrics, pictures, KLayout DRC, save / restore |
| scripts | `metrics.py`, `render.py`, `pngstat.py`, `learn.py` | numbers, KLayout batch PNG, picture caption, learning log |

## 1. Start a session

In this repo (Actions → *Start a session*, or an agent with `actions_run_trigger`):

```
workflow start.yml   inputs: profile=openlane1  workdir=examples/counter_ol1  session=<name>
```

From a design repo (copy `templates/interactive.yml`, then set):

```yaml
    with:
      profile: openlane1
      workdir: designs/my_block        # the design folder: config.json / config.tcl + src/
      command_timeout_s: 3000          # flow stages take minutes, not seconds
      artifact_paths: designs/my_block/ol-save   # keep `ol save` archives after the job
```

Setup takes about 3–5 minutes (OpenLane image ≈ 3 GB + sky130A PDK). Then `status.json` says `ready`.
Optional per-design settings: `<design>/irun-openlane.env`, lines `NAME=value`, only `IR_OL…` names are read:

| setting | default | meaning |
|---|---|---|
| `IR_OL_PDK` | `sky130A` | PDK variant |
| `IR_OL1_REF` | `ff5509f6…` (v1.0.2) | OpenLane 1 commit; the image tag follows it |
| `IR_OL_TAG` | session name | run tag → `<design>/runs/<tag>` |
| `IR_OL_PDK_FROM_PRIVATE` | – | use the private source (`private_repo`) as `PDK_ROOT`; value = sub-folder (`.` = top). **Not tested with a real kit yet** |

## 2. Commands (`ol …`, inside every `cmd/*.sh`)

| command | does |
|---|---|
| `ol info` | tool / PDK / design / run and the stages done so far |
| `ol step <stage>…` | runs stages on the run and **resumes** the saved state (every command is a new process) |
| `ol step … -- K=V,K2=V2` | same, with OpenLane variable overrides; they are kept for later steps of this run (`runs/<tag>/ol-overrides.txt`, applied after config.json, so they win) until `ol new`; `ol info` lists them |
| `ol new` | throws the run away and starts again |
| `ol flow [flow.tcl args]` | the classic full flow in one go (overwrites the run) |
| `ol tcl <file.tcl>` | your own OpenLane interactive script (start it with `package require openlane`) |
| `ol metrics` | key numbers → output + `files/<cmd>/metrics.json` |
| `ol shot [name] [file]` | PNG of the newest layout → `files/<cmd>/<name>.png` with a caption |
| `ol kdrc` | KLayout signoff DRC with the PDK's deck (`OL_KDRC_GDS=<file>` to check another GDS) |
| `ol save` / `ol restore <tar.gz>` | pack / unpack the run (see §5) |

Stages, in order: `synth floorplan place cts route sta gds lvs drc antenna report kdrc`;
`all` = every stage, `signoff` = `sta gds lvs drc antenna report kdrc`.
After every `ol step`, `ol metrics` and `ol shot <last stage>` run by themselves (`OL_AUTO=0` turns that off).

A typical agent loop:

```
cmd/001-front.sh     ol step synth floorplan
cmd/002-back.sh      ol step place cts route          # read files/002-back/metrics.json + route.png caption
cmd/003-tweak.sh     ol step place -- PL_TARGET_DENSITY=0.6   # or edit config.json, then step again
cmd/004-signoff.sh   ol step signoff
```

Edits to `config.json` between steps take effect: the design config is read again after the saved state.
Re-running a stage runs it again on the current layout (it does not roll back later stages) — for a clean
retry use `ol new` or another `IR_OL_TAG`.

## 3. What every command returns

| where | what |
|---|---|
| `out/<cmd>.txt` | the live log (OpenLane's `[STEP n]` lines appear while the step runs) |
| `files/<cmd>/metrics.json` | `summary` (status, cells, area, router / Magic DRC, LVS, antenna, WNS / TNS, clock, wire length, memory, runtime), `sta` (**setup and hold worst slack** from the newest STA report), `kdrc` (count + per rule), `artifacts` (final GDS / DEF / netlists with **bytes + sha256**), `stages_done`, the full `metrics_csv` row |
| `files/<cmd>/<stage>.png` | layout picture (R5): DEF before `gds`, the signoff GDS from `gds` on |
| caption line `picture: … (1200x1200, 18.5% drawn, 10 colours)` | for agents that cannot view images: an empty render shows as `0.x% drawn` plus a warning |
| `files/<cmd>/learn.md` | learning log (R7): every command of the session so far — command, exit, seconds, key lines |
| `files/<cmd>/kdrc.txt` | KLayout DRC summary per rule (after `kdrc`) |
| `status.json` `resources` | session memory peak / lowest free disk (R8) |

Layouts (`.gds .def .lef .lib .mag .spice …`) are **never** committed to the branch (worker deny-list; with a
private kit also any byte-identical copy of a kit file). They stay in the run folder; keep them with
`artifact_paths` (job artifact) — `metrics.json` lists their sha256 so a downloaded copy can be checked.
OpenLane's `metrics.csv` is used only after the `report` stage; before it the summary says `in progress`
(OpenLane itself would report `flow_exceptional_failure` mid-run).

## 4. KLayout signoff DRC (R6)

At this OpenLane 1 version `RUN_KLAYOUT_DRC` is skipped for sky130A (no `KLAYOUT_DRC_TECH_SCRIPT`), so router
DRC = 0 and Magic DRC = 0 were the only checks. `ol kdrc` runs the PDK's full deck
`libs.tech/klayout/drc/sky130A_mr.drc` (feol + beol + offgrid; `OL_KDRC_OPTS` to change) on the signoff GDS
`results/final/gds/<top>.gds`. The self-test proves it is not a vacuous check: a copy of the GDS with one
0.07 µm wide met1 shape (`tests/inject_drc.py`) must give `m1.1` (min. width 0.14 µm), the real GDS 0.

## 5. Long work, the 6-hour job limit (R3)

Each `ol step` saves OpenLane's state after every stage (`runs/<tag>/config.tcl`, OpenROAD `.odb`/`.def`), so a
failed or cancelled command loses only the stage it was in. To continue in a **later session**:

```
ol save                        # -> <design>/ol-save/<tag>.tar.gz + .sha256 (counter: 21 MB)
# session input artifact_paths: <design>/ol-save   -> the archive is a job artifact
# next session: put the archive in the design folder (or download it in a setup script), then
ol restore ol-save/<tag>.tar.gz   # paths are rewritten if the design folder moved
ol step signoff
```

## 6. Verified (2026-12-04, counter design, 4-CPU public runner)

| check | result |
|---|---|
| step by step across processes (probe 1: synth+floorplan → place → rest) | identical to the one-go flow: 144 cells, router DRC 0, Magic DRC 0, LVS 0, antenna 0 |
| `ol step place cts route` | 61 s, resumed (`[STEP 7]`… continues the numbering), setup / hold slack 4.51 / 0.30 ns |
| `ol step signoff` | 26 s incl. KLayout DRC (7 s): 0 violations; final slack setup 4.23 / hold 0.36 ns |
| pictures | floorplan DEF 15.4% drawn, routed DEF 18.5%, signoff GDS 71.2% (17 colours) |
| negative control | injected met1 sliver → exactly 1 `m1.1` violation |
| save → delete → restore → step | 21 MB archive, stages kept, `ol step report` resumed |
| overrides (2026-12-05) | `ol step place cts route -- PL_TARGET_DENSITY=0.6` with config.json saying 0.5: run config 0.6 after the step and still 0.6 after `ol step signoff` in a new process. Before the fix it stayed 0.5: OpenLane 1's `load_overrides` only sets PDK / STD_CELL_LIBRARY* unless called with `-process_info_only`, so the option was a silent no-op (self-test 47463982268 red on the new check, 47464198162 green with the fix) |
| every other option (2026-12-05, run 47466671944) | `ol restore` into a moved design folder: paths rewritten, 0 files with the old path, `ol step report` resumes there; `ol shot pick <def>`: named picture (DEF 18.3% drawn); `ol tcl <file>`: own script runs synthesis and sets the netlist; `ol new`: fresh run, no stages / overrides left; `ol flow`: full flow in 83 s, 11 stages, DRC / LVS 0, final GDS picture 69.5% drawn |
| defects found live and fixed | deck chosen by `ls` order (`.lydrc` before `_mr.drc`); KLayout-streamed GDS checked instead of the Magic signoff GDS; signoff picture drew the powered DEF; OpenLane's summary report called mid-run printed `[ERROR]` lines; mid-run slack missing once that report moved to the end (OpenLane writes `*sta.summary.rpt` only there — now read from the STA logs; caught by the self-test) |

Self-test: job pair `openlane1` / `openlane1-client` in `.github/workflows/selftest.yml` (driver suite
`openlane1` in `tests/driver.py`) runs all of the above on every change (rule since 2026-12-05: every documented `ol` option has a check that reads its effect back). Green 9/9: run 47397244643 (branch,
`59f7177c`) and run 47460069787 (main `56222037`, after PR #1, 2026-12-05).

## 7. Limits and open items

- OpenLane 1 image: Python 3.6, KLayout 0.28.2 — profile scripts stay 3.6-compatible.
- DEF pictures use plain colours (the PDK's colour file hides LEF-named layers: 0.3% drawn with it).
- Private kits (SCL): wiring exists (`IR_OL_PDK_FROM_PRIVATE` + `private_repo`), untested until a kit + PAT exist;
  OpenLane 1 needs the kit in OpenLane's PDK layout (`<PDK>/libs.tech/openlane/…`). `ol kdrc` looks for the
  sky130 deck (`<PDK>/libs.tech/klayout/drc/<PDK>_mr.drc`): a private kit needs its own KLayout DRC deck there
  (or `OL_KDRC_OPTS` / a new `OL_KDRC_DECK`) before R6 means anything for it (raised by the Coach, 2026-12-05).
- openlane-actions (batch full flow) calling this profile, so the two cannot drift: next.
