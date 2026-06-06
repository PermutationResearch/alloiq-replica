#!/usr/bin/env bash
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

cd "$ROOT"
if [[ -f "$ROOT/.venv/bin/activate" ]]; then
  # shellcheck disable=SC1091
  source "$ROOT/.venv/bin/activate"
fi

"$PYTHON" -m invest sync-gw "$@"
