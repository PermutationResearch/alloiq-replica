from __future__ import annotations

import math
from typing import Any

COMMODITY_PROXIES: dict[str, dict[str, Any]] = {
    "oil_gas": {
        "label": "Oil & gas",
        "symbols": ("USO", "XLE"),
        "keywords": ("oil", "gas", "petroleum", "lng", "drilling", "offshore"),
    },
    "uranium": {
        "label": "Uranium / nuclear fuel",
        "symbols": ("URA", "CCJ"),
        "keywords": ("uranium", "nuclear", "cameco"),
    },
    "gold": {
        "label": "Gold / precious metals",
        "symbols": ("GLD", "GDX", "SIL"),
        "keywords": ("gold", "silver", "precious", "royalty", "miner"),
    },
    "copper": {
        "label": "Copper / electrification metals",
        "symbols": ("COPX", "FCX"),
        "keywords": ("copper", "freeport", "southern copper"),
    },
    "steel": {
        "label": "Steel / ferrous metals",
        "symbols": ("SLX", "XME"),
        "keywords": ("steel", "iron", "alcoa", "aluminum", "ferro"),
    },
    "fertilizer": {
        "label": "Fertilizer / agriculture inputs",
        "symbols": ("DBA", "MOO"),
        "keywords": ("fertilizer", "potash", "mosaic", "nitrogen", "ammonia"),
    },
    "materials": {
        "label": "Broad materials",
        "symbols": ("XME", "XLB"),
        "keywords": ("chemical", "materials", "mining", "metals"),
    },
}

SYMBOL_COMMODITY_HINTS: dict[str, str] = {
    "AA": "steel",
    "AGI": "gold",
    "AR": "oil_gas",
    "BTU": "oil_gas",
    "CCJ": "uranium",
    "CF": "fertilizer",
    "CLF": "steel",
    "CNX": "oil_gas",
    "COP": "oil_gas",
    "CVE": "oil_gas",
    "EGO": "gold",
    "EQT": "oil_gas",
    "FCX": "copper",
    "FSM": "gold",
    "GOLD": "gold",
    "HBM": "copper",
    "IAG": "gold",
    "LAC": "materials",
    "MOS": "fertilizer",
    "MP": "materials",
    "NEM": "gold",
    "NUE": "steel",
    "NXE": "uranium",
    "URG": "uranium",
    "UROY": "uranium",
    "OVV": "oil_gas",
    "PSX": "oil_gas",
    "RGLD": "gold",
    "RRC": "oil_gas",
    "SCCO": "copper",
    "SLB": "oil_gas",
    "STLD": "steel",
    "SU": "oil_gas",
    "UEC": "uranium",
    "UUUU": "uranium",
    "VLO": "oil_gas",
    "XOM": "oil_gas",
}


def commodity_proxy_symbols() -> list[str]:
    symbols: set[str] = set()
    for spec in COMMODITY_PROXIES.values():
        symbols.update(str(s).upper() for s in spec["symbols"])
    return sorted(symbols)


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _mean_present(values: list[float | None]) -> float | None:
    present = [float(v) for v in values if v is not None]
    if not present:
        return None
    return sum(present) / len(present)


def _price_return(prices: dict[str, dict], symbol: str, horizon: str) -> float | None:
    row = prices.get(symbol.upper()) or {}
    returns = row.get("returns") if isinstance(row.get("returns"), dict) else {}
    raw = returns.get(horizon)
    if raw is None and horizon == "5d":
        raw = row.get("five_day_pct")
    if raw is None and horizon == "1d":
        raw = row.get("one_day_pct")
    return _as_float(raw)


def _proxy_tape(exposure: str, prices: dict[str, dict]) -> dict[str, Any]:
    spec = COMMODITY_PROXIES.get(exposure, COMMODITY_PROXIES["materials"])
    symbols = tuple(str(s).upper() for s in spec["symbols"])
    one_m = _mean_present([_price_return(prices, s, "1m") for s in symbols])
    three_m = _mean_present([_price_return(prices, s, "3m") for s in symbols])
    one_y = _mean_present([_price_return(prices, s, "1y") for s in symbols])
    five_d = _mean_present([_price_return(prices, s, "5d") for s in symbols])
    hot_score = _clip(((three_m or 0.0) / 18.0 + (one_y or 0.0) / 35.0) * 50.0, -100.0, 100.0)
    if hot_score >= 35:
        phase = "hot"
    elif hot_score <= -25:
        phase = "cold"
    else:
        phase = "mixed"
    return {
        "exposure": exposure,
        "label": spec["label"],
        "proxy_symbols": list(symbols),
        "five_day_pct": round(five_d, 2) if five_d is not None else None,
        "one_month_pct": round(one_m, 2) if one_m is not None else None,
        "three_month_pct": round(three_m, 2) if three_m is not None else None,
        "one_year_pct": round(one_y, 2) if one_y is not None else None,
        "cycle_heat_score": round(hot_score, 2),
        "phase": phase,
    }


def infer_commodity_exposure(row: dict[str, Any]) -> str | None:
    sym = str(row.get("Ticker") or row.get("symbol") or "").upper().strip()
    if sym in SYMBOL_COMMODITY_HINTS:
        return SYMBOL_COMMODITY_HINTS[sym]

    sector = str(row.get("Sector") or row.get("sector") or "").lower()
    name = str(row.get("Name") or row.get("name") or "").lower()
    text = f"{sector} {name}"

    for exposure, spec in COMMODITY_PROXIES.items():
        if any(word in text for word in spec["keywords"]):
            return exposure
    if "energy" in sector:
        return "oil_gas"
    if "basic materials" in sector or "materials" in sector:
        return "materials"
    return None


def _margin_context(row: dict[str, Any]) -> dict[str, float | None]:
    return {
        "gross_margin": _as_float(row.get("Gross_Profit_Margin")),
        "operating_margin": _as_float(row.get("Operating_Margin")),
        "net_margin": _as_float(row.get("Net_Profit_Margin")),
        "fcf_yield": _as_float(row.get("FCF_Yield")),
        "earnings_yield": _as_float(row.get("Earnings_Yield")),
        "sales_growth_ttm": _as_float(row.get("Sales_Growth_TTM")),
        "current_ratio": _as_float(row.get("Current_Ratio")),
        "debt_ratio": _as_float(row.get("Debt_Ratio")),
        "interest_coverage": _as_float(row.get("Interest_Coverage")),
        "alpha_score": _as_float(row.get("Alpha_Score")),
    }


def _earning_scores(metrics: dict[str, float | None], tape: dict[str, Any]) -> tuple[float, float, list[str]]:
    op = metrics["operating_margin"]
    net = metrics["net_margin"]
    fcf = metrics["fcf_yield"]
    ey = metrics["earnings_yield"]
    alpha = metrics["alpha_score"]
    current = metrics["current_ratio"]
    debt = metrics["debt_ratio"]
    interest = metrics["interest_coverage"]
    heat = float(tape.get("cycle_heat_score") or 0.0)

    flags: list[str] = []
    peak_profit = 0.0
    trough_profit = 0.0

    if op is not None:
        peak_profit += _clip((op - 18.0) / 22.0, 0.0, 1.0) * 28.0
        trough_profit += _clip((8.0 - op) / 18.0, 0.0, 1.0) * 22.0
        if op >= 25:
            flags.append("operating margin above cycle-normal range")
        if op <= 5:
            flags.append("operating margin near trough/negative range")
    if net is not None:
        peak_profit += _clip((net - 14.0) / 22.0, 0.0, 1.0) * 20.0
        trough_profit += _clip((4.0 - net) / 16.0, 0.0, 1.0) * 18.0
    if fcf is not None:
        peak_profit += _clip((fcf - 7.0) / 10.0, 0.0, 1.0) * 16.0
        trough_profit += _clip((1.0 - fcf) / 9.0, 0.0, 1.0) * 14.0
        if fcf >= 9:
            flags.append("high FCF yield may be peak-cycle cash flow")
        if fcf <= 0:
            flags.append("weak or negative FCF yield")
    if ey is not None:
        peak_profit += _clip((ey - 7.0) / 8.0, 0.0, 1.0) * 10.0
    if alpha is not None:
        peak_profit += _clip((-alpha - 0.2) / 1.8, 0.0, 1.0) * 10.0
        trough_profit += _clip((alpha - 0.2) / 1.8, 0.0, 1.0) * 10.0

    commodity_tailwind = _clip(heat / 60.0, 0.0, 1.0)
    commodity_headwind = _clip((-heat) / 55.0, 0.0, 1.0)
    peak_score = peak_profit + commodity_tailwind * 22.0
    trough_score = trough_profit + commodity_headwind * 22.0

    balance_ok = 0.0
    if current is not None and current >= 1.0:
        balance_ok += 6.0
    if debt is not None and debt <= 0.65:
        balance_ok += 6.0
    if interest is not None and interest >= 3.0:
        balance_ok += 5.0
    trough_score += balance_ok

    if tape.get("phase") == "hot":
        flags.append("commodity proxy is hot")
    elif tape.get("phase") == "cold":
        flags.append("commodity proxy is cold")

    return round(_clip(peak_score, 0, 100), 2), round(_clip(trough_score, 0, 100), 2), flags


def build_commodity_cycle_block(
    quant: dict[str, Any],
    prices: dict[str, dict],
    gw: dict[str, float],
    *,
    today: str,
    max_rows: int = 40,
) -> dict[str, Any]:
    if not isinstance(quant, dict) or quant.get("status") != "ok":
        return {
            "status": "skipped",
            "as_of": today,
            "summary": "Run the quant pipeline to screen commodity-linked earnings cyclicality.",
            "rows": [],
            "over_earning": [],
            "under_earning": [],
        }

    rows: list[dict[str, Any]] = []
    for quant_row in quant.get("rankings") or []:
        if not isinstance(quant_row, dict):
            continue
        symbol = str(quant_row.get("Ticker") or quant_row.get("symbol") or "").upper().strip()
        if not symbol:
            continue
        exposure = infer_commodity_exposure(quant_row)
        if not exposure:
            continue
        tape = _proxy_tape(exposure, prices)
        metrics = _margin_context(quant_row)
        peak_score, trough_score, flags = _earning_scores(metrics, tape)
        if peak_score < 35 and trough_score < 35:
            continue
        if peak_score >= trough_score:
            direction = "over_earning_watch"
            score = peak_score
            thesis = "Current profits may be above normalized earning power if the commodity tailwind fades."
            work = "Stress normalized margins, mid-cycle commodity price, and downside FCF."
        else:
            direction = "under_earning_watch"
            score = trough_score
            thesis = "Current profits may be below normalized earning power if the commodity headwind mean-reverts."
            work = "Check balance-sheet runway, cost curve position, and operating leverage to a commodity recovery."

        rows.append(
            {
                "symbol": symbol,
                "name": quant_row.get("Name"),
                "sector": quant_row.get("Sector"),
                "portfolio_weight": round(float(gw.get(symbol, 0.0)), 6),
                "direction": direction,
                "cycle_score": round(score, 2),
                "over_earning_score": peak_score,
                "under_earning_score": trough_score,
                "primary_exposure": exposure,
                "primary_exposure_label": tape["label"],
                "commodity_tape": tape,
                "metrics": {k: round(v, 4) for k, v in metrics.items() if v is not None},
                "flags": flags[:5],
                "thesis": thesis,
                "next_work": work,
                "disclaimer": "Screening signal only; not a normalized-earnings valuation model.",
            }
        )

    rows.sort(key=lambda row: float(row["cycle_score"]), reverse=True)
    over = [r for r in rows if r["direction"] == "over_earning_watch"][:max_rows]
    under = [r for r in rows if r["direction"] == "under_earning_watch"][:max_rows]
    top = rows[:max_rows]

    exposures: dict[str, int] = {}
    for row in top:
        label = str(row["primary_exposure"])
        exposures[label] = exposures.get(label, 0) + 1

    return {
        "status": "ok",
        "as_of": today,
        "version": "2026-06-commodity-cycle-v1",
        "methodology": (
            "Classifies commodity-linked Energy/Materials names, reads proxy commodity tape, "
            "and flags extreme profitability that may be peak-cycle over-earning or trough-cycle under-earning."
        ),
        "universe_count": len(rows),
        "published_count": len(over) + len(under),
        "summary": (
            f"{len(over)} over-earning risk candidates and {len(under)} under-earning recovery candidates "
            "from commodity-linked quant rows."
        ),
        "exposure_counts": exposures,
        "proxy_symbols": commodity_proxy_symbols(),
        "rows": top,
        "over_earning": over,
        "under_earning": under,
    }
