#!/usr/bin/env bash
# Copy pure-Python quant core into the repo after editing ~/quant_portfolio_core.py
set -euo pipefail
SRC="${1:-$HOME/quant_portfolio_core.py}"
DEST="$(cd "$(dirname "$0")/.." && pwd)/invest/quant/core.py"
cp "$SRC" "$DEST"
echo "Synced $SRC -> $DEST"
