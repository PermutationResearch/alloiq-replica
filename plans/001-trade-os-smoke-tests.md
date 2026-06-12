# Plan 001: Add Trade OS browser smoke tests

> **Executor instructions**: Follow this plan step by step. Run every verification command and confirm the expected result before moving on. If a STOP condition occurs, stop and report instead of improvising. When done, update this plan's row in `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ac842a4..HEAD -- package.json public/dashboard.html public/app.js public/styles.css tools/serve-local.py scripts/vercel-build.mjs`
> If any in-scope file changed since this plan was written, compare the Current state excerpts against the live code before proceeding. If they no longer match, STOP.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: LOW
- **Depends on**: none
- **Category**: tests
- **Planned at**: commit `ac842a4`, 2026-06-12

## Why this matters

Trade OS has repeatedly failed in ways a unit test will not catch: clean route 404s, stale generated route aliases, black or unreadable overview hero, broken hash views, and empty Flow/Insiders screens. The repo currently has Python tests, but no browser-level verification for the static app. A small Playwright suite should become the first gate before future UI or data-loader changes.

## Current state

- `package.json` only defines a build script:

```json
// package.json:5
"scripts": {
  "build": "node scripts/vercel-build.mjs"
}
```

- `public/dashboard.html` renders the overview canvas and hash-driven views:

```html
<!-- public/dashboard.html:89 -->
<div class="command-bar dashboard-command-bar">
  <canvas id="overviewShaderBg" class="overview-shader-bg" aria-hidden="true"></canvas>
```

- `tools/serve-local.py` is the intended local server and maps `/trade-os` to `dashboard.html`:

```python
# tools/serve-local.py:15
ROUTES = {
    "/": "index.html",
    "/portfolio": "dashboard.html",
    "/trade-os": "dashboard.html",
```

- Existing verification command from recon:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider
```

Expected today: `12 passed`, with a possible urllib3 LibreSSL warning on macOS.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider` | 12 tests pass |
| Static build | `npm run build` | exit 0, prints static build ready |
| Browser tests | `npm run test:ui` | Playwright tests pass |

## Scope

**In scope**:
- `package.json`
- `package-lock.json` if created by the install command
- `tests/ui/trade-os.spec.*` or `e2e/trade-os.spec.*`
- `playwright.config.*`
- `tools/serve-local.py` only if needed for test-friendly no-open behavior

**Out of scope**:
- Do not redesign UI.
- Do not change app behavior except what is required to make it testable.
- Do not commit generated data changes unless the operator explicitly wants generated fixtures updated.

## Git workflow

- Branch: `codex/001-trade-os-smoke-tests`
- Commit message style matches recent short imperative commits, for example `Add review UI primitives`.
- Do not push unless instructed.

## Steps

### Step 1: Add Playwright test tooling

Add Playwright as a dev dependency and add scripts:

- `test:ui`: runs Playwright.
- `test:ui:headed`: optional headed mode.

Create `playwright.config.*` with a local web server command that uses the repo server:

```bash
python3 tools/serve-local.py --port 3000 --view trade-os --no-open
```

Use `http://127.0.0.1:3000` as the base URL. Configure retries conservatively, and keep screenshots/traces on failure. If the canvas pixel test needs PNG decoding, add a tiny dev dependency such as `pngjs` and record it in the lockfile; do not invent a custom binary parser inside the test.

**Verify**: `npm run test:ui -- --list` -> lists the new tests without running them.

### Step 2: Cover clean routes and hash views

Create browser tests for:

- `/trade-os/` returns a page with title or visible THELMA Trade OS shell.
- `/trade-os/#flow` activates the Flow rail button and shows Flow content, not a 404.
- `/trade-os/#insiders` activates Insiders and shows the Form 4 section.
- `/trade-os/#model-targets` activates Model Portfolio and shows model target content.

Assert against stable semantic text and selectors already present in the HTML, such as `.rail-button.active`, `#overviewShaderBg`, and the relevant view IDs.

**Verify**: `npm run test:ui` -> all tests pass.

### Step 3: Add overview canvas pixel regression

In the `/trade-os/` test, wait for `#overviewShaderBg` to have nonzero client width and height. Use Playwright screenshot or canvas evaluation to assert the canvas is not blank:

- sample several pixels using `canvas.getContext("webgl")` is not reliable after WebGL draw; prefer `page.screenshot({ clip })`, parse it with the chosen PNG helper, and check that the clipped buffer contains more than one color/luminance bucket.
- Assert the overview copy remains readable by checking visible hero text and that no canvas covers it with higher z-index.

Also add a negative assertion for the requested cleanup:

- no visible square-grid-only overlay should dominate the hero.
- no fixed decorative circle element should exist in the bottom-right. Use selector-level checks if such classes exist; otherwise keep this as a screenshot/pixel assertion.

**Verify**: `npm run test:ui` -> overview test passes locally.

### Step 4: Document the gate

Update `README.md` with the new UI test command and the intended local server command. Keep it short.

**Verify**:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider
npm run build
npm run test:ui
```

All exit 0.

## Test plan

- New Playwright tests cover clean route load, hash navigation for Flow/Insiders/Model Portfolio, overview canvas nonblank rendering, and absence of a 404 page.
- Existing Python tests must still pass.

## Done criteria

- [ ] `npm run test:ui` exists and passes.
- [ ] `/trade-os/`, `/trade-os/#flow`, `/trade-os/#insiders`, and `/trade-os/#model-targets` are covered.
- [ ] The overview canvas test fails if the canvas is blank.
- [ ] `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider` passes.
- [ ] `npm run build` passes.
- [ ] `plans/README.md` status row updated.

## STOP conditions

- Playwright install is blocked by the environment.
- `tools/serve-local.py` cannot serve the app on a deterministic port.
- Current `dashboard.html` no longer contains `#overviewShaderBg`.
- Passing the tests requires changing unrelated UI behavior.

## Maintenance notes

Future UI changes should add a test when they touch route loading, hash navigation, overview visuals, Flow, Insiders, or Model Portfolio. The first review question for Trade OS UI PRs should become: did `npm run test:ui` pass?
