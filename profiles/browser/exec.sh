# browser profile exec hook: cmd/<name>.json -> the step runner; every other command runs as usual.
case "$1" in
  *.json|*.JSON) exec node "$IR_PROFILE_DIR/br.mjs" "$1" ;;
esac
exec python3 "$IR_HOME/worker/irun.py" --exec-default "$1"
