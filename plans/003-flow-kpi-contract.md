# Plan 003: Make Flow KPIs use an explicit data contract

> **Executor instructions**: Follow this plan step by step. Run every verification command and confirm the expected result before moving on. If a STOP condition occurs, stop and report instead of improvising. When done, update this plan's row in `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ac842a4..HEAD -- public/app.js public/data/flow.json public/data/latest.json tests scripts invest`
> If in-scope files changed, compare Current state excerpts against live code before proceeding. If they no longer match, STOP.

## Status

- **Priority**: P1
- **Effort**: S/M
- **Risk**: LOW
- **Depends on**: `plans/001-trade-os-smoke-tests.md`
- **Category**: bug
- **Planned at**: commit `ac842a4`, 2026-06-12

## Why this matters

Users saw Flow KPIs rendering `n/a` for Market tone, pressure, net flow, and volume while the data health reported Flow as ok. That is a trust problem: if the data is missing, the UI should say what is missing; if row-level flow data is available, the top KPIs should derive reasonable values from it. This plan makes the Flow screen contract explicit and testable.

## Current state

- Flow render reads `market_summary` and falls back to `n/a` silently:

```js
// public/app.js:3926
const market = flow.market_summary || {};
// public/app.js:3930
const marketSignal = legacyMode
  ? market.signal_legacy || market.signal || "n/a"
  : market.signal_squeeze_metrics || market.signal || "n/a";
// public/app.js:3943
value: sharePct == null ? "n/a" : `${Number(sharePct).toFixed(1)}%`,
```

- Row-level helpers already derive flow signals from `flow.by_symbol`, watchlist, and market-wide pools:

```js
// public/app.js:3511
function flowInstitutionalBySymbol() {
  const map = {};
  const source = flowPayloadSource();
  const flow = source?.institutional_flow;
```

- Decision rows already compute major buy/sell rows:

```js
// public/app.js:3724
function collectFlowDecisionRows(flow, options = {}) {
  const watch = flow.watchlist || {};
  const marketWide = flow.market_wide || {};
```

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider` | tests pass |
| Build | `npm run build` | exit 0 |
| UI tests | `npm run test:ui` | Flow test passes |

## Scope

**In scope**:
- `public/app.js`
- `tests/ui/trade-os.spec.*` or equivalent Playwright file from Plan 001
- Data pipeline code that produces `institutional_flow.market_summary`, only if the missing fields are upstream
- Existing Python tests or a new focused test if a Python data builder is changed

**Out of scope**:
- Do not redesign the Flow page.
- Do not change the meaning of SqueezeMetrics/legacy classifications.
- Do not suppress missing data by showing fake precision.

## Git workflow

- Branch: `codex/003-flow-kpi-contract`
- Commit message example: `Fix Flow KPI data contract`
- Do not push unless instructed.

## Steps

### Step 1: Define a single Flow KPI adapter

In `public/app.js`, add a small helper near existing Flow helpers:

- input: `flow`, `legacyMode`.
- output: five display rows for Market tone, share/short pressure, dollar-flow pressure, net flow balance, and off-exchange volume.
- derive from `flow.market_summary` first.
- if market summary is incomplete, derive safe fallbacks from `collectFlowDecisionRows(flow)` and row volumes.
- include a `status` or `missingFields` value so the UI can show "Flow summary missing" instead of five bare `n/a` values.

Keep the output shape simple enough to test from the browser.

**Verify**: `rg -n "function .*Flow.*Kpi|Flow KPI|market_summary" public/app.js` shows one central adapter used by `renderFlow`.

### Step 2: Replace silent `n/a` KPI rendering

Update `renderFlow()` so it uses the adapter. Behavior should be:

- If Flow status is not ok and no rows exist, show an explicit empty/error message.
- If market summary is incomplete but rows exist, show derived tone/volume and a small detail that the top-line summary was derived from rows.
- Do not show all five KPI values as `n/a` when major row data exists.

**Verify**: load `/trade-os/#flow`; the top KPI cards should not all show `n/a` when `public/data/flow.json` contains row data.

### Step 3: Add UI regression coverage

Extend the Flow Playwright test from Plan 001:

- Navigate to `/trade-os/#flow`.
- Wait for `#flowKpis`.
- Assert the KPI region does not contain five visible `n/a` values.
- Assert either a non-`n/a` Market tone is visible or an explicit missing-summary message is visible.

**Verify**: `npm run test:ui -- --grep Flow` -> passes.

### Step 4: Add upstream test only if producer changes

If you modify Python pipeline code to populate `market_summary`, add or update a Python test covering:

- required keys exist for a successful Flow snapshot.
- missing upstream data marks freshness/source health partial or failed instead of ok.

Use existing tests as style examples, especially `tests/test_pipeline_lanes.py`.

**Verify**: `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider` -> all pass.

## Test plan

- Browser test for Flow KPI non-`n/a`/explicit missing state.
- Existing Python test suite.
- Optional Python test if upstream data contract changes.

## Done criteria

- [ ] Flow KPI rendering is centralized through one adapter.
- [ ] Flow no longer renders five unexplained `n/a` KPI values when row data exists.
- [ ] UI test covers the regression.
- [ ] `npm run test:ui` passes.
- [ ] Python tests pass.
- [ ] `plans/README.md` status row updated.

## STOP conditions

- `public/data/flow.json` has no row-level data and no market summary, making a real display impossible.
- Fixing the KPI contract requires redefining financial methodology rather than mapping existing fields.
- Plan 001 has not landed.

## Maintenance notes

When adding new Flow metrics, extend the adapter first and then render from it. Avoid sprinkling `market.foo || "n/a"` logic directly through the UI.
