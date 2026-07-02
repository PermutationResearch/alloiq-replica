#!/usr/bin/env bash
# Refresh quant block + freshness stamp in public/data/latest.json (no Streamlit).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
VENV_PY="$ROOT/.venv/bin/python3"
PYTHON="python3"
if [[ -x "$VENV_PY" ]]; then PYTHON="$VENV_PY"; fi
exec "$PYTHON" -c "
import json
from invest.config import DATA_DIR, PUBLIC_DATA, gw_weights
from invest.freshness import stamp_payload_freshness
from invest.io import atomic_write_json
from invest.portfolio_allocation import append_portfolio_ii_strategy
from invest.quant.builder import build_quant_block
from invest.quant.universe import (
    DEFAULT_QUANT_MAX_TICKERS,
    consensus_symbols_from_payload,
    manager_symbols_from_payload,
)

gw = gw_weights()
payload = {}
for path in (PUBLIC_DATA / 'latest.json', DATA_DIR / 'latest.json'):
    if path.exists():
        payload = json.loads(path.read_text())
        break

mgr = manager_symbols_from_payload(payload)
consensus = consensus_symbols_from_payload(payload)
watchlist = set(gw.keys()) | set(mgr) | set(consensus)
block = build_quant_block(
    gw,
    watchlist,
    max_tickers=DEFAULT_QUANT_MAX_TICKERS,
    manager_symbols=mgr,
    consensus_symbols=consensus,
    extra_payload=payload,
)
payload['quant'] = block
payload['market_overview'] = append_portfolio_ii_strategy(
    payload.get('market_overview') or {},
    block,
)
stamp_payload_freshness(payload, kind='quant', max_age_hours=20)
for path in (PUBLIC_DATA / 'latest.json', DATA_DIR / 'latest.json'):
    atomic_write_json(path, payload, indent=2)
    print(
        f'Updated {path} (quant status={block.get(\"status\")}, '
        f'universe={block.get(\"universe_requested\")}, processed={block.get(\"processed_count\")}, '
        f'built_at={payload.get(\"site\", {}).get(\"built_at\")})'
    )
"
