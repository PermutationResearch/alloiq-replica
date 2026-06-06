#!/usr/bin/env bash
# Refresh only the Rob Carver reports inside latest.json.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

VENV_PY="$ROOT/.venv/bin/python3"
PYTHON="python3"
if [[ -x "$VENV_PY" ]]; then
  PYTHON="$VENV_PY"
fi

LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"
STAMP="$(date -u +"%Y%m%dT%H%M%SZ")"
LOG_FILE="$LOG_DIR/carver-refresh-${STAMP}.log"

{
  echo "=== Thelma Carver refresh start: $(date -u -Iseconds) ==="
  cd "$ROOT"
  "$PYTHON" - <<'PY'
import json
from datetime import datetime, timezone

from invest.carver import build_carver_block
from invest.config import DATA_DIR, PUBLIC_DATA

paths = [DATA_DIR / "latest.json", PUBLIC_DATA / "latest.json"]
payloads = {}
for path in paths:
    if path.exists():
        payloads[path] = json.loads(path.read_text())

if not payloads:
    raise SystemExit("No latest.json found to update.")

carver = build_carver_block()
for path, payload in payloads.items():
    prior_sizing = ((payload.get("carver") or {}).get("sizing") or {})
    if isinstance(carver, dict) and prior_sizing:
        carver = {**carver, "sizing": prior_sizing}
    payload["carver"] = carver
    payload.setdefault("site", {})["carver_refreshed_at"] = datetime.now(timezone.utc).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))

print(
    "Carver refreshed:",
    carver.get("status"),
    carver.get("as_of"),
    carver.get("fetched_at"),
)
PY
  echo "=== Thelma Carver refresh done: $(date -u -Iseconds) ==="
} >>"$LOG_FILE" 2>&1

echo "Carver refresh finished — log: $LOG_FILE"
