#!/usr/bin/env bash
# Install macOS LaunchAgents for weekday premarket / postmarket + Sunday weekly.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AGENTS_DIR="${HOME}/Library/LaunchAgents"
mkdir -p "$AGENTS_DIR" "$ROOT/logs"

for old_plist in "$ROOT"/scripts/com.alloiq.pipeline.*.plist; do
  [[ -f "$old_plist" ]] || continue
  old_label="$(basename "$old_plist" .plist)"
  launchctl bootout "gui/$(id -u)/${old_label}" 2>/dev/null || true
  rm -f "${AGENTS_DIR}/$(basename "$old_plist")"
  echo "Retired legacy LaunchAgent ${old_label}"
done

install_plist() {
  local src="$1"
  local name
  name="$(basename "$src")"
  sed "s|/Users/cno/alloiq-replica|${ROOT}|g" "$src" >"${AGENTS_DIR}/${name}"
  echo "Installed ${AGENTS_DIR}/${name}"
}

for plist in "$ROOT"/scripts/com.thelma.pipeline.*.plist; do
  [[ -f "$plist" ]] || continue
  install_plist "$plist"
  label="$(basename "$plist" .plist)"
  launchctl bootout "gui/$(id -u)/${label}" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "${AGENTS_DIR}/$(basename "$plist")"
  launchctl enable "gui/$(id -u)/${label}" 2>/dev/null || true
done

if [[ -f "$ROOT/scripts/com.thelma.pipeline.catchup.plist" ]]; then
  install_plist "$ROOT/scripts/com.thelma.pipeline.catchup.plist"
  label="com.thelma.pipeline.catchup"
  launchctl bootout "gui/$(id -u)/${label}" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "${AGENTS_DIR}/com.thelma.pipeline.catchup.plist"
fi

echo ""
echo "Scheduled jobs loaded (local time — adjust plist hours if not US/Eastern):"
echo "  Mon–Fri 08:00  premarket  (prices, flow, tickets, quant)"
echo "  Mon–Fri 16:30  postmarket (EOD refresh + quant)"
echo "  Mon–Fri 18:45  carver     (latest Rob Carver evening report)"
echo "  Sun      09:00  weekly     (full 13F + study queue)"
echo "  Login    catch-up if data > 20h old (weekdays)"
echo ""
launchctl list | grep thelma || echo "(no thelma agents listed yet — wait for next interval or run refresh-if-stale.sh)"
