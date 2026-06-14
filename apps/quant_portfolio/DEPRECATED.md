# Deprecated

This Streamlit app is no longer used by Thelma Finance Trade OS.

Do not edit `~/quant_portfolio_core.py` for production changes. Update reviewed
repo modules directly. The old sync helper is blocked by default and should only
be used for an explicit one-off migration:

```bash
THELMA_ALLOW_QUANT_CORE_SYNC=1 ./scripts/sync-quant-core.sh
```
