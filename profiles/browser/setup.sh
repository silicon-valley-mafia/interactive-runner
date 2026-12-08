# browser profile setup (github-mcp TODO #161): Playwright + Chromium on the runner, before the session.
# Commands: cmd/<name>.json = a step list run by br.mjs (see docs/BROWSER.md); .sh / .py commands can call `br <file>`.
# Settings: IR_BR_PLAYWRIGHT = npm version spec (default 1 = latest 1.x).
set -euo pipefail
P="${IR_PROFILE_DIR:?}"
B="$HOME/irun-browser"
mkdir -p "$B"; cd "$B"
[ -f package.json ] || npm init -y >/dev/null 2>&1
npm i --silent --no-audit --no-fund "playwright@${IR_BR_PLAYWRIGHT:-1}"
# --with-deps needs sudo apt (GitHub runners have it); fall back to the browser alone
npx --yes playwright install --with-deps chromium >/dev/null 2>&1 || npx --yes playwright install chromium
chmod +x "$P/bin/"* 2>/dev/null || true   # files committed through the API carry no exec bit
echo "IR_BR_HOME=$B" >> "${GITHUB_ENV:-/dev/null}"
echo "$P/bin" >> "${GITHUB_PATH:-/dev/null}"
echo "browser profile: playwright $(node -p 'require("playwright/package.json").version') + chromium ready in $B"
