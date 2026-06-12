# Plan 005: Load Trade OS data from the manifest first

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

`public/data/latest.json` is about 20.8 MB. Several per-view chunks are also large, but the manifest already lists route-specific files and sizes. The app should load the manifest and brief data first, render the shell quickly, then hydrate only the active view and any views the user navigates to.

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

- Static view data paths are hardcoded:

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

### Step 1: Centralize data URL resolution

In `public/app.js`, add helpers:

- `loadManifest()`: fetch `/data/manifest.json?ts=...` no-store, cache in `state.manifest`.
- `viewDataHref(viewId)`: prefer `state.manifest.views[viewId].href`, fallback to `VIEW_DATA_PATHS[viewId]`.
- `baseDataHref(kind)`: prefer `state.manifest.files[kind].href`.

**Verify**: `rg -n "function loadManifest|viewDataHref|manifest.views" public/app.js` shows helpers.

### Step 2: Render shell from brief/manifest before latest

Update initial load so the app can:

1. fetch manifest.
2. fetch brief.
3. render overview/shell and active view placeholder.
4. fetch active view chunk.
5. fetch full `latest.json` only when a view truly needs data missing from its chunk.

Preserve existing stale/error banners.

**Verify**: using browser network panel or Playwright request tracking, `/trade-os/#flow` should not fetch `/data/latest.json` before rendering the Flow screen if `/data/flow.json` is sufficient.

### Step 3: Make active-view chunk loading robust

For hash navigation:

- call `ensureViewData(viewId)` before rendering that view.
- cache loaded chunks in `state.loadedViewPayloads`.
- merge chunk payloads into `state.payload` without discarding already-loaded data.
- handle failures with visible view-specific empty/error state, not a full app crash.

**Verify**: `/trade-os/#insiders`, `/trade-os/#model-targets`, and `/trade-os/#flow` each render from their chunk.

### Step 4: Add payload regression tests

Extend Playwright tests:

- Capture network requests on `/trade-os/#flow`.
- Assert `/data/manifest.json` and `/data/flow.json` are requested.
- Assert `/data/latest.json` is not required before first meaningful Flow render.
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

- Existing chunks do not contain enough data to render the active views without `latest.json`.
- Chunk merging causes visible data regressions in Flow, Insiders, or Model Portfolio.
- Plan 001 tests are missing.

## Maintenance notes

Every new view should get a manifest chunk in `scripts/vercel-build.mjs`, a loader mapping, and a smoke test for direct hash navigation.
