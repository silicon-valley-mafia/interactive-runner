# sim profile setup (VLSI Coach request C1, Deepesh 2026-12-11): Icarus Verilog + Yosys on the runner,
# matplotlib for `sim wave` pictures. Commands: .sh files call `sim run|synth|wave ...` (docs/SIM.md).
# Simulation of the user's own designs only.
set -euo pipefail
P="${IR_PROFILE_DIR:?}"
sudo apt-get update -qq >/dev/null 2>&1 || true
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends iverilog yosys python3-matplotlib >/dev/null
chmod +x "$P/bin/"* 2>/dev/null || true   # files committed through the API carry no exec bit
echo "$P/bin" >> "${GITHUB_PATH:-/dev/null}"
echo "sim profile: $(iverilog -V 2>&1 | head -1) | $(yosys -V 2>&1 | head -1) | matplotlib $(python3 -c 'import matplotlib; print(matplotlib.__version__)' 2>/dev/null)"
