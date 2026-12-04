# Example profile exec hook: called as `bash exec.sh <command file>` for every command.
# Here it only prints a line, then hands over to the default behaviour (host or container, $IR_ENV sourcing).
# A real profile can instead run the command through its tool (e.g. OpenLane's own container wrapper).
echo "[example exec hook] $IR_CMD_NAME"
exec python3 "$IR_HOME/worker/irun.py" --exec-default "$1"
