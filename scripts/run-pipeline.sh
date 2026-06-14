#!/usr/bin/env bash
# Run the Thelma Finance pipeline with logging.
# Usage: ./scripts/run-pipeline.sh [premarket|postmarket|weekly] [scope]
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

KIND="${1:-premarket}"
SCOPE="${2:-all}"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"
LOCK_DIR="$ROOT/.cache/pipeline.lock"

if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  echo "Pipeline already running — lock exists at $LOCK_DIR"
  exit 0
fi
trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT

STAMP="$(date -u +"%Y%m%dT%H%M%SZ")"
LOG_FILE="$LOG_DIR/pipeline-${KIND}-${STAMP}.log"

{
  echo "=== Thelma Finance pipeline start: kind=$KIND scope=$SCOPE at $(date -u -Iseconds) ==="
  cd "$ROOT"
  if [[ -f "$ROOT/.venv/bin/activate" ]]; then
    # shellcheck disable=SC1091
    source "$ROOT/.venv/bin/activate"
  fi
  PYTHONUNBUFFERED=1 "$PYTHON" -m invest pipeline --mode live --scope "$SCOPE" --kind "$KIND" --privacy public
  echo "=== Thelma Finance pipeline done at $(date -u -Iseconds) ==="
} >>"$LOG_FILE" 2>&1

echo "Pipeline ($KIND) finished — log: $LOG_FILE"
