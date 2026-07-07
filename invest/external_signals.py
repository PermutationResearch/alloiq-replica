from __future__ import annotations

import json
import os
import re
import socket
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError

from invest.config import DATA_DIR
from invest.engine.flow_portfolio import flow_universe_symbols, watchlist_flow_symbols
from invest.env import load_env

ALPHA_VANTAGE_BASE = "https://www.alphavantage.co/query"
DEFAULT_MAX_SYMBOLS = 12
REQUEST_GAP_SECONDS = 15.0
RATE_LIMIT_BACKOFF_SECONDS = 65
ALPHA_VANTAGE_TIMEOUT_SECONDS = 8.0
ALPHA_VANTAGE_REFRESH_BUDGET_SECONDS = 45.0


def _env_float(name: str, default: float, *, minimum: float = 0.0) -> float:
    try:
        return max(minimum, float(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def _sanitize_provider_message(message: Any) -> str:
    text = str(message)
    text = re.sub(r"(API key as )([A-Za-z0-9_-]+)", r"\1[redacted]", text)
    text = re.sub(r"(apikey=)[^&\s]+", r"\1[redacted]", text, flags=re.IGNORECASE)
    return text


def flow_portfolio_symbols_from_prior(prior: dict[str, Any] | None) -> list[str]:
    if not prior:
        return []
    block = prior.get("flow_signal_portfolio") or {}
    positions = block.get("positions") if isinstance(block, dict) else None
    if not isinstance(positions, list):
        return []
    out: list[str] = []
    for row in positions:
        if isinstance(row, dict) and row.get("symbol"):
            out.append(str(row["symbol"]).upper())
    return out


def prioritize_alpha_vantage_targets(
    gw: dict[str, float],
    institutional_flow: dict[str, Any] | None,
    *,
    extra_symbols: list[str] | None = None,
    priority_symbols: list[str] | None = None,
    max_symbols: int,
) -> list[str]:
    """Likely flow-portfolio names first, then GW — not broad market-wide CNMS noise."""
    by_symbol: dict[str, dict[str, Any]] = {}
    if institutional_flow:
        from invest.engine.flow_portfolio import _flow_maps

        by_symbol, _ = _flow_maps(institutional_flow)

    def _rank(symbols: list[str]) -> list[str]:
        def _pressure(sym: str) -> float:
            row = by_symbol.get(sym, {}) or {}
            signal = str(row.get("signal") or "").lower()
            if signal == "buy":
                return float(row.get("buy_pressure_score") or 0)
            if signal == "sell":
                return float(row.get("sell_pressure_score") or 0)
            return float(row.get("total_volume") or 0)

        return sorted(
            symbols,
            key=lambda s: (
                0 if str(by_symbol.get(s, {}).get("signal") or "").lower() in {"buy", "sell"} else 1,
                -_pressure(s),
                s,
            ),
        )

    preview = _rank([str(s).upper() for s in (priority_symbols or []) if s])
    watch_flow = _rank(watchlist_flow_symbols(institutional_flow or {}))
    extras = _rank([str(s).upper() for s in (extra_symbols or []) if s])
    gw_ordered = sorted(gw.keys(), key=lambda s: (-float(gw.get(s, 0.0)), str(s)))

    merged: list[str] = []
    seen: set[str] = set()
    for sym in preview + extras + watch_flow + gw_ordered:
        u = str(sym).upper().strip()
        if not u or u in seen:
            continue
        seen.add(u)
        merged.append(u)
    return merged[:max_symbols]


def top_up_external_signals(
    block: dict[str, Any],
    symbols: list[str],
    *,
    max_fetch: int = 10,
) -> tuple[dict[str, Any], list[str]]:
    """Fetch AV sentiment for flow-portfolio names missing from the block."""
    by_symbol = block.get("by_symbol") if isinstance(block.get("by_symbol"), dict) else {}
    missing = []
    seen: set[str] = set()
    for sym in symbols:
        u = str(sym).upper().strip()
        if not u or u in seen:
            continue
        seen.add(u)
        row = by_symbol.get(u)
        if not isinstance(row, dict) or row.get("alpha_news_sentiment") is None:
            missing.append(u)
    if not missing:
        return block, []
    fetch_n = min(max_fetch, len(missing))
    print(f"Alpha Vantage top-up for {fetch_n} flow-portfolio symbols: {', '.join(missing[:fetch_n])}")
    time.sleep(REQUEST_GAP_SECONDS)
    patch = build_external_signals_block(
        missing,
        max_symbols=fetch_n,
        merge_prior=by_symbol,
    )
    return patch, missing[:fetch_n]


def _fetch_news_sentiment(symbol: str, api_key: str) -> dict[str, Any]:
    params = {
        "function": "NEWS_SENTIMENT",
        "tickers": symbol,
        "limit": "50",
        "apikey": api_key,
    }
    url = f"{ALPHA_VANTAGE_BASE}?{urlencode(params)}"
    req = Request(url, headers={"User-Agent": "ThelmaFinance/1.0"})
    timeout = _env_float("ALPHA_VANTAGE_TIMEOUT_SECONDS", ALPHA_VANTAGE_TIMEOUT_SECONDS, minimum=2.0)
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _is_provider_unreachable(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout, socket.gaierror)):
        return True
    if isinstance(exc, URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (TimeoutError, socket.timeout, socket.gaierror)):
            return True
        return "nodename nor servname provided" in str(reason).lower()
    return "nodename nor servname provided" in str(exc).lower()


def _score_from_payload(payload: dict[str, Any], symbol: str) -> float | None:
    feed = payload.get("feed")
    if not isinstance(feed, list) or not feed:
        return None
    scores: list[float] = []
    for item in feed:
        if not isinstance(item, dict):
            continue
        for row in item.get("ticker_sentiment") or []:
            if not isinstance(row, dict):
                continue
            if str(row.get("ticker", "")).upper() != symbol.upper():
                continue
            raw = row.get("ticker_sentiment_score")
            if raw is not None:
                try:
                    scores.append(float(raw))
                except (TypeError, ValueError):
                    pass
        overall = item.get("overall_sentiment_score")
        if overall is not None and not scores:
            try:
                scores.append(float(overall))
            except (TypeError, ValueError):
                pass
    if not scores:
        return None
    return round(sum(scores) / len(scores), 4)


def build_external_signals_block(
    symbols: list[str],
    *,
    max_symbols: int = DEFAULT_MAX_SYMBOLS,
    merge_prior: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fetch Alpha Vantage news sentiment (priority-ordered symbol list)."""
    load_env()
    api_key = os.environ.get("ALPHA_VANTAGE_API_KEY", "").strip()
    as_of = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    ordered: list[str] = []
    seen: set[str] = set()
    for sym in symbols:
        s = str(sym).upper().strip()
        if not s or s in seen:
            continue
        seen.add(s)
        ordered.append(s)

    targets = ordered[:max_symbols]
    prior_by = {
        str(sym).upper(): dict(row)
        for sym, row in (merge_prior or {}).items()
        if isinstance(row, dict) and row.get("alpha_news_sentiment") is not None
    }

    if not api_key:
        detail = (
            f"{len(prior_by)} cached symbols with news sentiment; "
            "optional API key env ALPHA_VANTAGE_API_KEY is not set."
            if prior_by
            else "External signal feeds not fully configured."
        )
        return {
            "as_of": as_of,
            "version": "2026-05-external-signals-v1",
            "status": "limited",
            "signal_count": len(prior_by),
            "provider_count": 1,
            "provider_ok_count": 0,
            "provider_ok_ratio": 0.0,
            "provider_status_counts": {"limited": 1},
            "by_symbol": prior_by,
            "global": [],
            "top_signals": [
                {"symbol": sym, "signal": "alpha_news_sentiment", "value": row["alpha_news_sentiment"]}
                for sym, row in sorted(prior_by.items(), key=lambda x: -abs(x[1]["alpha_news_sentiment"]))[:10]
            ],
            "summary": detail,
            "source_statuses": [
                {
                    "label": "Alpha Vantage news sentiment",
                    "source": "alpha_vantage_news",
                    "status": "limited",
                    "detail": detail,
                    "signal_count": len(prior_by),
                    "item_count": len(prior_by),
                }
            ],
        }

    by_symbol: dict[str, dict[str, Any]] = dict(prior_by)
    errors: list[str] = []
    started_at = time.monotonic()
    refresh_budget = _env_float(
        "ALPHA_VANTAGE_REFRESH_BUDGET_SECONDS",
        ALPHA_VANTAGE_REFRESH_BUDGET_SECONDS,
        minimum=5.0,
    )
    for idx, symbol in enumerate(targets):
        if idx > 0:
            elapsed = time.monotonic() - started_at
            remaining_budget = refresh_budget - elapsed
            if remaining_budget <= 0:
                remaining = max(0, len(targets) - idx)
                if remaining:
                    errors.append(f"skipped {remaining} remaining symbols: provider budget exhausted")
                    print(f"  Alpha Vantage refresh budget exhausted; skipping {remaining} remaining symbols")
                break
            time.sleep(min(REQUEST_GAP_SECONDS, remaining_budget))
        try:
            payload = _fetch_news_sentiment(symbol, api_key)
            if payload.get("Note") or payload.get("Information"):
                msg = _sanitize_provider_message(payload.get("Note") or payload.get("Information"))
                if "rate limit" in msg.lower() or "spreading out" in msg.lower():
                    print(f"  Alpha Vantage [{symbol}] rate limited — waiting {RATE_LIMIT_BACKOFF_SECONDS}s...")
                    time.sleep(RATE_LIMIT_BACKOFF_SECONDS)
                    payload = _fetch_news_sentiment(symbol, api_key)
                if payload.get("Note") or payload.get("Information"):
                    msg = _sanitize_provider_message(payload.get("Note") or payload.get("Information"))
                    errors.append(f"{symbol}: {msg[:120]}")
                    print(f"  Alpha Vantage [{symbol}] limited: {msg[:80]}")
                    continue
            score = _score_from_payload(payload, symbol)
            if score is None:
                errors.append(f"{symbol}: no sentiment rows parsed")
                print(f"  Alpha Vantage [{symbol}] no sentiment rows")
                continue
            by_symbol[symbol] = {
                "alpha_news_sentiment": score,
                "source": "alpha_vantage_news",
            }
            print(f"  Alpha Vantage [{symbol}] sentiment {score}")
        except Exception as exc:
            msg = _sanitize_provider_message(exc)
            errors.append(f"{symbol}: {msg}")
            print(f"  Alpha Vantage [{symbol}] failed: {msg}")
            if _is_provider_unreachable(exc):
                remaining = max(0, len(targets) - idx - 1)
                if remaining:
                    errors.append(f"skipped {remaining} remaining symbols: provider unreachable")
                    print(
                        f"  Alpha Vantage provider unreachable; keeping cached sentiment "
                        f"and skipping {remaining} remaining symbols"
                    )
                break

    has_signals = len(by_symbol) > 0
    provider_ok = has_signals and not errors
    if has_signals and errors:
        detail = (
            f"{len(by_symbol)} cached/live symbols with news sentiment; "
            f"live Alpha Vantage refresh limited ({'; '.join(errors[:3])})."
        )
    elif has_signals:
        detail = f"{len(by_symbol)} symbols with news sentiment from Alpha Vantage."
    else:
        detail = (
            "Alpha Vantage returned no usable sentiment rows. "
            + ("; ".join(errors[:3]) if errors else "Check API key and rate limits.")
        )
    return {
        "as_of": as_of,
        "version": "2026-05-external-signals-v1",
        "status": "ok" if provider_ok else "limited",
        "signal_count": len(by_symbol),
        "provider_count": 1,
        "provider_ok_count": 1 if provider_ok else 0,
        "provider_ok_ratio": 1.0 if provider_ok else 0.0,
        "provider_status_counts": {"ok": 1} if provider_ok else {"limited": 1},
        "by_symbol": by_symbol,
        "global": [],
        "top_signals": [
            {"symbol": sym, "signal": "alpha_news_sentiment", "value": row["alpha_news_sentiment"]}
            for sym, row in sorted(by_symbol.items(), key=lambda x: -abs(x[1]["alpha_news_sentiment"]))[:10]
        ],
        "summary": detail,
        "source_statuses": [
            {
                "label": "Alpha Vantage news sentiment",
                "source": "alpha_vantage_news",
                "status": "ok" if provider_ok else "limited",
                "detail": detail,
                "signal_count": len(by_symbol),
                "item_count": len(by_symbol),
            }
        ],
    }


def sentiment_map_from_block(block: dict[str, Any]) -> dict[str, float]:
    by_symbol = block.get("by_symbol") if isinstance(block, dict) else None
    if not isinstance(by_symbol, dict):
        return {}
    out: dict[str, float] = {}
    for sym, row in by_symbol.items():
        if not isinstance(row, dict):
            continue
        raw = row.get("alpha_news_sentiment")
        if raw is None:
            continue
        out[str(sym).upper()] = float(raw)
    return out


def resolve_external_signals_block(
    profile: Any,
    *,
    gw: dict[str, float],
    institutional_flow: dict[str, Any] | None = None,
    prior_payload: dict[str, Any] | None = None,
    priority_symbols: list[str] | None = None,
) -> dict[str, Any]:
    """Fetch fresh external signals or reuse the last published snapshot."""
    prior_block: dict[str, Any] = {}
    if prior_payload is None:
        try:
            prior_payload = json.loads((DATA_DIR / "latest.json").read_text())
        except Exception:
            prior_payload = {}
    if isinstance(prior_payload, dict):
        raw = prior_payload.get("external_signals")
        if isinstance(raw, dict):
            prior_block = raw

    flow_extra = flow_portfolio_symbols_from_prior(prior_payload if isinstance(prior_payload, dict) else None)
    priority = prioritize_alpha_vantage_targets(
        gw,
        institutional_flow,
        extra_symbols=flow_extra,
        priority_symbols=priority_symbols,
        max_symbols=max(profile.external_signals_max_symbols, 40),
    )
    if priority_symbols or flow_extra or institutional_flow:
        print(
            f"Alpha Vantage priority list: {len(priority)} targets "
            f"({len(priority_symbols or [])} flow-preview, {len(watchlist_flow_symbols(institutional_flow or {}))} watchlist-flow, {len(gw)} GW)"
        )

    if profile.refresh_external_signals and profile.external_signals_max_symbols > 0:
        merge_prior = prior_block.get("by_symbol") if isinstance(prior_block.get("by_symbol"), dict) else {}
        preview = [str(s).upper() for s in (priority_symbols or []) if s]
        gw_ordered = sorted(gw.keys(), key=lambda s: (-float(gw.get(s, 0.0)), str(s)))
        budget = profile.external_signals_max_symbols
        combined: dict[str, dict[str, Any]] = dict(merge_prior)

        if preview:
            print(f"Fetching Alpha Vantage for {len(preview)} flow-preview symbols first...")
            block = build_external_signals_block(
                preview,
                max_symbols=len(preview),
                merge_prior=combined,
            )
            combined = block.get("by_symbol") if isinstance(block.get("by_symbol"), dict) else combined
        else:
            block = None

        gw_budget = max(0, budget - len(preview))
        if gw_budget:
            print(f"Fetching Alpha Vantage for up to {gw_budget} GW symbols...")
            block = build_external_signals_block(
                gw_ordered,
                max_symbols=gw_budget,
                merge_prior=combined,
            )
            return block

        if block is not None:
            return block

        return {
            "as_of": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "version": "2026-05-external-signals-v1",
            "status": "ok" if combined else "limited",
            "signal_count": len(combined),
            "provider_count": 1,
            "provider_ok_count": 1 if combined else 0,
            "provider_ok_ratio": 1.0 if combined else 0.0,
            "provider_status_counts": {"ok": 1} if combined else {"limited": 1},
            "by_symbol": combined,
            "global": [],
            "top_signals": [],
            "summary": f"{len(combined)} symbols with news sentiment from Alpha Vantage.",
            "source_statuses": [
                {
                    "label": "Alpha Vantage news sentiment",
                    "source": "alpha_vantage_news",
                    "status": "ok" if combined else "limited",
                    "detail": f"{len(combined)} symbols with news sentiment from Alpha Vantage.",
                    "signal_count": len(combined),
                    "item_count": len(combined),
                }
            ],
        }
    if isinstance(prior_block, dict) and prior_block.get("by_symbol"):
        count = len(prior_block["by_symbol"])
        print(f"Using cached external signals ({count} symbols with sentiment)")
        return prior_block
    return {"status": "cached_missing", "by_symbol": {}, "summary": "No cached external signals."}


def external_signals_data_health_row(block: dict[str, Any]) -> dict[str, str]:
    statuses = block.get("source_statuses") or []
    if statuses and isinstance(statuses[0], dict):
        row = statuses[0]
        return {
            "label": "External signal feeds",
            "source": "external_signals",
            "status": block.get("status", row.get("status", "unknown")),
            "detail": str(row.get("detail") or block.get("summary") or ""),
        }
    return {
        "label": "External signal feeds",
        "source": "external_signals",
        "status": str(block.get("status", "unknown")),
        "detail": str(block.get("summary") or ""),
    }
