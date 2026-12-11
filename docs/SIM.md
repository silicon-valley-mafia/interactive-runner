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
| `sim version` | tool versions |
| plain `iverilog`, `vvp`, `yosys` | also on PATH for anything else |

Outputs: every `*.vcd` / `*.fst` the testbench writes during `sim run`, and the synth netlist + log, are copied
to `files/<name>/` on the session branch (each file at most 5 MB: dump fewer signals or a shorter time if bigger).

Exit codes: compile error = iverilog's code with `sim: COMPILE FAILED`; bad arguments = 2. A testbench should
print `PASS` / `FAIL` itself (see `examples/sim_counter/counter_tb.v`), because `vvp` exits 0 even when a check fails.

## Example (agent, custom GitHub MCP)

1. `actions_run_trigger` `start.yml` with the inputs above.
2. `commit_files` `cmd/001-sim.sh` on `irun/sim-1`: `sim run counter.v counter_tb.v && sim synth counter counter.v`
3. Read `out/001-sim.txt`; waveform at `files/001-sim/counter.vcd`.
4. `commit_files` `ctl/STOP`, then `delete_branch irun/sim-1`.
