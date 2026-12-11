# Profiles

One folder per profile: `setup.sh` (optional, runs on the runner before the session) and `exec.sh`
(optional, wraps every command). Select one with the workflow input `profile: <folder name>`.

| profile | purpose |
|---|---|
| `example` | template + self-test: exports one variable, wraps commands with a log line |
| `openlane1` | OpenLane 1 (v1.0.2, sky130A): one long-lived OpenLane container, `ol` helper for step-by-step flow with resume, metrics, layout pictures, KLayout signoff DRC, save / restore — [../docs/OPENLANE.md](../docs/OPENLANE.md) |
| `browser` | Playwright + Chromium: commit `cmd/<name>.json` = a step list (open, tap, fill, screenshot, expect …), phone emulation by device name; `br` for `.sh` commands — [../docs/BROWSER.md](../docs/BROWSER.md) |

| `sim` | Icarus Verilog + Yosys: `sim run <files.v>` (testbench output + `.vcd` exported), `sim synth <top> <files.v>` (cell count + netlist) — [../docs/SIM.md](../docs/SIM.md) |

How to write one: [../docs/CUSTOMIZE.md](../docs/CUSTOMIZE.md).
