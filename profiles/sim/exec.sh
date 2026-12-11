# sim profile exec hook: commands run as usual on the runner (iverilog / yosys / sim are on PATH).
exec python3 "$IR_HOME/worker/irun.py" --exec-default "$1"
