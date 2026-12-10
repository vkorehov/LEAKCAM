#!/usr/bin/env bash
# Run the jlcpcb-chromium profile headless on the DevTools port (default 9222). A visible Chromium on Wayland draws
# no frames while another window covers it: screenshots then hang or go stale and clicks miss (2026-11-16). Closes a
# visible debug Chromium on that port first (Browser.close over CDP; the login stays in the profile).
#   start_headless.sh [PORT]        stop: start_headless.sh --stop [PORT]
set -euo pipefail
STOP=0; [ "${1:-}" = "--stop" ] && { STOP=1; shift; }
PORT="${1:-9222}"
PROFILE="${HOME}/.config/jlcpcb-chromium"
NODE=$(ls -d ~/.nvm/versions/node/*/bin/node 2>/dev/null | tail -1); NODE=${NODE:-node}
WSMOD="${HOME}/k230d-hw/LEAKCAM/tools/jlcpcb-cart/node_modules/ws"
close_browser() {
  local ws; ws=$(curl -s --max-time 2 "http://127.0.0.1:${PORT}/json/version" | python3 -c "import json,sys; print(json.load(sys.stdin)['webSocketDebuggerUrl'])" 2>/dev/null) || return 0
  "$NODE" -e "const W=require('$WSMOD'); const w=new W(process.argv[1]); w.on('open',()=>{w.send(JSON.stringify({id:1,method:'Browser.close'})); setTimeout(()=>process.exit(0),1500)}); w.on('error',()=>process.exit(0))" "$ws"
  for _ in $(seq 1 15); do curl -s --max-time 1 "http://127.0.0.1:${PORT}/json/version" >/dev/null || return 0; sleep 1; done
  echo "chromium on :${PORT} did not close" >&2; exit 1
}
if [ "$STOP" = 1 ]; then close_browser; echo "stopped"; exit 0; fi
if curl -s --max-time 2 "http://127.0.0.1:${PORT}/json/version" | grep -q '"User-Agent".*HeadlessChrome'; then echo "headless already on :${PORT}"; exit 0; fi
close_browser
BIN=$(command -v chromium || command -v chromium-browser || command -v google-chrome)
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/$("$BIN" --version 2>/dev/null | grep -oE '[0-9]+' | head -1).0.0.0 Safari/537.36"
setsid nohup "$BIN" --headless=new --remote-debugging-port="$PORT" --user-data-dir="$PROFILE" --no-first-run \
  --window-size=1662,900 --user-agent="$UA" about:blank >/dev/null 2>&1 &
for _ in $(seq 1 30); do curl -s --max-time 1 "http://127.0.0.1:${PORT}/json/version" | grep -q Browser && { echo "headless chromium on :${PORT} (profile ${PROFILE})"; exit 0; }; sleep 1; done
echo "headless chromium did not open :${PORT}" >&2; exit 1
