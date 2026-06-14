#!/usr/bin/env bash
# Deprecated: historical helper for copying ~/quant_portfolio_core.py into production.
set -euo pipefail
if [[ "${THELMA_ALLOW_QUANT_CORE_SYNC:-}" != "1" ]]; then
  echo "Refusing to overwrite invest/quant/core.py from a home-directory file."
  echo "Edit reviewed repo files directly, or set THELMA_ALLOW_QUANT_CORE_SYNC=1 for a one-off migration."
  exit 1
fi
SRC="${1:-$HOME/quant_portfolio_core.py}"
DEST="$(cd "$(dirname "$0")/.." && pwd)/invest/quant/core.py"
cp "$SRC" "$DEST"
echo "Synced $SRC -> $DEST"
