# Plan 006: Extract review UI primitives from the monolithic app file

> **Executor instructions**: Follow this plan step by step. Run every verification command and confirm the expected result before moving on. If a STOP condition occurs, stop and report instead of improvising. When done, update this plan's row in `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ac842a4..HEAD -- public/app.js public/styles.css public/dashboard.html`
> If in-scope files changed, compare Current state excerpts against live code before proceeding. If they no longer match, STOP.

## Status

- **Priority**: P2
- **Effort**: L
- **Risk**: MED
- **Depends on**: `plans/001-trade-os-smoke-tests.md`, `plans/004-evidence-drawer-accessibility.md`
- **Category**: tech-debt
- **Planned at**: commit `ac842a4`, 2026-06-12

## Why this matters

The review primitives requested for Extend-style dense review UI exist, but they live inside `public/app.js`, which is 7,757 lines, and their CSS lives at the tail of an 8,856-line stylesheet. This makes every UI pass riskier than it needs to be. Extracting primitives after tests exist gives future agents a clean place to improve tables, rows, evidence, and URL state without touching unrelated financial rendering code.

## Current state

- `public/app.js` imports one existing module:

```js
// public/app.js:1
import {
  bucketDisplayColor,
  bucketDisplayLabel,
  normalizeBucketId,
  THESIS_BUCKET_COLORS,
} from "./thesis-buckets.js?v=thelma-20260611-extend-ui-pass";
```

- Review/evidence helpers are embedded in `app.js`:

```js
// public/app.js:781
function evidenceButtonTemplate(record, label = "Evidence") {
// public/app.js:794
function dataToolbarTemplate({ meta = "", controls = "" } = {}) {
// public/app.js:803
function dataTableTemplate({ columns = [], rows = [], className = "", caption = "" } = {}) {
```

- CSS primitives are embedded near the end of `styles.css`:

```css
/* public/styles.css:8373 */
/* Extend-style review primitives: one surface and table language across dense review pages. */
.panel,
.core-table-wrap,
```

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider` | tests pass |
| Build | `npm run build` | exit 0 |
| UI tests | `npm run test:ui` | tests pass |

## Scope

**In scope**:
- `public/app.js`
- new `public/review-primitives.js`
- optional new `public/review-primitives.css` if linked from `dashboard.html`
- `public/dashboard.html`
- `public/styles.css` only to remove moved primitive CSS or keep compatibility shims

**Out of scope**:
- Do not redesign the UI.
- Do not change financial calculations or data payloads.
- Do not migrate the whole app to React or a build tool.
- Do not extract unrelated rendering functions in this plan.

## Git workflow

- Branch: `codex/006-extract-review-primitives`
- Commit message example: `Extract review UI primitives`
- Do not push unless instructed.

## Steps

### Step 1: Create a primitive module without behavior changes

Create `public/review-primitives.js` exporting:

- `createEvidenceRegistry()` or equivalent registry object.
- `evidenceButtonTemplate`.
- `evidenceRecordHtml`.
- `openEvidenceDrawer` / `closeEvidenceDrawer` / `wireEvidenceDrawer`, preserving Plan 004 accessibility behavior.
- `reviewSurfaceClass`.
- `reviewRowClass`.
- `dataToolbarTemplate`.
- `dataTableTemplate`.

Pass escaping functions in as dependencies or export local escape helpers if that creates less coupling. Avoid circular imports.

**Verify**: `node --check public/review-primitives.js` -> exit 0.

### Step 2: Import primitives into `app.js`

Update `public/app.js` to import the module. Remove the duplicate helper definitions from `app.js`. Keep public behavior and generated markup unchanged.

Because `dashboard.html` currently imports `app.js` as a module, no bundler is needed.

**Verify**: `node --check public/app.js` -> exit 0.

### Step 3: Decide CSS location

Either:

- keep primitive CSS in `styles.css` with a clear section, or
- move it to `public/review-primitives.css` and link it after `styles.css` in `dashboard.html`.

Prefer the smaller change unless the CSS section keeps growing. If creating a new CSS file, add a cache-busted query string matching existing conventions.

**Verify**: `/trade-os/` loads with no 404 for CSS in browser network panel or Playwright.

### Step 4: Add import/cache-bust hygiene

If the module URL needs cache busting, follow the existing pattern in `app.js`:

```js
import ... from "./thesis-buckets.js?v=thelma-20260611-extend-ui-pass";
```

Use a meaningful version string and update only the affected HTML/script references.

**Verify**: `npm run build` -> generated aliases include the updated imports.

### Step 5: Run regression suite

Run:

```bash
npm run build
npm run test:ui
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider
```

Expected: all pass.

## Test plan

- Existing Playwright tests from Plan 001 must pass.
- Evidence drawer test from Plan 004 must pass.
- Build must pass.
- Python tests must pass.

## Done criteria

- [ ] Review/evidence helper functions are no longer defined in `public/app.js`.
- [ ] `public/review-primitives.js` owns the primitive behavior.
- [ ] Evidence drawer accessibility from Plan 004 is preserved.
- [ ] No visual or route regressions in Playwright.
- [ ] `plans/README.md` status row updated.

## STOP conditions

- Plan 001 tests are missing.
- Plan 004 accessibility behavior has not landed.
- Extracting primitives requires touching broad unrelated render paths.
- Browser module loading fails in the static deployment model.

## Maintenance notes

Future review UI work should modify the primitive module first. Keep `app.js` focused on data adaptation and view rendering.
