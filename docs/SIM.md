# Verilog simulation (`profile: sim`)

Icarus Verilog (`iverilog` / `vvp`) and Yosys on the runner, for your **own** designs and testbenches (textbook
exercises, internship labs). Requested by the VLSI Coach (its own sandbox cannot run a simulator); approved by
Deepesh 2026-12-11. Licensed PDK kits are not needed or used here.

## Start

Start a session with `profile: sim` and `workdir` = the folder with your `.v` files, e.g. in this repo:
`start.yml` inputs `{"session": "sim-1", "profile": "sim", "workdir": "examples/sim_counter"}`.
In your own repo use `templates/interactive.yml` the same way (USAGE.md section 1).

## Commands (commit `cmd/<name>.sh`, read `out/<name>.txt`)

| command | does |
|---|---|
| `sim run counter.v counter_tb.v` | compile with `iverilog -g2012 -Wall`, run with `vvp`; prints `$display` output and `sim: run finished, vvp exit N` |
| `sim run -s counter_tb -g 2005 -D DEBUG -I inc a.v b.v` | top module, language standard, defines, include folder |
| `sim synth counter counter.v` | Yosys generic synthesis: cell list, `sim: synth ok, top counter, cells N`, netlist `counter_synth.v` |
| `sim run -G specify a.v` | pass an extra iverilog `-g` flag (here `-gspecify`) |
| `sim wave counter.vcd -s clk,rst,q -t 0:60ns` | waveform picture `counter_wave.png` (EPWave-like): chosen signals (leaf name, `dut.q` path suffix or full path; default = top-level signals, max 24), time window `T0:T1` in VCD units or with `ns`/`us`/`ps`; `-o name.png`. 1-bit = steps, buses = hex values, `x` red, `z` amber. Unknown signal / empty window = exit 2 with the signal list |
| `sim version` | tool versions |
| plain `iverilog`, `vvp`, `yosys` | also on PATH for anything else |

Outputs: every `*.vcd` / `*.fst` the testbench writes during `sim run`, and the synth netlist + log, are copied
to `files/<name>/` on the session branch (each file at most 5 MB: dump fewer signals or a shorter time if bigger).

## Timing checks (`specify`, `$setup`, `$hold`)

Icarus Verilog **ignores** `specify` timing checks: they compile, but a violation is never reported, also with
`-G specify` (measured 2026-12-11 with Icarus 12.0: `examples/sim_timing` changes `d` 1 ns before the clock with a
2 ns `$setup`, the flop still captures and nothing is printed; the self-test asserts this, so a future Icarus that
reports it shows up as a failing check). Treat such runs as **functional only**; real timing = STA (OpenSTA in the
`openlane1` profile) or a commercial simulator.

Exit codes: compile error = iverilog's code with `sim: COMPILE FAILED`; bad arguments = 2. A testbench should
print `PASS` / `FAIL` itself (see `examples/sim_counter/counter_tb.v`), because `vvp` exits 0 even when a check fails.

## Your own (private) designs

Don't commit them to `main` of this public repo: start with `workdir: .`, then commit the files under `in/` on the
session branch together with the command (`in/alu.v`, `in/alu_tb.v`, `cmd/001-sim.sh` = `sim run alu.v alu_tb.v`).
The runner copies `in/` into the work directory before each command; delete the branch when done. docs/PRIVACY.md.

## Example (agent, custom GitHub MCP)

1. `actions_run_trigger` `start.yml` with the inputs above.
2. `commit_files` `cmd/001-sim.sh` on `irun/sim-1`: `sim run counter.v counter_tb.v && sim synth counter counter.v`
3. Read `out/001-sim.txt`; waveform at `files/001-sim/counter.vcd`. For a picture add `sim wave counter.vcd -s clk,q`
   and read `files/<cmd>/counter_wave.png` (`read_file_any_size as:"image"`).
4. `commit_files` `ctl/STOP`, then `delete_branch irun/sim-1`.
