from __future__ import annotations

import logging
import math
from datetime import datetime
from functools import lru_cache
from statistics import median

import requests
import yfinance as yf

from invest.sec_edgar import SESSION, USER_AGENT

logger = logging.getLogger(__name__)

CHUNK_SIZE = 40
_EMPTY_PRICE = {"last_price": None, "five_day_pct": None, "one_day_pct": None, "returns": {}}


@lru_cache(maxsize=1)
def sec_ticker_map() -> dict[str, str]:
    resp = SESSION.get(
        "https://www.sec.gov/files/company_tickers.json",
        headers={"User-Agent": USER_AGENT},
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    out: dict[str, str] = {}
    for entry in data.values():
        title = str(entry.get("title", "")).upper().strip()
        ticker = str(entry.get("ticker", "")).upper().strip()
        if title and ticker:
            out[title] = ticker
    return out


ISSUER_OVERRIDES = {
    "TAIWAN SEMICONDUCTOR MANUFAC": "TSM",
    "TAIWAN SEMICONDUCTOR MFG LTD": "TSM",
    "META PLATFORMS INC": "META",
    "AMAZON COM INC": "AMZN",
    "ALPHABET INC": "GOOG",
    "BLOCK INC": "XYZ",
    "CCC INTELLIGENT SOLUTIONS HL": "INTC",
    "COREWEAVE INC": "CRWV",
    "IREN LIMITED": "IREN",
    "CLEANSPARK INC": "CLSK",
    "CORE SCIENTIFIC INC NEW": "CORZ",
    "CORE SCIENTIFIC INC": "CORZ",
    "SANDISK CORP": "SNDK",
    "BLOOM ENERGY CORP": "BE",
    "BITFARMS LTD": "BITF",
    "COUPANG INC": "CPNG",
    "GLOBAL E ONLINE LTD": "GLBE",
    "SAILPOINT INC": "SAIL",
    "CHIME FINL INC": "CHYM",
    "NU HLDGS LTD": "NU",
    "DATADOG INC": "DDOG",
    "ROOT INC": "ROOT",
    "WEALTHFRONT CORP": "WLTH",
    "OSCAR HEALTH INC": "OSCR",
    "ZOOMINFO TECHNOLOGIES INC": "GTM",
    "SOLARIS ENERGY INFRAS INC": "SEI",
    "T1 ENERGY INC": "TE-WT",
    "POWER SOLUTIONS INTL INC": "PSIX",
    "HIVE DIGITAL TECHNOLOGIES LT": "HIVE",
    "PROPETRO HLDG CORP": "PUMP",
    "SHARONAI HOLDINGS INC": "SHAZ",
}


def resolve_symbol(issuer: str, cusip: str, known: dict[str, str] | None = None) -> str | None:
    known = known or {}
    issuer_u = issuer.upper().strip()
    if issuer_u in ISSUER_OVERRIDES:
        return ISSUER_OVERRIDES[issuer_u]
    for sym in known:
        if sym and sym in issuer_u:
            return sym
    tickers = sec_ticker_map()
    if issuer_u in tickers:
        return tickers[issuer_u]
    for title, ticker in tickers.items():
        if issuer_u.startswith(title[:12]) or title.startswith(issuer_u[:12]):
            return ticker
    return None


def _pct_change(last: float, base: float) -> float | None:
    if not math.isfinite(last) or not base or not math.isfinite(base) or base <= 0:
        return None
    return ((last / base) - 1.0) * 100.0


def _finite_float(value) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _horizon_returns(hist) -> dict[str, float | None]:
    if hist is None or hist.empty:
        return {"5d": None, "1d": None, "1m": None, "3m": None, "ytd": None, "1y": None}
    closes = hist["Close"]
    last = _finite_float(closes.iloc[-1])
    if last is None or last <= 0:
        return {"5d": None, "1d": None, "1m": None, "3m": None, "ytd": None, "1y": None}
    n = len(closes)

    def idx_back(days: int) -> float | None:
        if n > days:
            return _finite_float(closes.iloc[-(days + 1)])
        return _finite_float(closes.iloc[0]) if n else None

    year_start = datetime(datetime.now().year, 1, 1)
    ytd_base = None
    for i, ts in enumerate(closes.index):
        if ts.to_pydatetime().replace(tzinfo=None) >= year_start:
            ytd_base = _finite_float(closes.iloc[i])
            break
    if ytd_base is None and n:
        ytd_base = _finite_float(closes.iloc[0])

    return {
        "5d": _pct_change(last, idx_back(5)),
        "1d": _pct_change(last, idx_back(1)),
        "1m": _pct_change(last, idx_back(21)),
        "3m": _pct_change(last, idx_back(63)),
        "ytd": _pct_change(last, ytd_base),
        "1y": _pct_change(last, idx_back(252)),
    }


def _material_swing_hurdle(hist) -> float:
    ranges: list[float] = []
    try:
        for high, low, close in zip(hist["High"], hist["Low"], hist["Close"]):
            close_f = float(close)
            if close_f > 0:
                ranges.append(abs(float(high) - float(low)) / close_f)
    except Exception:
        return 0.06
    if not ranges:
        return 0.06
    return max(0.035, min(0.12, median(ranges[-126:]) * 4.0))


def _detect_swings(hist, *, window: int = 3, hurdle: float | None = None) -> list[dict]:
    if hist is None or hist.empty or len(hist) < window * 2 + 10:
        return []
    if not all(c in hist.columns for c in ("High", "Low", "Close")):
        return []
    hurdle = _material_swing_hurdle(hist) if hurdle is None else float(hurdle)
    highs = [float(v) for v in hist["High"]]
    lows = [float(v) for v in hist["Low"]]
    idx = list(hist.index)
    raw: list[dict] = []
    for i in range(window, len(hist) - window):
        high_slice = highs[i - window : i + window + 1]
        low_slice = lows[i - window : i + window + 1]
        if highs[i] == max(high_slice):
            raw.append({"idx": i, "date": str(idx[i].date()), "kind": "high", "price": highs[i]})
        if lows[i] == min(low_slice):
            raw.append({"idx": i, "date": str(idx[i].date()), "kind": "low", "price": lows[i]})

    alternating: list[dict] = []
    for swing in sorted(raw, key=lambda r: (r["idx"], 0 if r["kind"] == "high" else 1)):
        if not alternating:
            alternating.append(swing)
            continue
        prev = alternating[-1]
        if prev["kind"] == swing["kind"]:
            more_extreme = (
                swing["price"] > prev["price"] if swing["kind"] == "high" else swing["price"] < prev["price"]
            )
            if more_extreme:
                alternating[-1] = swing
            continue
        dist = abs(swing["price"] / prev["price"] - 1.0) if prev["price"] else 0.0
        if dist >= hurdle:
            alternating.append(swing)
    return _cleanup_latest_swing(alternating, highs, lows)


def _cleanup_latest_swing(swings: list[dict], highs: list[float], lows: list[float]) -> list[dict]:
    """Remove the latest swing if subsequent prices prove it was a false positive."""
    cleaned = list(swings)
    for _ in range(2):
        high_swings = [s for s in cleaned if s["kind"] == "high"]
        low_swings = [s for s in cleaned if s["kind"] == "low"]
        if not high_swings or not low_swings:
            break
        latest_high = high_swings[-1]
        latest_low = low_swings[-1]
        high_invalidated = max(highs[latest_high["idx"] :], default=latest_high["price"]) > latest_high["price"]
        low_invalidated = min(lows[latest_low["idx"] :], default=latest_low["price"]) < latest_low["price"]
        inconsistent = latest_high["price"] < latest_low["price"]
        remove_idx = None
        if latest_high["idx"] > latest_low["idx"] and (high_invalidated or inconsistent):
            remove_idx = cleaned.index(latest_high)
        elif latest_low["idx"] > latest_high["idx"] and (low_invalidated or inconsistent):
            remove_idx = cleaned.index(latest_low)
        if remove_idx is None:
            break
        cleaned.pop(remove_idx)
    return cleaned


def _floor_ceiling_structure(hist) -> dict:
    """Compact floor/ceiling regime read from significant alternating swings."""
    if hist is None or hist.empty or len(hist) < 80:
        return {
            "status": "insufficient_history",
            "regime": "unknown",
            "method": "floor_ceiling_swing",
            "detail": "Need at least 80 daily bars for floor/ceiling swing structure.",
        }
    if not all(c in hist.columns for c in ("High", "Low", "Close")):
        return {
            "status": "missing_ohlc",
            "regime": "unknown",
            "method": "floor_ceiling_swing",
            "detail": "OHLC history unavailable for floor/ceiling swing structure.",
        }
    hurdle = _material_swing_hurdle(hist)
    swings = _detect_swings(hist, hurdle=hurdle)
    if len(swings) < 4:
        return {
            "status": "insufficient_swings",
            "regime": "unknown",
            "method": "floor_ceiling_swing",
            "material_distance_pct": round(hurdle * 100.0, 2),
            "swing_count": len(swings),
            "detail": "Not enough material alternating swings to define a stable floor/ceiling regime.",
        }

    close = float(hist["Close"].iloc[-1])
    peak = -math.inf
    bottom = math.inf
    floor = None
    ceiling = None
    discovery_swing_low = None
    discovery_swing_high = None
    regime = "unknown"
    reason = "No material floor/ceiling break yet."

    for swing in swings:
        price = float(swing["price"])
        if swing["kind"] == "high":
            if price > peak:
                peak = price
            elif peak > 0 and (peak - price) / peak >= hurdle:
                regime = "bear"
                ceiling = price
                discovery_swing_high = price
                reason = "A material swing high printed below the peak."
        else:
            if price < bottom:
                bottom = price
            elif bottom < math.inf and bottom > 0 and (price - bottom) / bottom >= hurdle:
                regime = "bull"
                floor = price
                discovery_swing_low = price
                reason = "A material swing low printed above the bottom."

    if regime == "bear" and ceiling is not None and close > ceiling:
        regime = "bull"
        reason = "Price crossed back above the ceiling after a bearish regime."
    elif regime == "bull" and floor is not None and close < floor:
        regime = "bear"
        reason = "Price crossed back below the floor after a bullish regime."

    return {
        "status": "ok",
        "method": "floor_ceiling_swing",
        "regime": regime,
        "detail": reason,
        "material_distance_pct": round(hurdle * 100.0, 2),
        "swing_count": len(swings),
        "last_close": round(close, 4),
        "peak": None if peak == -math.inf else round(peak, 4),
        "bottom": None if bottom == math.inf else round(bottom, 4),
        "floor": None if floor is None else round(float(floor), 4),
        "ceiling": None if ceiling is None else round(float(ceiling), 4),
        "discovery_swing_low": None if discovery_swing_low is None else round(float(discovery_swing_low), 4),
        "discovery_swing_high": None if discovery_swing_high is None else round(float(discovery_swing_high), 4),
        "recent_swings": [
            {
                "date": s["date"],
                "kind": s["kind"],
                "price": round(float(s["price"]), 4),
            }
            for s in swings[-6:]
        ],
    }


def _price_row_from_history(hist) -> dict:
    if hist is None or hist.empty or "Close" not in hist.columns:
        return dict(_EMPTY_PRICE)
    rets = _horizon_returns(hist)
    last = _finite_float(hist["Close"].iloc[-1])
    if last is None or last <= 0:
        return dict(_EMPTY_PRICE)
    return {
        "last_price": last,
        "five_day_pct": rets["5d"],
        "one_day_pct": rets["1d"],
        "returns": rets,
        "price_structure": _floor_ceiling_structure(hist),
    }


def _fetch_one_symbol(sym: str) -> dict:
    try:
        hist = yf.Ticker(sym).history(period="2y", auto_adjust=True)
        return _price_row_from_history(hist)
    except Exception as exc:
        logger.debug("price fetch failed for %s: %s", sym, exc)
        return dict(_EMPTY_PRICE)


def _fetch_chunk(symbols: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not symbols:
        return out
    try:
        tickers = yf.Tickers(" ".join(symbols))
        for sym in symbols:
            try:
                ticker = tickers.tickers.get(sym)
                if ticker is None:
                    out[sym] = dict(_EMPTY_PRICE)
                    continue
                hist = ticker.history(period="2y", auto_adjust=True)
                out[sym] = _price_row_from_history(hist)
            except Exception:
                out[sym] = dict(_EMPTY_PRICE)
    except Exception as exc:
        logger.warning("bulk price chunk failed (%d symbols): %s", len(symbols), exc)
        for sym in symbols:
            out.setdefault(sym, dict(_EMPTY_PRICE))
    for sym in symbols:
        row = out.get(sym) or dict(_EMPTY_PRICE)
        if _finite_float(row.get("last_price")) is None:
            out[sym] = _fetch_one_symbol(sym)
    return out


def fetch_prices(symbols: list[str]) -> dict[str, dict]:
    """Fetch last price and horizon returns; never fail the whole universe on one error."""
    symbols = sorted({s.upper().strip() for s in symbols if s})
    out: dict[str, dict] = {}
    if not symbols:
        return out
    for start in range(0, len(symbols), CHUNK_SIZE):
        chunk = symbols[start : start + CHUNK_SIZE]
        out.update(_fetch_chunk(chunk))
    priced = sum(1 for row in out.values() if _finite_float(row.get("last_price")) is not None)
    if priced == 0:
        logger.warning("fetch_prices returned 0/%d priced symbols", len(symbols))
    elif priced < len(symbols) * 0.5:
        logger.warning("fetch_prices only priced %d/%d symbols", priced, len(symbols))
    return out
