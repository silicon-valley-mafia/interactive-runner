#!/bin/bash
printf '%s' '{"keep":"main","viewport":[800,600],"steps":[{"expect":{"eval":["window.__x",42]}},{"eval":"innerWidth"}]}' > /tmp/k.json
br /tmp/k.json; echo "br exit $?"
echo "chromium processes: $(pgrep -fc 'irun-browser-keep/main' || true)"
cat ~/irun-browser-keep/main.json; echo
