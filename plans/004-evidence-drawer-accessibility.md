# Plan 004: Make EvidenceDrawer keyboard-safe and accessible

> **Executor instructions**: Follow this plan step by step. Run every verification command and confirm the expected result before moving on. If a STOP condition occurs, stop and report instead of improvising. When done, update this plan's row in `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ac842a4..HEAD -- public/app.js public/styles.css public/dashboard.html`
> If in-scope files changed, compare Current state excerpts against live code before proceeding. If they no longer match, STOP.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: accessibility
- **Planned at**: commit `ac842a4`, 2026-06-12

## Why this matters

The evidence drawer is the right product pattern for provenance, but it currently behaves like a sliding aside rather than an accessible dialog. It focuses the close button and closes on Escape, but lacks dialog semantics, focus restoration, focus containment, and background inert handling. This matters because review rows and provenance controls are core Trade OS interactions.

## Current state

- Evidence button registration is embedded in `public/app.js`:

```js
// public/app.js:781
function evidenceButtonTemplate(record, label = "Evidence") {
  const id = registerEvidenceRecord(record);
  return `<button type="button" class="evidence-trigger" data-evidence-id="${escapeAttribute(id)}">${escapeHtml(label)}</button>`;
}
```

- Drawer creation:

```js
// public/app.js:854
function openEvidenceDrawer(id) {
  const record = state.evidenceRecords.get(id);
  if (!record) return;
  let drawer = document.getElementById("evidenceDrawer");
```

- Current close behavior:

```js
// public/app.js:893
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeEvidenceDrawer();
});
```

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider` | tests pass |
| Build | `npm run build` | exit 0 |
| UI tests | `npm run test:ui` | evidence drawer test passes, if Plan 001 exists |

## Scope

**In scope**:
- `public/app.js`
- `public/styles.css`
- Playwright tests if Plan 001 has landed

**Out of scope**:
- Do not redesign evidence content.
- Do not move primitives into modules in this plan; that is Plan 006.
- Do not introduce a framework.

## Git workflow

- Branch: `codex/004-evidence-drawer-accessibility`
- Commit message example: `Make evidence drawer accessible`
- Do not push unless instructed.

## Steps

### Step 1: Add dialog semantics

When creating `#evidenceDrawer`, set:

- `role="dialog"`
- `aria-modal="true"`
- `aria-labelledby` pointing to the drawer title
- `aria-hidden` still allowed for CSS state, but do not rely on it as the only accessibility signal

Give the rendered title a stable ID, for example `evidenceDrawerTitle`.

**Verify**: in browser devtools or Playwright, `#evidenceDrawer[role="dialog"][aria-modal="true"]` exists after opening evidence.

### Step 2: Restore focus on close

Track the trigger element that opened the drawer. On close:

- hide the drawer.
- restore focus to the trigger if it still exists.
- clear active drawer state.

**Verify**: manually or with Playwright, click an Evidence button, press Escape, and confirm focus returns to the same Evidence button.

### Step 3: Trap Tab inside the drawer

While open, handle Tab and Shift+Tab so focus cycles through focusable elements in the drawer. At minimum this includes the close button and any links/buttons added later.

Do not trap focus when the drawer is closed.

**Verify**: Playwright can press Tab several times and confirm `document.activeElement` remains inside `#evidenceDrawer` while open.

### Step 4: Add background inert handling

While the drawer is open, prevent keyboard navigation from falling into the page behind it. Prefer setting `inert` on the main app shell if browser support is acceptable for this static app; otherwise apply an `aria-hidden`/focus-guard approach scoped to siblings of `#evidenceDrawer`. Remove the inert/hidden state on close.

Do not make the drawer contents inert. Do not leave the page inert after Escape or close-button dismissal.

**Verify**: with the drawer open, repeated Tab key presses stay inside `#evidenceDrawer`; after close, Tab can reach the main page controls again.

### Step 5: Add a lightweight backdrop or outside-click rule

Either:

- add a real backdrop button/element that closes the drawer, or
- keep the drawer-only design but do not close from arbitrary inside clicks.

Preserve Escape close.

**Verify**: clicking the close control and pressing Escape both close the drawer.

### Step 6: Add regression coverage if UI tests exist

If Plan 001 has landed, add a Playwright test that opens a visible Evidence button in Flow or Model Portfolio and verifies:

- dialog role exists.
- Escape closes.
- focus returns to the trigger.

**Verify**: `npm run test:ui -- --grep Evidence` -> passes.

## Test plan

- Manual keyboard test if no UI suite exists.
- Playwright dialog/focus test if Plan 001 exists.
- Existing Python tests and build still pass.

## Done criteria

- [ ] Drawer has dialog semantics.
- [ ] Escape closes and restores focus.
- [ ] Tab stays inside the open drawer.
- [ ] Background page controls are not tabbable while the drawer is open.
- [ ] Reduced-motion CSS remains respected.
- [ ] Build passes.
- [ ] `plans/README.md` status row updated.

## STOP conditions

- Evidence triggers are no longer buttons.
- The drawer has been replaced by a different component.
- Focus trapping requires rewriting unrelated navigation code.

## Maintenance notes

When Plan 006 extracts primitives, preserve these accessibility behaviors as the contract for the new EvidenceDrawer module.
