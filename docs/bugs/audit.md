# Thelma Finance Production-Readiness Audit

Living audit document for defensive engineering, infrastructure, database/data-contract, performance, quality, and architecture-alignment review.

Last updated: 2026-06-14
Audit status: complete

## Repository Understanding

### Detected Project Type And Stack

The repository is a local/static finance intelligence product branded Thelma Finance. It builds public portfolio, Trade OS, market overview, flow, quant, risk, insider, 13F, and research-alpha snapshots with Python, then serves them as a static Vercel site from `public/`.

- Backend/runtime: Python 3 scripts and package modules under `invest/`, with `requests`, `urllib`, `yfinance`, `pandas`, `numpy`, `scipy`, `cvxpy`, `sklearn`, `statsmodels`, `hmmlearn`, `arch`, and YAML config.
- Frontend/runtime: vanilla ES modules, HTML, CSS, and generated JSON under `public/`.
- Build/deploy: `npm run build` runs `node scripts/vercel-build.mjs`; Vercel serves `public/` via `@vercel/static-build`.
- Package managers: `pip` requirements files and npm for the static build wrapper. No Python lockfile or npm lockfile was detected.
- Database: no server database, ORM, migrations, or SQL schema detected. The persistence layer is filesystem JSON/YAML: `data/latest.json`, `public/data/*.json`, `data/state/*.json`, `data/artifacts/**`, and YAML config under `config/`.

### Main Services And Modules

- `invest/pipeline.py`: CLI entry point for full pipeline, lane artifacts, lane-only runs, and compose/publish flows.
- `invest/engine/builder.py`: main live payload builder and publisher for `latest.json`, `brief.json`, and `flow.json`.
- `invest/pipeline_artifacts.py` and `invest/pipeline_lanes.py`: lane artifact and partial-refresh orchestration.
- `invest/sec_edgar.py`, `invest/insider_edgar.py`, `invest/finra_flow.py`, `invest/external_signals.py`, `invest/prices.py`: public market/external data integrations.
- `invest/portfolio_allocation.py`, `invest/engine/risk_model.py`, `invest/engine/research_alpha.py`, `invest/quant/*`: portfolio construction, quant, risk, and model-target logic.
- `public/app.js`, `public/dashboard.html`, `public/styles.css`: primary Trade OS UI.
- `public/home.js`, `public/portfolio.js`, `public/symbol.js`, `public/ai-thesis-core.js`: supporting static pages.
- `scripts/*.sh`, `scripts/*.py`, `scripts/*.mjs`, `scripts/*.plist`: local/Vercel build, schedule, and snapshot operations.
- `tools/serve-local.py`: local static server with clean route handling.

### Entry Points And Trust Boundaries

- CLI args: `python3 -m invest pipeline`, lane and artifact subcommands, standalone scripts. README and helper scripts also document `python3 -m invest sync-gw`, but the active parser currently does not register that subcommand.
- Files: YAML config under `config/`, generated JSON under `data/` and `public/data/`, optional local portfolio feed files via env/config.
- Env vars: `.env` loader, `THELMA_POSITIONS_FILE`, `THELMA_POSITIONS_URL`, `THELMA_POSITIONS_TOKEN`, legacy `ALLOIQ_*`, `ALPHA_VANTAGE_API_KEY`, freshness/schedule vars.
- Network: SEC EDGAR, yfinance, FINRA, Alpha Vantage, Google/news-like feeds, GitHub/Rob Carver report fetches, optional broker/position feed URL.
- Frontend input: URL paths, hash fragments, query params, browser storage, static JSON payloads rendered into HTML.
- Deployment: Vercel static-build reads committed/generated `public/data/latest.json` and writes route aliases/chunks.

### Highest-Risk And Highest-Value Audit Areas

1. Data freshness and deployment correctness: Vercel deploys static JSON, so stale or partially-written artifacts become production behavior.
2. Filesystem "database" integrity: writes to `data/` and `public/data/` need atomicity, schema validation, and stale/partial-run protection.
3. External data failure modes: provider timeouts, rate limits, fallback behavior, and whether partial states are visible and safe.
4. Frontend payload size/performance: the main `latest.json` snapshot is very large, and chunking is only partially used.
5. Financial-domain correctness: allocation/risk/model-target data must not silently mix stale and fresh blocks or fallback estimates without clear provenance.
6. Operational reproducibility: loose dependencies, missing lockfiles, and local schedules can drift across machines/deploys.
7. Security/hardening: no auth surface was detected, but env/config/network/file inputs and static-site browser hardening still need review.

### Alignment Read

The codebase is trying to feel like a deliberate public portfolio operating system: fast static UI, transparent source freshness, approval-only trade recommendations, and privacy-safe public weights. The largest alignment risks are where that product intent is contradicted by operational details: production deploys depend on generated files already being fresh, JSON writes are not atomic, huge all-in snapshots still leak into the frontend path, and some build-time fallback/patch logic duplicates domain logic outside the Python pipeline.

## Exclusions

Skipped from code audit unless needed for data-contract evidence:

- `public/data/*.json`: generated deploy data; sampled for size/freshness evidence only.
- `data/*.json`, `data/state/*.json`, `data/artifacts/**`, `data/risk_model/**`: generated/cache/state artifacts; sampled when they reveal contract or persistence risks.
- `data/carver/*.txt`: downloaded report inputs; treated as external data, not source.
- `public/assets/*`: static image/logo assets.
- `.venv/`, `.venv-risk/`, `.pytest_cache/`, `.cache/`, `logs/`, `.git/`: dependency, cache, runtime, and VCS internals.
- `.agents/` and `skills-lock.json`: local agent/tooling metadata, currently untracked; not product source.
- `plans/*.md`: prior advisory/implementation-plan documents, not runtime product source, deployment config, tests, or generated data contracts.
- `docs/bugs/audit.md`: this living audit artifact itself; updated as the coverage record rather than audited as product code.

## Coverage Checklist / Scan Log

Legend: pending, in progress, done, skipped.

### Root, Config, Requirements

- [x] `.env.example` - done
- [x] `.gitignore` - done
- [x] `.vercelignore` - done
- [x] `README.md` - done
- [x] `package.json` - done
- [x] `vercel.json` - done
- [x] `requirements/base.txt` - done
- [x] `requirements/quant.txt` - done
- [x] `requirements/risk.txt` - done
- [x] `config/buckets.yaml` - done
- [x] `config/managers.yaml` - done
- [x] `config/quant_theme_universe.yaml` - done
- [x] `config/portfolio_allocation.yaml` - done
- [x] `config/gw_portfolio.yaml` - done
- [x] `config/risk.yaml` - done
- [x] `config/positions_feed.yaml` - done

### Python Pipeline And Integrations

- [x] `invest/__init__.py` - done
- [x] `invest/__main__.py` - done
- [x] `invest/brief.py` - done
- [x] `invest/config.py` - done
- [x] `invest/env.py` - done
- [x] `invest/external_signals.py` - done
- [x] `invest/finra_flow.py` - done
- [x] `invest/freshness.py` - done
- [x] `invest/gw_sync.py` - done
- [x] `invest/insider_edgar.py` - done
- [x] `invest/pipeline.py` - done
- [x] `invest/pipeline_artifacts.py` - done
- [x] `invest/pipeline_lanes.py` - done
- [x] `invest/portfolio_allocation.py` - done
- [x] `invest/positions.py` - done
- [x] `invest/prices.py` - done
- [x] `invest/sec_edgar.py` - done
- [x] `invest/thesis_buckets.py` - done

### Engine Modules

- [x] `invest/engine/__init__.py` - done
- [x] `invest/engine/benchmark.py` - done
- [x] `invest/engine/builder.py` - done
- [x] `invest/engine/carver_sizing.py` - done
- [x] `invest/engine/commodity_cycle.py` - done
- [x] `invest/engine/consensus.py` - done
- [x] `invest/engine/flow_portfolio.py` - done
- [x] `invest/engine/ideas.py` - done
- [x] `invest/engine/macro.py` - done
- [x] `invest/engine/manager_enrich.py` - done
- [x] `invest/engine/methodology.py` - done
- [x] `invest/engine/portfolio_construction.py` - done
- [x] `invest/engine/research_alpha.py` - done
- [x] `invest/engine/risk_model.py` - done
- [x] `invest/engine/run_profile.py` - done
- [x] `invest/engine/scoring.py` - done
- [x] `invest/engine/sizing.py` - done
- [x] `invest/engine/state.py` - done
- [x] `invest/engine/trading_engine.py` - done

### Quant Modules

- [x] `invest/quant/__init__.py` - done
- [x] `invest/quant/builder.py` - done
- [x] `invest/quant/constants.py` - done
- [x] `invest/quant/core.py` - done (legacy active core covered by AUDIT-012)
- [x] `invest/quant/data_cache.py` - done
- [x] `invest/quant/deflated_sharpe.py` - done
- [x] `invest/quant/engine.py` - done
- [x] `invest/quant/factor_signs.py` - done
- [x] `invest/quant/fundamentals_cache.py` - done
- [x] `invest/quant/metrics_history.py` - done
- [x] `invest/quant/regimes.py` - done
- [x] `invest/quant/research_metrics.py` - done
- [x] `invest/quant/risk.py` - done
- [x] `invest/quant/scoring.py` - done
- [x] `invest/quant/universe.py` - done
- [x] `invest/quant/validation.py` - done

### Carver And MCP

- [x] `invest/carver/__init__.py` - done
- [x] `invest/carver/fetch.py` - done
- [x] `invest/carver/market_read.py` - done
- [x] `invest/carver/parse.py` - done
- [x] `invest/mcp/__init__.py` - done
- [x] `invest/mcp/yfinance_provider.py` - done
- [x] `invest/mcp/yfinance_server.py` - done

### Frontend

- [x] `public/ai-thesis-core.html` - done
- [x] `public/ai-thesis-core/index.html` - done (clean-route alias of `public/ai-thesis-core.html`)
- [x] `public/index.html` - done
- [x] `public/symbol.js` - done
- [x] `public/styles.css` - done
- [x] `public/model-targets/index.html` - done (clean-route alias of `public/dashboard.html`)
- [x] `public/thesis-buckets.js` - done
- [x] `public/branding.js` - done
- [x] `public/risk-model/index.html` - done (clean-route alias of `public/dashboard.html`)
- [x] `public/home.js` - done
- [x] `public/dashboard.html` - done
- [x] `public/ai-thesis-core.js` - done
- [x] `public/symbol.html` - done
- [x] `public/trade-os/index.html` - done (clean-route alias of `public/dashboard.html`)
- [x] `public/portfolio/index.html` - done (clean-route alias of `public/dashboard.html`; see AUDIT-014)
- [x] `public/portfolio.js` - done
- [x] `public/manifest.webmanifest` - done
- [x] `public/app.js` - done
- [x] `public/favicon.svg` - done
- [x] `public/portfolio.html` - done

### Scripts, Tools, Scheduling

- [x] `scripts/refresh-allocation-ldrc.py` - done
- [x] `scripts/com.alloiq.pipeline.catchup.plist` - done
- [x] `scripts/refresh-carver.sh` - done
- [x] `scripts/patch-flow-portfolio-block.py` - done
- [x] `scripts/com.thelma.pipeline.postmarket.plist` - done
- [x] `scripts/com.thelma.pipeline.carver-evening.plist` - done
- [x] `scripts/crontab.example` - done
- [x] `scripts/com.thelma.pipeline.premarket.plist` - done
- [x] `scripts/build-etf-issuer-holdings.py` - done
- [x] `scripts/com.thelma.pipeline.weekly.plist` - done
- [x] `scripts/com.alloiq.pipeline.premarket.plist` - done
- [x] `scripts/com.alloiq.pipeline.postmarket.plist` - done
- [x] `scripts/sync-quant-core.sh` - done
- [x] `scripts/patch-research-alpha.py` - done
- [x] `scripts/com.alloiq.pipeline.weekly.plist` - done
- [x] `scripts/toraniko-risk-runner.py` - done
- [x] `scripts/install-schedule.sh` - done
- [x] `scripts/sync-gw-portfolio.sh` - done
- [x] `scripts/com.thelma.pipeline.catchup.plist` - done
- [x] `scripts/build-toraniko-risk-snapshot.py` - done
- [x] `scripts/refresh-if-stale.sh` - done
- [x] `scripts/vercel-build.mjs` - done
- [x] `scripts/run-pipeline.sh` - done
- [x] `scripts/run-quant-snapshot.sh` - done
- [x] `scripts/build-flow-payload.py` - done
- [x] `tools/serve-local.py` - done

### Tests

- [x] `tests/test_insider_edgar.py` - done
- [x] `tests/test_research_alpha_deployment.py` - done
- [x] `tests/test_portfolio_allocation.py` - done
- [x] `tests/test_risk_model_attribution.py` - done
- [x] `tests/test_pipeline_lanes.py` - done
- [x] `tests/test_portfolio_construction.py` - done

### Deprecated / Legacy

- [x] `apps/quant_portfolio/.streamlit/config.toml` - done
- [x] `apps/quant_portfolio/app.py` - skipped (deprecated Streamlit-era surface; sampled and covered by AUDIT-012)
- [x] `apps/quant_portfolio/DEPRECATED.md` - done

## Findings

### AUDIT-001 - Vercel Build Ships Whatever Generated JSON Was Already Committed

- Category: infrastructure
- Severity: High
- Confidence: High
- File path and exact line numbers:
  - `package.json:5-7`
  - `vercel.json:5-13`
  - `.vercelignore:9-22`
  - `scripts/vercel-build.mjs:4-17`
- Why it matters: Production freshness depends on the repo already containing a fresh `public/data/latest.json`. A Vercel deploy can succeed even when the market snapshot is stale, partially generated, or locally dirty because the build step only reads existing JSON and rechunks it.
- Technical problem: `npm run build` runs only `node scripts/vercel-build.mjs`; Vercel installs npm packages and executes static-build, but no Python pipeline or freshness gate runs. `.vercelignore` excludes Python source, requirements, config, data, tests, and most scripts from the Vercel upload, so the deployment artifact is intentionally disconnected from the Python build pipeline. `scripts/vercel-build.mjs` requires `public/data/latest.json` and reads it directly as the source of truth.
- Concrete fix: Add a build-time freshness assertion before chunk generation. The safer production path is to run a deterministic publish step before Vercel chunking or to fail the build when `latest.freshness.status` is not ok/current, `site.built_at` exceeds the allowed age, or required screen blocks are missing. If network-heavy pipeline work cannot run on Vercel, add a CI job that produces and validates the generated JSON before deployment and have Vercel deploy only that artifact.
- Expected benefit: resilience, infrastructure correctness, auditability, and freshness alignment.
- Risk if left unfixed: users can see outdated portfolio/risk/flow recommendations after a successful deploy, and the deployment signal becomes disconnected from data correctness.
- How I found this: I read the deployment config and build script after mapping the repo. The Vercel config points to static-build, `package.json` has only a Node chunking build, and the build script reads `public/data/latest.json` directly. The dirty worktree also currently contains many modified generated `public/data/*.json` files, confirming generated data is part of the deploy surface.

### AUDIT-002 - Public Snapshot Writes Are Non-Atomic

- Category: infrastructure
- Severity: Medium
- Confidence: High
- File path and exact line numbers:
  - `invest/engine/builder.py:1300-1317`
  - `invest/pipeline_artifacts.py:42-66`
  - `invest/pipeline_artifacts.py:90-125`
  - `scripts/vercel-build.mjs:206-223`
  - `scripts/run-quant-snapshot.sh:40-42`
  - `scripts/build-flow-payload.py:23-25`
  - `scripts/refresh-carver.sh:43-52`
  - `invest/quant/metrics_history.py:56-62`
  - `scripts/build-etf-issuer-holdings.py:265-268`
  - `scripts/build-toraniko-risk-snapshot.py:113-117`
  - `scripts/toraniko-risk-runner.py:179-180`
- Why it matters: The system's effective database is JSON on disk. A crash, interrupted pipeline, concurrent scheduled run, or disk write error can leave `latest.json`, `brief.json`, `flow.json`, lane artifacts, or chunk manifests half-written while the frontend or a later compose step reads them.
- Technical problem: Writers open final paths directly with `open(..., "w")`, `Path.write_text`, or `writeFile`. There is no write-to-temp, `fsync`, or atomic `replace` boundary, and related files are updated one by one without a manifest transaction. One-off refresh scripts also patch `latest.json`, `flow.json`, Carver blocks, quant history, ETF issuer holdings, and Toraniko risk-model snapshots directly, so the risk is not limited to the main pipeline.
- Concrete fix: Introduce shared atomic JSON writers in Python and Node: serialize to a sibling temp file, flush/fsync when practical, then `os.replace`/`rename` into place. For multi-file publish, write versioned artifacts first, then atomically replace a small manifest pointer last so readers either see the old complete snapshot or the new complete snapshot.
- Expected benefit: correctness, resilience, data integrity, and operational diagnosability.
- Risk if left unfixed: a transient publish failure can produce invalid JSON, mismatched chunks, or mixed old/new lane state that looks like valid market data.
- How I found this: I traced the full publish path from `invest/pipeline.py` into `publish`, then into lane artifact writing and Vercel chunk writing. Every critical writer targets the final public/data path directly.

### AUDIT-003 - Frontend Still Downloads The 14 MB Full Snapshot On A Timer

- Category: performance
- Severity: Medium
- Confidence: High
- File path and exact line numbers:
  - `public/app.js:401-427`
  - `public/app.js:470-487`
  - `public/app.js:561-590`
  - `public/app.js:648-674`
  - `public/home.js:22-46`
  - `public/portfolio.js:20-24`
  - `public/symbol.js:14-18`
  - `public/ai-thesis-core.js:24-28`
- Why it matters: The chunked view architecture is meant to make Trade OS feel fast, but the app schedules a deferred full `latest.json` load and refreshes it every five minutes. Current `public/data/latest.json` is about 14 MB, while view chunks like market/flow are already near 1 MB each.
- Technical problem: `scheduleDeferredLatestLoad` calls `ensureLatestData`, `loadLatestData` fetches `/data/latest.json?ts=...` with `cache: "no-store"`, and `init` installs a five-minute interval that forces the full payload refresh. `ensureViewData` can load chunks, but the full payload path still becomes the dominant steady-state cost. Standalone pages compound this by fetching the full snapshot directly; `home.js` has a chunk-first path but falls back to full latest.
- Concrete fix: Make chunked data the primary steady-state contract. Refresh only `manifest.json` and the active view chunk on the interval; load `latest.json` only for explicit fallback/debug or for screens that truly require unchunked fields. Give portfolio, symbol, and AI Core dedicated chunks or endpoint-shaped JSON files. Add byte-budget checks to `scripts/vercel-build.mjs` and tests so a view chunk cannot silently grow past the intended budget.
- Expected benefit: speed, lower bandwidth, lower memory pressure, and better mobile performance.
- Risk if left unfixed: slow first interaction on constrained devices, recurring bandwidth waste, and page jank when the browser parses/render-merges a huge JSON payload.
- How I found this: I inspected the frontend loader after seeing the Vercel build create chunks and measured file sizes with `du -h`: `public/data/latest.json` is 14 MB, `public/app.js` is 320 KB, and `public/styles.css` is 172 KB. The code still schedules and forces full payload fetches.

### AUDIT-004 - Python Dependencies Are Unlocked And Broadly Floating

- Category: infrastructure
- Severity: Medium
- Confidence: High
- File path and exact line numbers:
  - `requirements/base.txt:1-15`
  - `requirements/risk.txt:3-7`
  - `requirements/quant.txt:1-2`
- Why it matters: This pipeline does financial ranking, optimization, and model construction. Floating dependency ranges can change numerical behavior, provider APIs, JSON output shape, and build success without a code change.
- Technical problem: Requirements use lower bounds such as `pandas>=2.0`, `numpy>=1.24`, `cvxpy>=1.4`, `yfinance>=0.2.40`, and `toraniko>=1.1.1`. No lockfile or constraints file was detected. The only upper bound observed is `urllib3>=1.26,<2`.
- Concrete fix: Add a generated constraints/lock file for the production pipeline environment and a separate optional lock/constraints file for risk-provider extras. Keep direct requirements readable, but install/deploy with `pip install -r requirements/base.txt -c requirements/constraints.txt`. Add a scheduled dependency refresh workflow with tests and payload contract checks.
- Expected benefit: reproducibility, correctness, incident containment, and easier rollback.
- Risk if left unfixed: a routine install can change solver behavior, yfinance response handling, or pandas/numpy semantics and silently alter public recommendations.
- How I found this: I checked package manifests and lockfiles during recon. `requirements/*.txt` contain broad ranges, and no `requirements/*.lock`, `constraints.txt`, `poetry.lock`, `uv.lock`, or npm lockfile exists in the product source inventory.

### AUDIT-005 - Optional HTTP Position Feed Can Send Bearer Tokens To Any Configured URL

- Category: security
- Severity: Medium
- Confidence: Medium
- File path and exact line numbers:
  - `invest/positions.py:128-154`
  - `invest/positions.py:180-194`
- Why it matters: Portfolio positions are a trust boundary. A misconfigured env var or config file can direct the pipeline to an arbitrary URL and attach `THELMA_POSITIONS_TOKEN` as a bearer token. Failures also print the URL via exception/detail paths.
- Technical problem: `_from_http` accepts `THELMA_POSITIONS_URL`/config URL without scheme or host validation, unconditionally adds `Authorization` when the token exists, and returns/logs details containing the URL. There is no HTTPS requirement, allowlist, or redaction of URL credentials/query strings.
- Concrete fix: Require `https://` for token-bearing feeds, optionally allow `http://127.0.0.1` for local development without tokens, validate hostnames against an allowlist in `config/positions_feed.yaml`, and redact URLs in success/failure details before printing or publishing. Add tests for token-not-sent-to-plain-http and URL redaction.
- Expected benefit: security, privacy, and safer operational configuration.
- Risk if left unfixed: an accidental bad env/config value can leak a bearer token or private position endpoint details into logs or public-ish status metadata.
- How I found this: I followed the optional position feed documented in `README.md` into `invest/positions.py`, then inspected how env URL and token values are combined and how loader errors are printed by the fallback loop.

### AUDIT-006 - Missing Screen Blocks Do Not Downgrade Overall Freshness

- Category: correctness
- Severity: High
- Confidence: High
- File path and exact line numbers:
  - `invest/freshness.py:29-43`
  - `invest/freshness.py:121-134`
  - `invest/freshness.py:137-163`
  - `invest/freshness.py:202-220`
- Why it matters: The product tells users whether a snapshot is actionable. If a required screen block is missing but source rows are ok and the build is recent, the overall freshness status can still be `ok`, while missing inputs merely record a warning.
- Technical problem: `build_freshness_contract` computes `missing_inputs` from `_missing_block_inputs`, but `_overall_status` never receives or checks that list. `_block_statuses_for_overall` only evaluates keys already present in the payload, so absent required blocks are filtered out instead of forcing `partial` or `failed`.
- Concrete fix: Treat required screen blocks as part of the overall status contract. Pass `missing_inputs` into `_overall_status`, or better, have `_block_statuses_for_overall` evaluate every required block key and return `failed` for absent critical blocks. Add tests for a payload with ok source rows but missing `market_overview`, `model_targets`, or `engine`.
- Expected benefit: correctness, resilience, and stronger actionability guarantees.
- Risk if left unfixed: a deploy can present a green freshness summary while key Trade OS screens are empty, stale, or missing, which is especially dangerous for a finance dashboard.
- How I found this: I read the freshness builder after tracing pipeline publish and lane compose. The code builds missing-block warnings, then computes status through a separate path that ignores missing blocks unless their keys happen to exist.

### AUDIT-007 - Pipeline Reads Pickle Cache Files During Normal Risk Builds

- Category: security
- Severity: Medium
- Confidence: High
- File path and exact line numbers:
  - `invest/quant/fundamentals_cache.py:48-58`
  - `invest/engine/risk_model.py:387-398`
  - `scripts/build-etf-issuer-holdings.py:85-93`
  - `scripts/build-toraniko-risk-snapshot.py:32-40`
- Why it matters: Pickle is executable deserialization. These paths read `data/fundamentals/*.pkl` during normal quant/risk model work, so the filesystem cache becomes a code-execution boundary if cache artifacts are copied between machines, restored from CI/artifacts, or modified by another local process.
- Technical problem: Fundamental snapshots are stored and loaded with `pickle.load`/`pickle.loads`. The code catches exceptions and falls back quietly, but successful malicious or corrupted pickle payloads can execute before type checks run.
- Concrete fix: Migrate the fundamentals cache to JSON/Parquet/Arrow with explicit schemas for `info` and tabular fundamentals. If pandas objects must be cached, use a non-executable format such as parquet/feather for frames plus JSON for metadata. Add a one-time cache invalidation/migration that ignores existing `.pkl` files by default.
- Expected benefit: security, maintainability, and safer artifact portability.
- Risk if left unfixed: a poisoned local/generated cache can execute code when risk or ETF snapshot scripts read fundamentals.
- How I found this: I searched for deserialization and interpreter boundaries after reading the risk/model modules. The pickle imports are not isolated to deprecated code; they are in active risk and snapshot paths.

### AUDIT-008 - Static Deployment Lacks Browser Hardening Headers

- Category: security
- Severity: Low
- Confidence: High
- File path and exact line numbers:
  - `vercel.json:17-35`
- Why it matters: The site is static, but it renders a large amount of external market/news/provider text into HTML templates. Defense-in-depth headers reduce impact if a future escaping mistake, asset injection, or unexpected third-party browser behavior slips in.
- Technical problem: Vercel headers only set `Cache-Control` for HTML and JSON. There is no `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, or `Permissions-Policy`.
- Concrete fix: Add a static-site CSP that allows self scripts/styles plus required Google Fonts domains, blocks object/embed, constrains images to self/data, and sets `base-uri 'self'`. Add `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer-when-downgrade` or stricter, and a minimal `Permissions-Policy` disabling unused APIs.
- Expected benefit: security and browser hardening.
- Risk if left unfixed: a future HTML rendering bug or unexpected asset type can execute with fewer browser-side constraints.
- How I found this: I reviewed the static deployment config after auditing frontend render paths. The app appears careful about escaping, so this is a hardening gap rather than an active XSS finding.

### AUDIT-009 - Quant Universe Drops Every Optional Symbol It Tries To Add

- Category: bug
- Severity: High
- Confidence: High
- File path and exact line numbers:
  - `invest/quant/universe.py:164-177`
  - `invest/quant/universe.py:187-203`
  - `invest/quant/builder.py:79-93`
  - `scripts/run-quant-snapshot.sh:27-37`
- Why it matters: The active quant run is supposed to include GW holdings, managers, AI thesis names, watchlist names, consensus names, and the quant research list up to a cap. Instead, after mandatory symbols are added, every optional watchlist/consensus/core ticker that passes `add(optional, sym)` is already in `seen`, so the append loop skips it.
- Technical problem: `build_quant_universe` uses a single `seen` set both to dedupe symbols while collecting optional names and to decide whether optional names should be appended to `result`. Since `add(optional, sym)` calls `seen.add(s)` before appending to `optional`, `if sym not in seen` is false for all optional entries at `lines 197-203`.
- Concrete fix: Use separate sets for collection and final result, or append optional symbols directly when they are first accepted and the cap allows it. A minimal safe fix is to keep `seen_collect` for dedupe across mandatory/optional inputs, create `result_seen = set(mandatory)`, and append optional symbols whose symbol is not in `result_seen` until the cap is reached. Add a unit test where `gw={"AAPL": 1.0}`, `watchlist=["MSFT"]`, and mocked `qcore.tickers=["NVDA"]`; the returned universe should include `MSFT` and `NVDA` when the cap permits.
- Expected benefit: correctness, quant coverage, and alignment with the documented priority list.
- Risk if left unfixed: the quant block silently excludes watchlist/consensus/research symbols, reducing opportunity coverage while reporting a normal successful run.
- How I found this: I followed the quant snapshot path from `scripts/run-quant-snapshot.sh` into `invest.quant.builder.build_quant_block`, then into `build_quant_universe`. The docstring claims optional watchlist/consensus/core symbols are lower-priority additions, but the shared `seen` set means they can never pass the final append condition. This was confirmed by reading the exact collection and append loops.

### AUDIT-010 - Documented GW Sync CLI Is Not Registered

- Category: correctness
- Severity: Medium
- Confidence: High
- File path and exact line numbers:
  - `README.md:40-46`
  - `scripts/sync-gw-portfolio.sh:23`
  - `invest/pipeline.py:72-143`
  - `invest/gw_sync.py:68-87`
- Why it matters: The README and helper script tell operators to run `python3 -m invest sync-gw`, but the active `invest.pipeline.main` parser only registers `pipeline`, `artifacts`, and `lane`. The sync helper exists but is unreachable from the documented command.
- Technical problem: `invest/__main__.py` delegates to `invest.pipeline.main`, and that parser never creates a `sync-gw` subparser or calls `sync_gw_portfolio`. Running `python3 -m invest sync-gw --help` returns `invalid choice: 'sync-gw' (choose from 'pipeline', 'artifacts', 'lane')` after expensive imports.
- Concrete fix: Add a lightweight `sync-gw` subparser before full pipeline-only execution paths if possible. Wire `--url`, `--from-file`, and an optional `--target` into `invest.gw_sync.sync_gw_portfolio`, and add a CLI smoke test that checks `python3 -m invest sync-gw --help` exits successfully without requiring market-data dependencies.
- Expected benefit: correctness, operational reliability, and better portfolio-sync auditability.
- Risk if left unfixed: operators cannot use the documented sync path, so `config/gw_portfolio.yaml` can drift from the upstream portfolio while local scripts appear to offer a refresh path that does not work.
- How I found this: While verifying the GW sync risk, I searched every `sync-gw` reference. The only call site was the shell wrapper, while `invest/pipeline.py` did not register the command. I then ran the documented help command and confirmed the parser rejects `sync-gw`.

### AUDIT-011 - GW Sync Can Overwrite Canonical Weights From Unvalidated Input

- Category: security
- Severity: Medium
- Confidence: High
- File path and exact line numbers:
  - `invest/gw_sync.py:17-50`
  - `invest/gw_sync.py:53-65`
  - `invest/gw_sync.py:68-87`
  - `README.md:40-48`
- Why it matters: `config/gw_portfolio.yaml` is the canonical public weight source when the private position feed is not used. The sync code accepts an arbitrary URL or file path, parses weights with minimal sanity checks, then overwrites that canonical YAML in place.
- Technical problem: `_load_payload` accepts any URL scheme/host supported by `urlopen` and any caller-provided source path. `_parse_positions` only requires symbol plus one weight field; it does not reject negative weights, absurd weights, duplicate symbols, totals far from expected portfolio weight, or unexpected payload provenance. The write to `target_path` is non-atomic.
- Concrete fix: Once the CLI is restored, treat this as a privileged config import. Require `https://` and an allowlisted hostname for URL syncs, restrict file imports to repo-local or explicitly approved paths, validate symbols and weight ranges, collapse/reject duplicates, warn or fail when total weights are outside a configured tolerance, and write through an atomic temp-file replace. Add a dry-run mode that prints proposed changes before overwriting `config/gw_portfolio.yaml`.
- Expected benefit: security, correctness, data integrity, and safer operations.
- Risk if left unfixed: a typo, stale file, bad upstream payload, or unexpected URL can replace the portfolio weights that drive every downstream score, target, and public portfolio comparison.
- How I found this: I traced the documented GW sync command into `scripts/sync-gw-portfolio.sh` and `invest/gw_sync.py`. The loader, parser, and writer are small enough to inspect fully; no validation boundary, allowlist, dry-run, or atomic write exists around the canonical YAML update.

### AUDIT-012 - Active Quant Pipeline Still Depends On A Deprecated Streamlit-Era Core

- Category: alignment
- Severity: Medium
- Confidence: High
- File path and exact line numbers:
  - `invest/quant/engine.py:30-58`
  - `invest/quant/core.py:1-5`
  - `invest/quant/core.py:10-55`
  - `invest/quant/core.py:4901-4935`
  - `apps/quant_portfolio/DEPRECATED.md:1-8`
  - `scripts/sync-quant-core.sh:1-7`
- Why it matters: The product has moved toward a headless static Trade OS pipeline, but the active quant engine imports a 5k-line module that still contains Streamlit-shaped UI code, a local `st` shim, and an app-style `main()`. The deprecated app instructions say to edit `~/quant_portfolio_core.py` and copy it into the repo.
- Technical problem: `invest.quant.engine` treats `invest.quant.core` as the core numerical API, but that module mixes factor logic, network/data fetching, UI controls, plotting, cache semantics, and deprecated app affordances. `scripts/sync-quant-core.sh` can overwrite the production module from a home-directory file outside review of the repo's normal source tree.
- Concrete fix: Split `invest/quant/core.py` into a tested library layer and a retired UI wrapper. Move pure numerical/data functions into smaller modules with explicit public APIs, keep any Streamlit/demo surface outside the production import path, delete or quarantine `sync-quant-core.sh`, and add tests around the APIs used by `invest.quant.engine`.
- Expected benefit: maintainability, architecture alignment, safer review boundaries, and more reliable quant changes.
- Risk if left unfixed: production quant behavior can drift through a legacy UI-shaped module or a local home-directory sync, making bugs harder to review, test, and reproduce.
- How I found this: I followed `run_quant_snapshot` and saw it imports `invest.quant.core` as `_core`. The top of `core.py` declares a Streamlit shim, the bottom still has full UI controls in `main()`, and the deprecated app tells maintainers to edit and sync a home-directory file into the active module. That contradicts the current headless pipeline architecture.

### AUDIT-013 - Legacy And Current LaunchAgents Can Schedule Duplicate Pipeline Runs

- Category: infrastructure
- Severity: High
- Confidence: Medium
- File path and exact line numbers:
  - `scripts/com.alloiq.pipeline.premarket.plist:5-26`
  - `scripts/com.thelma.pipeline.premarket.plist:5-26`
  - `scripts/com.alloiq.pipeline.postmarket.plist:5-26`
  - `scripts/com.thelma.pipeline.postmarket.plist:5-26`
  - `scripts/com.alloiq.pipeline.weekly.plist:5-24`
  - `scripts/com.thelma.pipeline.weekly.plist:5-24`
  - `scripts/com.alloiq.pipeline.catchup.plist:5-18`
  - `scripts/com.thelma.pipeline.catchup.plist:5-18`
  - `scripts/install-schedule.sh:17-30`
- Why it matters: The repo contains both old `com.alloiq.pipeline.*` and current `com.thelma.pipeline.*` LaunchAgent definitions with the same commands, run times, working directory, and log files. If the old agents were installed before the rename and the current installer is run, the same pipeline can start twice at premarket, postmarket, weekly, or login catch-up time.
- Technical problem: `install-schedule.sh` installs and bootstraps only `com.thelma.pipeline.*` agents; it does not boot out or remove existing `com.alloiq.pipeline.*` agents. The legacy plist files remain in the repo and define separate labels, so launchd can keep both families active. Since the pipeline writes shared JSON files without an inter-process lock or atomic multi-file publish, duplicate schedule runs amplify `AUDIT-002`.
- Concrete fix: Retire the `com.alloiq.pipeline.*` plist files or move them to a clearly skipped migration folder. Update `install-schedule.sh` to `launchctl bootout` old `com.alloiq.pipeline.*` labels and remove stale `~/Library/LaunchAgents/com.alloiq.pipeline.*.plist` files before installing current labels. Add a lock around `run-pipeline.sh`/`refresh-if-stale.sh` so any accidental duplicate trigger exits cleanly.
- Expected benefit: infrastructure correctness, resilience, and lower risk of corrupt or mixed generated JSON.
- Risk if left unfixed: two scheduled jobs can race through external fetches and write the same public artifacts, producing inconsistent snapshots, provider-rate-limit noise, or hard-to-debug logs with overlapping runs.
- How I found this: I read every schedule plist while completing the scripts inventory. The old and new label families have matching `ProgramArguments`, `StartCalendarInterval`, `RunAtLoad`, working directory, and log paths. I then checked `install-schedule.sh` and confirmed it only manages `com.thelma` labels, leaving existing `com.alloiq` agents untouched.

### AUDIT-014 - `/portfolio` Opens The Trade OS Shell Instead Of The Standalone Portfolio Page

- Category: alignment
- Severity: Medium
- Confidence: High
- File path and exact line numbers:
  - `public/portfolio.html:7-20`
  - `public/portfolio.html:40-55`
  - `public/portfolio.js:20-26`
  - `vercel.json:37-41`
  - `tools/serve-local.py:15-25`
  - `scripts/vercel-build.mjs:225-231`
  - `public/app.js:609-616`
  - `public/index.html:49-50`
- Why it matters: The repo has a standalone, weights-only portfolio page with its own JS renderer, copy-weights workflow, and public portfolio copy. But the production and local clean URL for `/portfolio` is routed to `dashboard.html`, and the Trade OS app explicitly maps the `/portfolio` path back to the dashboard view.
- Technical problem: `vercel.json` rewrites `/portfolio` to `/dashboard.html`; `tools/serve-local.py` does the same; `scripts/vercel-build.mjs` copies `public/dashboard.html` into `public/portfolio/index.html`; and `viewFromHash` returns `"dashboard"` for pathname `/portfolio`. The standalone `public/portfolio.html` and `public/portfolio.js` therefore remain available only through the explicit `.html` file path or not at all under the advertised clean URL.
- Concrete fix: Decide whether `/portfolio` should mean the standalone public weights page or a Trade OS dashboard alias. Based on the homepage copy ("Open Model Portfolio" and current weights) and the existence of `portfolio.html`, route `/portfolio` to `portfolio.html`, remove the dashboard alias copy for `public/portfolio/index.html`, and add a separate `/trade-os` or `/dashboard` link for the cockpit. If the dashboard alias is intentional, delete or rename the standalone page to avoid dead product surface.
- Expected benefit: UX alignment, maintainability, and less confusion between public weights, model portfolio, and Trade OS cockpit screens.
- Risk if left unfixed: users clicking "Portfolio" land in the full cockpit instead of the focused weights page, and maintainers can keep updating `portfolio.html` without those changes reaching the clean URL.
- How I found this: While checking static route wrappers, I compared file hashes and saw `public/portfolio/index.html`, `public/dashboard.html`, `/model-targets`, `/risk-model`, and `/trade-os` aliases are identical. I then traced `/portfolio` through Vercel rewrites, the local server, the build alias map, and `app.js` route inference, and contrasted that with the separate `portfolio.html`/`portfolio.js` implementation.

### AUDIT-015 - Risk Provider Snapshots Can Override Factor Exposures Without Validation

- Category: correctness
- Severity: High
- Confidence: High
- File path and exact line numbers:
  - `invest/engine/risk_model.py:474-502`
  - `invest/engine/risk_model.py:505-528`
  - `invest/engine/risk_model.py:1010-1028`
  - `invest/engine/risk_model.py:1112-1129`
  - `scripts/build-toraniko-risk-snapshot.py:110-117`
  - `scripts/toraniko-risk-runner.py:144-180`
- Why it matters: Risk attribution, optimizer warnings, hidden-factor notes, and portfolio construction consume provider snapshots when present. Any JSON file pointed to by `THELMA_RISK_PROVIDER_FILE`, `TORANIKO_RISK_SNAPSHOT`, or `HSR_RISK_SNAPSHOT` can replace symbol exposures and factor regressions if it has a `provider` field and a loose shape that looks plausible.
- Technical problem: `_provider_paths` appends arbitrary env-provided paths, `_load_provider_snapshots` accepts any readable dict with `provider`, `_apply_provider_exposures` overwrites all recognized style factors per symbol, and `_apply_provider_regressions` replaces horizon regressions when `factor_returns` exists. There is no schema/version check, no required horizon/as-of freshness gate, no universe/sample-size minimum, no provider allowlist beyond the free-form `provider` string, and no range checks on exposure or factor-return magnitudes.
- Concrete fix: Define a provider snapshot schema with `provider`, `schema_version`, `as_of`, `horizon`, `sample_size`, `symbol_exposures`, `regression.factor_returns`, `regression.predicted_returns`, and `regression.residuals`. Validate env paths against an allowlist or repo-local data directory, reject stale snapshots, require coverage of a configured share of the current model-book symbols, clamp or reject out-of-range factor values, and publish validation failures into `risk_model.source_integrations` instead of silently joining the file.
- Expected benefit: correctness, data integrity, auditability, and safer open-provider integration.
- Risk if left unfixed: a stale, malformed, or unintended local JSON snapshot can quietly reshape factor exposures, residual returns, and risk-model optimizer output while the public payload reports an active open factor model.
- How I found this: I followed the remaining `risk_model.py` in-progress checklist item from provider path discovery through snapshot loading, exposure replacement, regression replacement, and final payload publication. I also read the Toraniko snapshot producer/runner to understand the intended provider shape; the consumer never verifies that shape before applying it.

## Remediation Tracking

| Finding | Recommended fix order | Patchability | Recheck after fix |
| --- | --- | --- | --- |
| AUDIT-001 | 1 | Needs CI/deploy design or freshness gate | `package.json`, `vercel.json`, `scripts/vercel-build.mjs`, generated manifest contracts |
| AUDIT-002 | 2 | Safe direct patch with tests | `invest/engine/builder.py`, `invest/pipeline_artifacts.py`, `scripts/vercel-build.mjs`, pipeline lane tests |
| AUDIT-003 | 3 | Safe direct patch with browser/perf verification | `public/app.js`, `scripts/vercel-build.mjs`, view chunk manifest |
| AUDIT-004 | 4 | Needs dependency-management decision | `requirements/*`, CI/test docs |
| AUDIT-005 | 5 | Safe direct patch with unit tests | `invest/positions.py`, `config/positions_feed.yaml`, README env docs |
| AUDIT-006 | 2 | Safe direct patch with tests | `invest/freshness.py`, freshness fixtures, chunk manifest checks |
| AUDIT-007 | 6 | Needs cache format migration | `invest/quant/fundamentals_cache.py`, `invest/engine/risk_model.py`, risk snapshot scripts |
| AUDIT-008 | 7 | Safe direct config patch with browser smoke test | `vercel.json`, local/static route verification |
| AUDIT-009 | 1 | Safe direct patch with unit tests | `invest/quant/universe.py`, `invest/quant/builder.py`, quant snapshot scripts |
| AUDIT-010 | 3 | Safe direct patch with CLI smoke test | `invest/pipeline.py`, `invest/gw_sync.py`, `scripts/sync-gw-portfolio.sh`, README |
| AUDIT-011 | 4 | Safe direct patch plus config-import policy | `invest/gw_sync.py`, `config/gw_portfolio.yaml`, README sync docs |
| AUDIT-012 | 8 | Needs broader refactor and characterization tests | `invest/quant/core.py`, `invest/quant/engine.py`, `apps/quant_portfolio`, quant tests |
| AUDIT-013 | 2 | Safe direct script/config cleanup plus run lock | `scripts/install-schedule.sh`, `scripts/com.*.pipeline.*.plist`, `scripts/run-pipeline.sh`, `scripts/refresh-if-stale.sh` |
| AUDIT-014 | 5 | Safe direct route/build patch with browser smoke test | `vercel.json`, `tools/serve-local.py`, `scripts/vercel-build.mjs`, `public/app.js`, `public/portfolio.html` |
| AUDIT-015 | 3 | Safe direct validation patch with fixture tests | `invest/engine/risk_model.py`, `scripts/build-toraniko-risk-snapshot.py`, `scripts/toraniko-risk-runner.py`, risk-model tests |

## Remediation Applied

Status after remediation pass: implemented in source; generated market data was not regenerated in this pass.

- AUDIT-001: `scripts/vercel-build.mjs` now fails static builds when freshness is not ok/current, required blocks are missing, or view chunks exceed the configured byte budget.
- AUDIT-002: Shared atomic write helpers now cover public/data snapshots, lane artifacts, quant history, Carver cache, state cache, decision ledger, and one-off patch/snapshot scripts.
- AUDIT-003: Trade OS refreshes manifest + active view chunks instead of scheduling full `latest.json`; standalone portfolio, symbol, AI-core, and home pages use chunk data instead of full snapshot fetches.
- AUDIT-004: Added production and risk-provider constraints files and updated setup docs to install with constraints.
- AUDIT-005: Optional HTTP position feeds now validate scheme/host, refuse bearer tokens over non-HTTPS/local feeds, and redact URL details.
- AUDIT-006: Missing required screen blocks now downgrade overall freshness to partial.
- AUDIT-007: Fundamentals cache now uses JSON serialization; risk readers ignore old pickle cache files.
- AUDIT-008: Vercel now sends CSP, nosniff, referrer, and permissions-policy headers.
- AUDIT-009: Quant universe optional symbols are no longer dropped after collection.
- AUDIT-010: `python3 -m invest sync-gw` is registered with `--url`, `--from-file`, `--target`, and `--dry-run`.
- AUDIT-011: GW sync validates URL/path/symbol/weight bounds, de-dupes symbols, supports dry-run, and writes YAML atomically.
- AUDIT-012: The legacy home-directory quant-core sync is blocked by default, docs warn against it, and direct execution of `invest.quant.core` no longer launches the deprecated UI path.
- AUDIT-013: Schedule installation retires old `com.alloiq` LaunchAgents, and `run-pipeline.sh` now uses a lock directory to avoid duplicate concurrent runs.
- AUDIT-014: `/portfolio` routes to the standalone portfolio page in Vercel, local server, and generated clean-route aliases.
- AUDIT-015: Risk provider snapshots now require repo-local paths, schema version, freshness, horizon, sample size, coverage, and factor range validation before exposures/regressions can override the model.

## Verification Commands Detected

- `PYTHONPATH=. pytest`
- `PYTHONPATH=. pytest tests/test_portfolio_allocation.py`
- `PYTHONPATH=. pytest tests/test_portfolio_allocation.py tests/test_pipeline_lanes.py tests/test_research_alpha_deployment.py tests/test_risk_model_attribution.py tests/test_portfolio_construction.py tests/test_insider_edgar.py`
- `node --check scripts/vercel-build.mjs`
- `npm run build`
- `python3 -m invest pipeline --kind premarket --privacy public`
- `python3 tools/serve-local.py --no-open`

## Considered / Rejected So Far

- Static frontend `innerHTML` usage: many render paths use HTML templates, but sampled dynamic values are consistently escaped with `escapeHtml` or assigned with `textContent`; not recorded as XSS without contrary evidence.
- No database migration findings yet: no database server, schema, migration, ORM, or query layer detected. Database-quality findings are being tracked as filesystem JSON/YAML contract and artifact-integrity issues.
- Flow Portfolio missing from Market Overview: current source already includes `invest.portfolio_allocation.append_flow_sleeve_backtest`, `scripts/vercel-build.mjs` fallback enrichment, selectable Market Overview rendering in `public/app.js`, and `tests/test_portfolio_allocation.py::test_append_flow_sleeve_backtest_adds_selectable_market_strategy`; not recorded as an open finding.

## Final Coverage Summary

Full inventory coverage is complete for in-scope source, config, scripts, frontend, and tests. Every checklist row is now `done` or explicitly `skipped`, and excluded generated/advisory/tooling files are listed with reasons above.

### Severity Summary

- Critical: 0
- High: AUDIT-001, AUDIT-006, AUDIT-009, AUDIT-013, AUDIT-015
- Medium: AUDIT-002, AUDIT-003, AUDIT-004, AUDIT-005, AUDIT-007, AUDIT-010, AUDIT-011, AUDIT-012, AUDIT-014
- Low: AUDIT-008

### Category Summary

- Speed/performance: AUDIT-003 is the main speed issue; it keeps a 14 MB full-snapshot fetch in the steady-state frontend path despite the chunked view architecture.
- Infrastructure/resilience: AUDIT-001, AUDIT-002, AUDIT-004, and AUDIT-013 cover stale deploys, non-atomic JSON writes, unpinned runtime dependencies, and duplicate schedule risk.
- Database/data quality: With no database server detected, data-integrity risk is concentrated in filesystem JSON/YAML contracts: AUDIT-002, AUDIT-006, AUDIT-011, and AUDIT-015.
- Security/hardening: AUDIT-005, AUDIT-007, and AUDIT-008 cover token-bearing feed validation, pickle cache deserialization, and missing browser hardening headers.
- Correctness/code quality: AUDIT-006, AUDIT-009, AUDIT-010, and AUDIT-015 are the highest-value correctness fixes.
- Architecture/alignment: AUDIT-012 and AUDIT-014 capture the largest product/architecture drift: active quant code still depends on a deprecated Streamlit-era core, and `/portfolio` routes to the dashboard shell instead of the standalone portfolio surface.

### Highest-Value Fixes

1. Fix AUDIT-009 first: the quant universe optional-symbol bug is high-confidence, high-impact, and easy to verify with a focused unit test.
2. Add freshness/build gates for AUDIT-001 and AUDIT-006 so production cannot publish a green/stale or missing-block snapshot.
3. Introduce atomic JSON writers and a schedule/run lock for AUDIT-002 and AUDIT-013 before adding more scheduled pipeline surfaces.
4. Validate risk-provider snapshot schemas for AUDIT-015 before relying on external/open factor-model data in public portfolio sizing.
5. Move the frontend to manifest/chunk-first refresh for AUDIT-003 after the data-contract fixes are stable.
