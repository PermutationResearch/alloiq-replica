from __future__ import annotations

import csv
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

FlowSignalMode = Literal["squeeze_metrics", "legacy"]
DEFAULT_FLOW_SIGNAL_MODE: FlowSignalMode = "squeeze_metrics"

# SqueezeMetrics "Short Is Long" / DIX bands (share of TRF short volume in effective total).
# https://squeezemetrics.com/monitor/download/pdf/short_is_long.pdf
DPI_BULLISH_PCT = 45.0  # DIX ≥45%: bullish medium-term regime in SM research
DPI_BEARISH_PCT = 35.0  # Below 35%: historically weaker intraday returns in SM research
DPI_NEUTRAL_HIGH_PCT = 50.0  # Upper-half dark-pool short share (50/50 split in paper)

# Pre-SqueezeMetrics heuristic bands (buy ratio + short-share % on raw TRF totals).
LEGACY_BUY_RATIO_BULLISH = 1.1
LEGACY_BUY_RATIO_BEARISH = 0.9
LEGACY_PCT_BOT_BULLISH = 52.0
LEGACY_PCT_BOT_BEARISH = 48.0

import requests

FINRA_BASE = "https://cdn.finra.org/equity/regsho/daily"
FINRA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; ThelmaFinance/1.0; +https://github.com/thelma-finance)"
    )
}

MARKET_DIX_BULLISH = DPI_BULLISH_PCT
MARKET_DIX_BEARISH = DPI_BEARISH_PCT
MARKET_NET_BUYING_BULLISH = 1000
MARKET_NET_BUYING_BEARISH = -1000

TRF_SOURCES = ("FNYX", "FNSQ")
VOLUME_RANK_SOURCE = "CNMS"

VOLATILITY_ETPS = ("VIXM", "VIXY", "UVIX", "SVIX", "VXX", "UVXY", "SVXY", "VXZ", "VYLD")
BITCOIN_RELATED = (
    "IBIT", "FBTC", "BITB", "ARKB", "BTCO", "EZBC", "BRRR", "HODL", "BTCW", "GBTC",
    "BITO", "BITI", "BITX", "BITS", "MSTR", "COIN", "MARA", "RIOT", "CLSK", "HUT",
)


@dataclass
class FinraRow:
    symbol: str
    short_volume: int
    short_exempt_volume: int
    total_volume: int
    report_date: date


def trading_days(end: date | None = None, count: int = 10) -> list[date]:
    end = end or date.today()
    days: list[date] = []
    cursor = end
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
        if (end - cursor).days > count + 25:
            break
    return sorted(days)


def fetch_finra_day(day: date, prefix: str) -> list[FinraRow]:
    """Fetch one FINRA Reg SHO daily file (pipe-delimited)."""
    date_str = day.strftime("%Y%m%d")
    url = f"{FINRA_BASE}/{prefix}shvol{date_str}.txt"
    try:
        resp = requests.get(url, headers=FINRA_HEADERS, timeout=20)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        lines = [ln for ln in resp.text.splitlines() if ln.strip()]
        if len(lines) < 2:
            return []
        body = lines[1:-1] if len(lines) > 2 else lines[1:]
        reader = csv.reader(body, delimiter="|")
        rows: list[FinraRow] = []
        report_date = day
        for parts in reader:
            if len(parts) < 5:
                continue
            try:
                if parts[0].strip().isdigit() and len(parts[0].strip()) == 8:
                    report_date = datetime.strptime(parts[0].strip(), "%Y%m%d").date()
                short_vol = int(float(parts[2] or 0))
                short_exempt = int(float(parts[3] or 0)) if len(parts) > 3 else 0
                total_vol = int(float(parts[4] or 0))
                symbol = (parts[1] or "").strip().upper()
            except (ValueError, IndexError):
                continue
            if not symbol or total_vol <= 0 or short_vol < 0 or short_exempt < 0:
                continue
            rows.append(
                FinraRow(
                    symbol=symbol,
                    short_volume=short_vol,
                    short_exempt_volume=short_exempt,
                    total_volume=total_vol,
                    report_date=report_date,
                )
            )
        return rows
    except Exception:
        return []


def load_finra_cache(days: list[date], sources: tuple[str, ...] = TRF_SOURCES) -> dict[tuple[str, str], list[FinraRow]]:
    """Load FINRA rows keyed by (YYYYMMDD, source_key)."""
    cache: dict[tuple[str, str], list[FinraRow]] = {}
    for day in days:
        key_date = day.strftime("%Y%m%d")
        for source in sources:
            cache[(key_date, source)] = fetch_finra_day(day, source)
            time.sleep(0.12)
    return cache


def _effective_trf_volumes(short_vol: int, short_exempt: int, total_vol: int) -> tuple[int, int, int]:
    """
    SqueezeMetrics: use Reg SHO short volume as buy proxy; exclude short-exempt from analysis.
    effective_total = total - short_exempt; buy_proxy = short; sell_proxy = effective_total - short.
    """
    exempt = max(0, int(short_exempt))
    total = max(0, int(total_vol))
    short_v = max(0, min(int(short_vol), total))
    effective_total = max(0, total - exempt)
    if effective_total <= 0:
        return 0, 0, 0
    buy_proxy = min(short_v, effective_total)
    sell_proxy = max(0, effective_total - buy_proxy)
    return buy_proxy, sell_proxy, effective_total


def _signal_from_dpi(dpi_pct: float) -> str:
    """Classify using SqueezeMetrics DPI/DIX bands."""
    if dpi_pct >= DPI_BULLISH_PCT:
        return "Buy"
    if dpi_pct < DPI_BEARISH_PCT:
        return "Sell"
    return "Neutral"


def _signal_from_legacy(buy_ratio: float, pct_bot: float) -> str:
    """Legacy heuristic: ratio + short-share bands on raw TRF totals."""
    if buy_ratio >= LEGACY_BUY_RATIO_BULLISH and pct_bot >= LEGACY_PCT_BOT_BULLISH:
        return "Buy"
    if buy_ratio < LEGACY_BUY_RATIO_BEARISH and pct_bot < LEGACY_PCT_BOT_BEARISH:
        return "Sell"
    return "Neutral"


def resolve_flow_signal(row: dict[str, Any] | None, mode: FlowSignalMode | str | None = None) -> str:
    """Pick Buy/Sell/Neutral for a TRF row using the requested methodology."""
    if not row:
        return "Neutral"
    mode_key = (mode or DEFAULT_FLOW_SIGNAL_MODE).strip().lower()
    if mode_key == "legacy":
        return str(row.get("signal_legacy") or row.get("signal") or "Neutral")
    return str(row.get("signal_squeeze_metrics") or row.get("signal") or "Neutral")


def _flow_pressure_scores(
    buy_proxy: int,
    sell_proxy: int,
    dpi_pct: float,
    *,
    last_price: float | None = None,
) -> dict[str, float | int]:
    """Rank by dollar-weighted short flow when price is available (DIX-style)."""
    buy_ratio = buy_proxy / sell_proxy if sell_proxy > 0 else (float("inf") if buy_proxy > 0 else 0.0)
    eff_ratio = max(dpi_pct / 50.0, 0.01) if dpi_pct > 0 else 0.01
    share_pressure = float(buy_proxy) * eff_ratio
    px = float(last_price) if last_price and last_price > 0 else 0.0
    dollar_buy = float(buy_proxy) * px
    dollar_effective = float(buy_proxy + sell_proxy) * px
    dollar_pressure = dollar_buy * eff_ratio if px > 0 else share_pressure
    sell_pressure = float(sell_proxy) / max(eff_ratio, 0.01)
    if px > 0:
        sell_pressure = float(sell_proxy) * px / max(eff_ratio, 0.01)
    return {
        "buy_pressure_score": round(dollar_pressure if px > 0 else share_pressure, 2),
        "sell_pressure_score": round(sell_pressure, 2),
        "net_buy_volume": buy_proxy - sell_proxy,
        "dollar_short_volume": round(dollar_buy, 2) if px > 0 else None,
        "dollar_effective_volume": round(dollar_effective, 2) if px > 0 else None,
    }


def _legacy_flow_pressure_scores(
    buy_proxy: int,
    sell_proxy: int,
    buy_ratio: float,
    *,
    last_price: float | None = None,
) -> dict[str, float | int]:
    """Legacy ranking: bought volume × buy ratio (not DPI-scaled)."""
    ratio = buy_ratio if buy_ratio != float("inf") and buy_ratio > 0 else 1.0
    share_pressure = float(buy_proxy) * ratio
    px = float(last_price) if last_price and last_price > 0 else 0.0
    dollar_buy = float(buy_proxy) * px
    dollar_pressure = dollar_buy * ratio if px > 0 else share_pressure
    sell_pressure = float(sell_proxy) / max(ratio, 0.01)
    if px > 0:
        sell_pressure = float(sell_proxy) * px / max(ratio, 0.01)
    return {
        "buy_pressure_score_legacy": round(dollar_pressure if px > 0 else share_pressure, 2),
        "sell_pressure_score_legacy": round(sell_pressure, 2),
    }


def _stock_metrics(buy_proxy: int, sell_proxy: int, effective_total: int) -> dict[str, Any]:
    dpi_pct = (buy_proxy / effective_total) * 100.0 if effective_total > 0 else 0.0
    buy_ratio = buy_proxy / sell_proxy if sell_proxy > 0 else (float("inf") if buy_proxy > 0 else 0.0)
    signal = _signal_from_dpi(dpi_pct)
    pressure = _flow_pressure_scores(buy_proxy, sell_proxy, dpi_pct)
    return {
        "buy_ratio": round(buy_ratio, 4) if buy_ratio != float("inf") else None,
        "buy_ratio_label": "Inf" if buy_ratio == float("inf") else f"{buy_ratio:.2f}",
        "pct_bot": round(dpi_pct, 2),
        "dpi_pct": round(dpi_pct, 2),
        "bought_volume": buy_proxy,
        "sold_volume": sell_proxy,
        "effective_volume": effective_total,
        "total_volume": effective_total,
        "raw_total_volume": None,
        "signal": signal,
        "signal_squeeze_metrics": signal,
        **pressure,
    }


def _legacy_stock_metrics(short_vol: int, raw_total: int) -> dict[str, Any]:
    """Short share and buy ratio on raw Reg SHO totals (short-exempt not excluded)."""
    total = max(0, int(raw_total))
    short_v = max(0, min(int(short_vol), total))
    sell_proxy = max(0, total - short_v)
    pct_bot = (short_v / total) * 100.0 if total > 0 else 0.0
    buy_ratio = short_v / sell_proxy if sell_proxy > 0 else (float("inf") if short_v > 0 else 0.0)
    signal = _signal_from_legacy(
        buy_ratio if buy_ratio != float("inf") else LEGACY_BUY_RATIO_BULLISH + 1.0,
        pct_bot,
    )
    pressure = _legacy_flow_pressure_scores(
        short_v,
        sell_proxy,
        buy_ratio if buy_ratio != float("inf") else LEGACY_BUY_RATIO_BULLISH + 1.0,
    )
    return {
        "pct_bot_legacy": round(pct_bot, 2),
        "buy_ratio_legacy": round(buy_ratio, 4) if buy_ratio != float("inf") else None,
        "buy_ratio_label_legacy": "Inf" if buy_ratio == float("inf") else f"{buy_ratio:.2f}",
        "signal_legacy": signal,
        **pressure,
    }


def aggregate_symbol(
    symbol: str,
    cache: dict[tuple[str, str], list[FinraRow]],
    days: list[date],
    min_volume: int = 1000,
) -> dict[str, Any] | None:
    buy_proxy = effective_total = raw_total = exempt_total = legacy_short = legacy_raw = 0
    for day in days:
        key_date = day.strftime("%Y%m%d")
        day_buy = day_effective = day_raw = day_exempt = 0
        day_legacy_short = day_legacy_raw = 0
        for source in TRF_SOURCES:
            for row in cache.get((key_date, source), []):
                if row.symbol == symbol:
                    b, s, e = _effective_trf_volumes(
                        row.short_volume, row.short_exempt_volume, row.total_volume
                    )
                    day_buy += b
                    day_effective += e
                    day_raw += row.total_volume
                    day_exempt += row.short_exempt_volume
                    day_legacy_short += max(0, row.short_volume)
                    day_legacy_raw += max(0, row.total_volume)
        buy_proxy += day_buy
        effective_total += day_effective
        raw_total += day_raw
        exempt_total += day_exempt
        legacy_short += day_legacy_short
        legacy_raw += day_legacy_raw
    if effective_total < min_volume:
        return None
    sell_proxy = max(0, effective_total - buy_proxy)
    metrics = _stock_metrics(buy_proxy, sell_proxy, effective_total)
    legacy = _legacy_stock_metrics(legacy_short, legacy_raw)
    metrics["raw_total_volume"] = raw_total
    metrics["short_exempt_volume"] = exempt_total
    metrics["signal"] = metrics["signal_squeeze_metrics"]
    return {"symbol": symbol, **metrics, **legacy}


def _apply_dollar_metrics(row: dict[str, Any], prices: dict[str, dict]) -> dict[str, Any]:
    sym = row.get("symbol")
    px = (prices.get(sym) or {}).get("last_price")
    if px is None or not isinstance(px, (int, float)) or float(px) <= 0:
        return row
    buy_proxy = int(row.get("bought_volume") or 0)
    sell_proxy = int(row.get("sold_volume") or 0)
    dpi = float(row.get("dpi_pct") or row.get("pct_bot") or 0)
    pressure = _flow_pressure_scores(buy_proxy, sell_proxy, dpi, last_price=float(px))
    out = {**row, **pressure, "dix_dollar_pct": row.get("dpi_pct")}
    if pressure.get("dollar_short_volume") and pressure.get("dollar_effective_volume"):
        de = float(pressure["dollar_effective_volume"])
        if de > 0:
            out["dix_dollar_pct"] = round(float(pressure["dollar_short_volume"]) / de * 100.0, 2)
    return out


def market_summary(
    cache: dict[tuple[str, str], list[FinraRow]],
    days: list[date],
    *,
    prices: dict[str, dict] | None = None,
    symbol_universe: set[str] | None = None,
) -> dict[str, Any]:
    buy_proxy = effective_total = exempt_total = legacy_short = legacy_raw = 0
    dollar_short = dollar_effective = 0.0
    for day in days:
        key_date = day.strftime("%Y%m%d")
        for source in TRF_SOURCES:
            for row in cache.get((key_date, source), []):
                sym = row.symbol
                if symbol_universe is not None and sym not in symbol_universe:
                    continue
                b, s, e = _effective_trf_volumes(
                    row.short_volume, row.short_exempt_volume, row.total_volume
                )
                buy_proxy += b
                effective_total += e
                exempt_total += row.short_exempt_volume
                legacy_short += max(0, row.short_volume)
                legacy_raw += max(0, row.total_volume)
                if prices:
                    px = (prices.get(sym) or {}).get("last_price")
                    if isinstance(px, (int, float)) and float(px) > 0:
                        dollar_short += b * float(px)
                        dollar_effective += e * float(px)
    sell_proxy = max(0, effective_total - buy_proxy)
    dpi_share = (buy_proxy / effective_total) * 100.0 if effective_total else 0.0
    dpi_dollar = (dollar_short / dollar_effective) * 100.0 if dollar_effective > 0 else dpi_share
    net = buy_proxy - sell_proxy
    headline_dpi = dpi_dollar if dollar_effective > 0 else dpi_share
    if headline_dpi >= DPI_BULLISH_PCT and net > MARKET_NET_BUYING_BULLISH:
        signal_sm = "Bullish"
    elif headline_dpi < DPI_BEARISH_PCT or net < MARKET_NET_BUYING_BEARISH:
        signal_sm = "Bearish"
    else:
        signal_sm = "Neutral"

    legacy_sell = max(0, legacy_raw - legacy_short)
    legacy_ratio = (
        legacy_short / legacy_sell
        if legacy_sell > 0
        else (LEGACY_BUY_RATIO_BULLISH + 1.0 if legacy_short > 0 else 0.0)
    )
    legacy_pct = (legacy_short / legacy_raw) * 100.0 if legacy_raw else 0.0
    legacy_net = legacy_short - legacy_sell
    legacy_name = _signal_from_legacy(legacy_ratio, legacy_pct)
    if legacy_name == "Buy" and legacy_net > MARKET_NET_BUYING_BULLISH:
        signal_legacy = "Bullish"
    elif legacy_name == "Sell" or legacy_net < MARKET_NET_BUYING_BEARISH:
        signal_legacy = "Bearish"
    else:
        signal_legacy = "Neutral"

    return {
        "total_volume": effective_total,
        "raw_total_volume": effective_total + exempt_total,
        "short_exempt_volume": exempt_total,
        "investor_buying_proxy": buy_proxy,
        "investor_selling_proxy": sell_proxy,
        "dix_like_ratio_pct": round(dpi_share, 2),
        "dpi_share_pct": round(dpi_share, 2),
        "dix_dollar_pct": round(dpi_dollar, 2) if dollar_effective > 0 else None,
        "net_buying_proxy": net,
        "signal": signal_sm,
        "signal_squeeze_metrics": signal_sm,
        "signal_legacy": signal_legacy,
        "dpi_share_pct_legacy": round(legacy_pct, 2),
        "interpretation": (
            "FINRA Reg SHO TRF (FNYX+FNSQ): short volume = buy-side proxy, remainder = sell proxy; "
            "short-exempt volume excluded (SqueezeMetrics Short Is Long). "
            f"DPI share {dpi_share:.1f}%"
            + (f", dollar-weighted DIX {dpi_dollar:.1f}%." if dollar_effective > 0 else ".")
            + f" Buy lean ≥{DPI_BULLISH_PCT:.0f}%, sell lean <{DPI_BEARISH_PCT:.0f}%."
        ),
        "interpretation_legacy": (
            "Legacy TRF view: raw totals (short-exempt included). "
            f"Short share {legacy_pct:.1f}%, buy/sell ratio {legacy_ratio:.2f}. "
            f"Buy when ratio ≥{LEGACY_BUY_RATIO_BULLISH:.1f} and share ≥{LEGACY_PCT_BOT_BULLISH:.0f}%; "
            f"sell when ratio <{LEGACY_BUY_RATIO_BEARISH:.1f} and share <{LEGACY_PCT_BOT_BEARISH:.0f}%."
        ),
    }


def _interpretation(row: dict[str, Any], five_day_pct: float | None, in_portfolio: bool) -> str:
    sig = row.get("signal", "Neutral")
    dpi = row.get("dpi_pct", row.get("pct_bot", 0))
    dix_d = row.get("dix_dollar_pct")
    br = row.get("buy_ratio_label", "n/a")
    parts = [
        f"TRF DPI {dpi:.1f}% (short ÷ effective off-exchange volume, exempt excluded).",
        f"Buy/sell proxy ratio {br}.",
    ]
    if isinstance(dix_d, (int, float)):
        parts.append(f"Dollar-weighted DIX {float(dix_d):.1f}%.")
    if sig == "Buy":
        parts.append(f"DPI ≥ {DPI_BULLISH_PCT:.0f}% — SM bullish band (not guaranteed forward return).")
    elif sig == "Sell":
        parts.append(f"DPI < {DPI_BEARISH_PCT:.0f}% — SM weak band (not guaranteed forward return).")
    else:
        parts.append(f"DPI between {DPI_BEARISH_PCT:.0f}% and {DPI_BULLISH_PCT:.0f}% — mixed regime.")
    if five_day_pct is not None:
        if five_day_pct > 0.5 and sig == "Buy":
            parts.append("Price aligns with bullish DPI band.")
        elif five_day_pct < -0.5 and sig == "Sell":
            parts.append("Price aligns with weak DPI band.")
        elif five_day_pct > 0.5 and sig == "Sell":
            parts.append("Price up while DPI weak — divergence.")
        elif five_day_pct < -0.5 and sig == "Buy":
            parts.append("Price down while DPI strong — possible absorption.")
    if in_portfolio:
        parts.append("Currently held in portfolio context.")
    return " ".join(parts)


def _enrich_rows(
    rows: list[dict[str, Any]],
    prices: dict[str, dict],
    portfolio: set[str],
    watchlist: set[str],
) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        sym = row["symbol"]
        enriched = _apply_dollar_metrics(row, prices)
        px = prices.get(sym, {})
        five_d = px.get("five_day_pct")
        enriched = {
            **enriched,
            "five_day_pct": five_d,
            "last_price": px.get("last_price"),
            "in_portfolio": sym in portfolio,
            "in_watchlist": sym in watchlist,
            "interpretation": _interpretation(enriched, five_d, sym in portfolio),
        }
        out.append(enriched)
    return out


def _top_bottom(rows: list[dict[str, Any]], n: int = 10) -> tuple[list[dict], list[dict]]:
    """Rank by dollar-weighted pressure when available, else share pressure."""
    candidates = [r for r in rows if int(r.get("effective_volume") or r.get("total_volume") or 0) > 0]
    bought = sorted(
        candidates,
        key=lambda r: (
            r.get("buy_pressure_score") or 0,
            r.get("dollar_short_volume") or 0,
            r.get("bought_volume") or 0,
            r.get("dpi_pct") or r.get("pct_bot") or 0,
        ),
        reverse=True,
    )[:n]
    sold = sorted(
        candidates,
        key=lambda r: (
            r.get("sell_pressure_score") or 0,
            r.get("sold_volume") or 0,
            -(r.get("dpi_pct") or r.get("pct_bot") or 0),
        ),
        reverse=True,
    )[:n]
    return bought, sold


def volume_rank_symbols(cache: dict[tuple[str, str], list[FinraRow]], days: list[date], limit: int = 100) -> list[str]:
    totals: dict[str, int] = {}
    for day in days:
        key_date = day.strftime("%Y%m%d")
        for row in cache.get((key_date, VOLUME_RANK_SOURCE), []):
            totals[row.symbol] = totals.get(row.symbol, 0) + row.total_volume
    ranked = sorted(totals.items(), key=lambda x: x[1], reverse=True)
    return [sym for sym, _ in ranked[:limit]]


def build_institutional_flow_block(
    watchlist_symbols: list[str],
    portfolio_symbols: list[str],
    prices: dict[str, dict],
    *,
    period_days: int = 10,
    top_n: int = 10,
    min_volume: int = 1000,
    end: date | None = None,
) -> dict[str, Any]:
    days = trading_days(end=end, count=period_days)
    if not days:
        return {"status": "empty", "reason": "No trading days in range"}

    print(f"Fetching FINRA TRF flow for {len(days)} sessions...")
    trf_cache = load_finra_cache(days, TRF_SOURCES)
    print("Fetching FINRA CNMS volume ranks...")
    cnms_cache = load_finra_cache(days, (VOLUME_RANK_SOURCE,))
    cache = {**trf_cache, **cnms_cache}

    watch_set = {s.upper() for s in watchlist_symbols}
    port_set = {s.upper() for s in portfolio_symbols}
    universe = sorted(watch_set | port_set)

    watchlist_rows = [
        row
        for sym in universe
        if (row := aggregate_symbol(sym, cache, days, min_volume=min_volume))
    ]

    market_pool = volume_rank_symbols(cache, days, limit=100)
    market_rows = [
        row
        for sym in market_pool
        if (row := aggregate_symbol(sym, cache, days, min_volume=min_volume))
    ]

    def thematic(name: str, tickers: tuple[str, ...]) -> dict[str, Any]:
        rows = [
            row
            for sym in tickers
            if (row := aggregate_symbol(sym, cache, days, min_volume=min_volume))
        ]
        rows = _enrich_rows(rows, prices, port_set, watch_set)
        bought, sold = _top_bottom(rows, n=5)
        return {"label": name, "most_bought": bought, "most_sold": sold, "count": len(rows)}

    watch_enriched = _enrich_rows(watchlist_rows, prices, port_set, watch_set)
    by_symbol = {str(r["symbol"]).upper(): r for r in watch_enriched if r.get("symbol")}
    market_enriched = _enrich_rows(market_rows, prices, port_set, watch_set)
    w_bought, w_sold = _top_bottom(watch_enriched, n=top_n)
    m_bought, m_sold = _top_bottom(market_enriched, n=top_n)

    avg_sorted = sorted(
        market_enriched,
        key=lambda r: (
            r.get("buy_pressure_score") or 0,
            r.get("dpi_pct") or r.get("pct_bot") or 0,
        ),
        reverse=True,
    )[:top_n]

    summary = market_summary(cache, days, prices=prices, symbol_universe=watch_set | port_set)
    if int(summary.get("total_volume") or 0) <= 0:
        return {
            "status": "error",
            "reason": (
                "FINRA TRF files returned no volume for this window. "
                "Network or CDN fetch may have failed; rerun the pipeline."
            ),
            "period_days": len(days),
            "period_start": days[0].isoformat() if days else None,
            "period_end": days[-1].isoformat() if days else None,
        }

    return {
        "status": "ok",
        "source": "finra_regsho_trf",
        "methodology_ref": "https://squeezemetrics.com/monitor/download/pdf/short_is_long.pdf",
        "methodology": (
            "FINRA Reg SHO TRF daily files (FNYX+FNSQ combined). SqueezeMetrics interpretation: "
            "off-exchange short volume proxies market-maker facilitation of customer buys; "
            "non-short volume proxies sells. Short-exempt volume is excluded from DPI/DIX. "
            "Signals use SM bands (DPI ≥45% buy-lean, <35% sell-lean), not literal net institutional flow. "
            "Dollar-weighted DIX shown when prices are available."
        ),
        "period_days": len(days),
        "period_start": days[0].isoformat(),
        "period_end": days[-1].isoformat(),
        "as_of": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "default_signal_mode": DEFAULT_FLOW_SIGNAL_MODE,
        "signal_modes": {
            "squeeze_metrics": {
                "label": "SqueezeMetrics DPI",
                "buy_rule": f"DPI ≥ {DPI_BULLISH_PCT:.0f}%",
                "sell_rule": f"DPI < {DPI_BEARISH_PCT:.0f}%",
                "neutral_rule": f"{DPI_BEARISH_PCT:.0f}%–{DPI_BULLISH_PCT:.0f}%",
                "short_exempt_excluded": True,
            },
            "legacy": {
                "label": "Legacy ratio + share",
                "buy_rule": (
                    f"Buy ratio ≥ {LEGACY_BUY_RATIO_BULLISH:.1f} "
                    f"and short share ≥ {LEGACY_PCT_BOT_BULLISH:.0f}%"
                ),
                "sell_rule": (
                    f"Buy ratio < {LEGACY_BUY_RATIO_BEARISH:.1f} "
                    f"and short share < {LEGACY_PCT_BOT_BEARISH:.0f}%"
                ),
                "neutral_rule": "Mixed — between legacy cutoffs",
                "short_exempt_excluded": False,
            },
        },
        "thresholds": {
            "dpi_bullish_pct": DPI_BULLISH_PCT,
            "dpi_bearish_pct": DPI_BEARISH_PCT,
            "dpi_neutral_high_pct": DPI_NEUTRAL_HIGH_PCT,
            "short_exempt_excluded": True,
            "legacy_buy_ratio_bullish": LEGACY_BUY_RATIO_BULLISH,
            "legacy_buy_ratio_bearish": LEGACY_BUY_RATIO_BEARISH,
            "legacy_pct_bot_bullish": LEGACY_PCT_BOT_BULLISH,
            "legacy_pct_bot_bearish": LEGACY_PCT_BOT_BEARISH,
        },
        "methodology_legacy": (
            "Legacy TRF scoring (pre–SqueezeMetrics alignment): short share and buy/sell ratio "
            "on raw FINRA totals (short-exempt not excluded). Buy when ratio ≥1.1 and share ≥52%; "
            "sell when ratio <0.9 and share <48%; else neutral. Leaderboards still rank by "
            "volume-weighted pressure; toggle only changes Buy/Sell/Neutral tags."
        ),
        "market_summary": summary,
        "watchlist": {
            "symbol_count": len(watch_enriched),
            "most_bought": w_bought,
            "most_sold": w_sold,
            "by_symbol": by_symbol,
        },
        "by_symbol": by_symbol,
        "market_wide": {
            "pool_size": len(market_rows),
            "most_bought": m_bought,
            "most_sold": m_sold,
            "top_dpi": avg_sorted,
            "top_avg_buy_ratio": avg_sorted,
        },
        "thematic": {
            "volatility_etps": thematic("Volatility ETPs", VOLATILITY_ETPS),
            "bitcoin_related": thematic("Bitcoin-related", BITCOIN_RELATED),
        },
    }


def supplement_flow_symbols(
    symbols: list[str],
    institutional_flow: dict[str, Any],
    prices: dict[str, dict] | None = None,
    *,
    min_volume: int = 1000,
) -> dict[str, dict[str, Any]]:
    """FINRA TRF rows for symbols missing from leaderboard-only flow maps (e.g. quant top-IR)."""
    if institutional_flow.get("status") != "ok" or not symbols:
        return {}
    period_days = int(institutional_flow.get("period_days") or 10)
    end_s = institutional_flow.get("period_end")
    try:
        end = date.fromisoformat(str(end_s)[:10]) if end_s else date.today()
    except ValueError:
        end = date.today()
    days = trading_days(end=end, count=period_days)
    if not days:
        return {}
    cache = load_finra_cache(days, TRF_SOURCES)
    port_set: set[str] = set()
    watch_set: set[str] = set()
    raw_rows: list[dict[str, Any]] = []
    for sym in symbols:
        s = str(sym).upper().strip()
        if not s:
            continue
        row = aggregate_symbol(s, cache, days, min_volume=min_volume)
        if row:
            raw_rows.append(row)
    if not raw_rows:
        return {}
    enriched = _enrich_rows(raw_rows, prices or {}, port_set, watch_set)
    return {str(r["symbol"]).upper(): r for r in enriched if r.get("symbol")}


