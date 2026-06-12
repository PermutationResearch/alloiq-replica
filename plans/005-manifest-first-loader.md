# Plan 005: Verify and finish manifest-first Trade OS loading

> **Executor instructions**: Follow this plan step by step. Run every verification command and confirm the expected result before moving on. If a STOP condition occurs, stop and report instead of improvising. When done, update this plan's row in `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ac842a4..HEAD -- public/app.js public/data/manifest.json scripts/vercel-build.mjs public/dashboard.html`
> If in-scope files changed, compare Current state excerpts against live code before proceeding. If they no longer match, STOP.

## Status

- **Priority**: P2
- **Effort**: L
- **Risk**: MED
- **Depends on**: `plans/001-trade-os-smoke-tests.md`, `plans/003-flow-kpi-contract.md`
- **Category**: perf
- **Planned at**: commit `ac842a4`, 2026-06-12

## Why this matters

`public/data/latest.json` is about 20.8 MB. Several per-view chunks are also large, but the manifest already lists route-specific files and sizes. The app already has a partial manifest-first loader; this plan is to verify it, close the remaining gaps, and make sure browser tests prevent regressions back to eager full-payload loading.

## Current state

- State already has manifest/view-loader fields:

```js
// public/app.js:11
manifest: null,
flowPayload: null,
latestLoadPromise: null,
manifestLoadPromise: null,
viewLoadPromises: {},
loadedViewPayloads: new Set(),
fullPayloadLoaded: false,
```

- The app already starts with manifest and brief data, then schedules a deferred full payload:

```js
// public/app.js:181
await Promise.all([
  loadManifestData({ silent: true }),
  loadBriefData({ silent: true }),
]);
// public/app.js:185
scheduleDeferredLatestLoad(isFlowView(activeViewId()) ? 1800 : 900);
```

- Static view data paths still exist as fallbacks:

```js
// public/app.js:44
const VIEW_DATA_PATHS = {
  "model-targets": "/data/model-targets.json",
  "research-alpha": "/data/research-alpha.json",
```

- Manifest records files and chunks:

```json
// public/data/manifest.json:1
"files":{"brief":{"href":"/data/brief.json","bytes":2835},"latest":{"href":"/data/latest.json","bytes":19337405},"flow":{"href":"/data/flow.json","bytes":949137}}
```

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider` | tests pass |
| Build | `npm run build` | manifest/chunks regenerated |
| UI tests | `npm run test:ui` | route and view tests pass |

## Scope

**In scope**:
- `public/app.js`
- `scripts/vercel-build.mjs` if manifest shape needs small additions
- UI tests from Plan 001

**Out of scope**:
- Do not change the investment pipeline's financial calculations.
- Do not remove `latest.json`; keep it as a fallback/full payload.
- Do not rewrite the frontend into a framework.

## Git workflow

- Branch: `codex/005-manifest-first-loader`
- Commit message example: `Load dashboard data from manifest chunks`
- Do not push unless instructed.

## Steps

### Step 1: Profile the current request order

Before changing code, use Playwright request tracking or the browser network panel to record the current request order for:

- `/trade-os/`
- `/trade-os/#flow`
- `/trade-os/#insiders`
- `/trade-os/#model-targets`

Record whether `/data/latest.json` is fetched before the active view has meaningful content. Do not optimize blindly; this code already contains manifest/brief/chunk helpers.

**Verify**: save the request-order assertions in a failing or pending Playwright test before implementation.

### Step 2: Tighten the existing manifest/chunk helpers

Review and adjust the existing helpers:

- `loadManifestData` at `public/app.js:489`
- `loadBriefData` at `public/app.js:511`
- `payloadShellFromBrief` at `public/app.js:522`
- `mergePayloadChunk` at `public/app.js:540`
- `viewDataPath` at `public/app.js:561`
- `ensureViewData` at `public/app.js:565`
- `scheduleDeferredLatestLoad` at `public/app.js:401`

Keep the current architecture, but fix any gaps found in Step 1. Likely targets are: delaying `scheduleDeferredLatestLoad` until after the first active view render, preventing duplicate full-payload fetches, and making chunk failures show a local error before falling back to `latest.json`.

**Verify**: `rg -n "function loadManifestData|function ensureViewData|function scheduleDeferredLatestLoad" public/app.js` still shows a small set of centralized helpers; no view should directly fetch `latest.json`.

### Step 3: Make active-view chunk loading robust

For hash navigation:

- call or preserve `ensureViewData(viewId)` before rendering that view.
- cache loaded chunks in `state.loadedViewPayloads`.
- merge chunk payloads into `state.payload` without discarding already-loaded data.
- handle failures with visible view-specific empty/error state, not a full app crash.

**Verify**: `/trade-os/#insiders`, `/trade-os/#model-targets`, and `/trade-os/#flow` each render meaningful content from their chunk before the deferred full payload is required.

### Step 4: Add payload regression tests

Extend Playwright tests:

- Capture network requests on `/trade-os/#flow`.
- Assert `/data/manifest.json` and `/data/flow.json` are requested.
- Assert `/data/latest.json` is not required before first meaningful Flow render.
- Add equivalent first-render assertions for Insiders and Model Portfolio if their existing chunks contain enough data.
- Keep existing route/hash tests passing.

**Verify**: `npm run test:ui` -> passes.

### Step 5: Rebuild and inspect manifest

Run `npm run build`. Confirm manifest still lists `files.latest`, `files.brief`, `files.flow`, and `views` entries.

**Verify**:

```bash
npm run build
node -e 'const m=require("./public/data/manifest.json"); if(!m.files?.brief||!m.files?.latest||!m.views?.flow) process.exit(1); console.log("manifest ok")'
```

Expected: `manifest ok`.

## Test plan

- Playwright route tests from Plan 001.
- New network assertion for manifest-first active view load.
- Existing Python tests.
- `npm run build`.

## Done criteria

- [ ] Initial Trade OS shell no longer requires full `latest.json` before first meaningful render.
- [ ] Active hash views load their route-specific chunks.
- [ ] `latest.json` remains as fallback.
- [ ] Playwright verifies manifest/chunk behavior.
- [ ] Build and Python tests pass.
- [ ] `plans/README.md` status row updated.

## STOP conditions

- Existing chunks do not contain enough data to render the active views before `latest.json`.
- Chunk merging causes visible data regressions in Flow, Insiders, or Model Portfolio.
- Plan 001 tests are missing.

## Maintenance notes

Every new view should get a manifest chunk in `scripts/vercel-build.mjs`, a loader mapping, and a smoke test for direct hash navigation.
