# Thelma Finance

Local portfolio intelligence stack — Geoffrey Woo's AI-max portfolio tracker, Trade OS dashboard, and AI Thesis Core 13F manager radar.

## Quick start

```bash
cd alloiq-replica   # repo folder name; product branding is Thelma Finance
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements/base.txt -c requirements/constraints.txt
./scripts/run-pipeline.sh postmarket all
python3 tools/serve-local.py
# opens http://127.0.0.1:8080/portfolio
```

Use the localhost URL from `python3 tools/serve-local.py`, not `file:///.../public/dashboard.html`.
Pages fetch **`/data/latest.json`** and render client-side, so opening the raw HTML file skips the server behavior.

## Pipeline

| Command | What it does |
|---------|----------------|
| `python3 -m invest pipeline --mode live` | Full rebuild from SEC + prices + engine |
| `python3 -m invest artifacts --compose` | Compose latest healthy lane artifacts into public data |

```bash
./scripts/run-pipeline.sh premarket all
./scripts/run-pipeline.sh postmarket all
./scripts/run-pipeline.sh weekly all
```

## Optional position feed

```bash
export THELMA_POSITIONS_FILE=/path/to/positions.json
export THELMA_POSITIONS_URL=https://your-broker-api/positions
export THELMA_POSITIONS_TOKEN=your-token
```

## GW weights sync

```bash
python3 -m invest sync-gw
python3 -m invest sync-gw --from-file data/latest.json --dry-run
python3 -m invest sync-gw --url https://thelma.finance/data/latest.json --dry-run
```

Edit `config/gw_portfolio.yaml` for manual weights.

## Layout

```
alloiq-replica/
├── public/     # Static site
├── invest/     # Pipeline + quant
├── config/     # Weights, risk, feeds
└── data/       # latest.json, caches
```

For personal research — not investment advice.

## yfinance MCP provider

The repo includes a small MCP-compatible stdio server that wraps yfinance into
decision-ready finance tools rather than raw endpoint calls.

```bash
python3 -m invest.mcp.yfinance_server --list-tools
python3 -m invest.mcp.yfinance_server --call get_valuation_snapshot --args '{"ticker":"NVDA"}'
```

MCP command:

```bash
python3 -m invest.mcp.yfinance_server
```

Tools:

- `get_valuation_snapshot`: valuation, quality, growth, balance-sheet risk,
  price history, and factor-ready inputs for one ticker.
- `compare_fundamentals`: multi-name snapshots plus cross-sectional 0-100 rank
  scores for value, quality, growth, momentum, volatility, and liquidity.

Structured prices and fundamentals stay sourced from yfinance. Web grounding is
intentionally kept out of numeric fields and should only be used later for
qualitative catalyst/risk notes.
