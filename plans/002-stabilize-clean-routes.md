# Plan 002: Stabilize clean route serving and aliases

> **Executor instructions**: Follow this plan step by step. Run every verification command and confirm the expected result before moving on. If a STOP condition occurs, stop and report instead of improvising. When done, update this plan's row in `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ac842a4..HEAD -- README.md tools/serve-local.py scripts/vercel-build.mjs public/dashboard.html public/trade-os/index.html package.json`
> If in-scope files changed, compare Current state against live code before proceeding. If they no longer match, STOP.

## Status

- **Priority**: P1
- **Effort**: S/M
- **Risk**: LOW
- **Depends on**: `plans/001-trade-os-smoke-tests.md`
- **Category**: dx
- **Planned at**: commit `ac842a4`, 2026-06-12

## Why this matters

There are two local ways people serve the app: the intended Python router and plain static file serving. The generated clean-route alias files can become stale, so `/trade-os/` may show old HTML or assets even when `public/dashboard.html` is fixed. This plan makes the intended path obvious and adds verification so stale aliases do not silently ship.

## Current state

- README says to use the custom server:

```md
<!-- README.md:12 -->
python3 tools/serve-local.py
<!-- README.md:16 -->
Use the localhost URL from `python3 tools/serve-local.py`, not `file:///.../public/dashboard.html`.
```

- The custom server routes clean URLs dynamically:

```python
# tools/serve-local.py:15
ROUTES = {
    "/": "index.html",
    "/portfolio": "dashboard.html",
    "/trade-os": "dashboard.html",
```

- The build separately writes alias files:

```js
// scripts/vercel-build.mjs:99
const cleanRouteAliases = {
  "public/trade-os/index.html": "public/dashboard.html",
  "public/portfolio/index.html": "public/dashboard.html",
```

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider` | tests pass |
| Build | `npm run build` | aliases regenerated |
| UI tests | `npm run test:ui` | clean route tests pass |

## Scope

**In scope**:
- `tools/serve-local.py`
- `scripts/vercel-build.mjs`
- `README.md`
- `package.json` if scripts need clearer commands
- UI tests added by Plan 001

**Out of scope**:
- Do not change product routes or rename views.
- Do not remove Vercel alias generation unless deployment is proven not to need it.
- Do not edit generated alias files by hand; regenerate them via `npm run build`.

## Git workflow

- Branch: `codex/002-stabilize-clean-routes`
- Commit message example: `Stabilize Trade OS clean routes`
- Do not push unless instructed.

## Steps

### Step 1: Add explicit local serve scripts

In `package.json`, add scripts that remove ambiguity:

- `serve`: runs `python3 tools/serve-local.py --view trade-os`.
- `serve:portfolio`: optional, runs `python3 tools/serve-local.py --view portfolio`.

Do not replace the Python server with plain `http.server`.

**Verify**: `npm run serve -- --no-open` starts the app; stop it after confirming the URL appears.

### Step 2: Add alias freshness verification to build and a read-only checker

Extend `scripts/vercel-build.mjs` so after writing each alias, it verifies the alias content matches the source content byte-for-byte. If not, throw.

Also add a read-only route alias check, either as a small script or as a `node scripts/vercel-build.mjs --check-routes` mode, that compares the current alias files against their source files without rewriting them. Expose it as `npm run check:routes`. This is the piece that catches stale aliases before someone runs the build.

Also consider writing a small JSON build stamp into `public/data/manifest.json` only if it already fits the build flow; do not invent a new deployment mechanism.

**Verify**:

```bash
npm run build
npm run check:routes
```

Expected: both exit 0; `check:routes` fails if an alias differs from its source.

### Step 3: Add route assertions to UI tests

Using Plan 001's Playwright suite, add or keep assertions that:

- `/trade-os/` and `/trade-os` both load the dashboard shell.
- `/portfolio/` still loads the dashboard shell.
- `/ai-thesis-core/` still loads its page.
- A direct `/symbol/NVDA` request returns the symbol shell, not a 404.

**Verify**: `npm run test:ui` -> route tests pass.

### Step 4: Update README

Make the Quick Start direct:

- use `npm run serve` for the dashboard/trade OS.
- mention `python3 tools/serve-local.py --view portfolio` for portfolio view.
- explicitly avoid `file://` and plain `python3 -m http.server` for development.

**Verify**: read the README Quick Start and ensure there is only one recommended local dev path.

## Test plan

- UI route tests from Plan 001 must pass.
- Build must regenerate alias files.
- Python tests must still pass.

## Done criteria

- [ ] `npm run serve -- --no-open` starts the custom server.
- [ ] `npm run build` verifies alias freshness.
- [ ] `npm run check:routes` exists and fails on stale aliases.
- [ ] UI tests cover clean route aliases.
- [ ] README no longer leaves room for `file://` or plain static server confusion.
- [ ] `plans/README.md` status row updated.

## STOP conditions

- Vercel deployment requires a different route alias behavior than local dev.
- Plan 001 has not landed and no UI test command exists.
- Alias verification would require committing generated data unrelated to this change.

## Maintenance notes

Any future clean route should be added in both `tools/serve-local.py` and `scripts/vercel-build.mjs`, with a matching UI smoke test.
