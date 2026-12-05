# OpenLane 1 profile exec hook (on the runner, once per command): `bash exec.sh <command file>`.
# 1. puts the profile's helpers (`ol ...`) on PATH for commands inside the container (via $IR_ENV)
# 2. runs the command the normal way (inside the long-lived OpenLane container)
# 3. learning log (R7): command, exit, run time and key log lines -> $IR_FILES/learn.md (whole session so far)
if ! grep -q '# irun-openlane-path' "$IR_ENV" 2>/dev/null; then
  printf 'export PATH="%s/bin:$PATH" # irun-openlane-path\n' "$IR_PROFILE_DIR" >> "$IR_ENV"
fi
log="$IR_STATE/ol-$IR_CMD_NAME.log"
t0=$(date +%s)
python3 "$IR_HOME/worker/irun.py" --exec-default "$1" 2>&1 | tee "$log"
rc=${PIPESTATUS[0]}
python3 "$IR_PROFILE_DIR/learn.py" "$1" "$log" "$rc" "$(( $(date +%s) - t0 ))" || true
rm -f "$log"
exit "$rc"
