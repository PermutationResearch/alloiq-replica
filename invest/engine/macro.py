from __future__ import annotations

from statistics import mean
from typing import Any

# Cross-asset tape rows published on Thelma Finance Trade OS (macro regime panel).
MACRO_TAPE: tuple[dict[str, str], ...] = (
    {"symbol": "QQQ", "label": "Nasdaq 100", "lens": "AI beta"},
    {"symbol": "SMH", "label": "Semiconductors", "lens": "compute cycle"},
    {"symbol": "IGV", "label": "Software", "lens": "AI software monetization"},
    {"symbol": "IWM", "label": "Small caps", "lens": "risk appetite"},
    {"symbol": "SPY", "label": "S&P 500", "lens": "broad tape"},
    {"symbol": "TLT", "label": "Long Treasuries", "lens": "duration/liquidity"},
    {"symbol": "HYG", "label": "High Yield", "lens": "credit risk"},
    {"symbol": "LQD", "label": "Investment Grade", "lens": "credit quality"},
    {"symbol": "UUP", "label": "US Dollar", "lens": "global liquidity"},
    {"symbol": "GLD", "label": "Gold", "lens": "hard-asset hedge"},
    {"symbol": "USO", "label": "Oil", "lens": "energy/input costs"},
    {"symbol": "XLE", "label": "Energy", "lens": "resource equities"},
    {"symbol": "XLU", "label": "Utilities", "lens": "power/grid proxy"},
    {"symbol": "^VIX", "label": "VIX", "lens": "volatility"},
    {"symbol": "^TNX", "label": "10Y Yield", "lens": "rates"},
    {"symbol": "BTC-USD", "label": "Bitcoin", "lens": "liquidity beta"},
)

MACRO_PLAYBOOK: tuple[str, ...] = (
    "Keep gross exposure tied to evidence quality instead of narrative confidence.",
    "Track whether AI infrastructure, software, and power baskets are confirming each other.",
    "Prefer ideas with clear falsifiers and an identifiable catalyst path.",
)

SCORE_BASKETS: dict[str, tuple[str, ...]] = {
    "ai_momentum": ("QQQ", "SMH", "IGV"),
    "risk_momentum": ("IWM", "SPY", "HYG", "BTC-USD"),
    "defensive_momentum": ("TLT", "GLD", "XLU"),
}


def macro_symbols() -> list[str]:
    syms = {row["symbol"] for row in MACRO_TAPE}
    for basket in SCORE_BASKETS.values():
        syms.update(basket)
    syms.update({"^VIX", "^TNX", "UUP"})
    return sorted(syms)


def _five_day(prices: dict[str, dict], symbol: str) -> float | None:
    px = prices.get(symbol, {})
    if px.get("five_day_pct") is not None:
        return float(px["five_day_pct"])
    return px.get("returns", {}).get("5d")


def _one_day(prices: dict[str, dict], symbol: str) -> float | None:
    px = prices.get(symbol, {})
    one_d = px.get("returns", {}).get("1d")
    if one_d is not None:
        return float(one_d)
    return px.get("one_day_pct")


def _basket_mean(prices: dict[str, dict], symbols: tuple[str, ...]) -> float | None:
    vals = [_five_day(prices, sym) for sym in symbols]
    usable = [v for v in vals if v is not None]
    if not usable:
        return None
    return round(mean(usable), 2)


def classify_regime(scores: dict[str, float | None]) -> str:
    ai = scores.get("ai_momentum")
    risk = scores.get("risk_momentum")
    defensive = scores.get("defensive_momentum")
    vol = scores.get("vol_move")
    if ai is not None and risk is not None and vol is not None:
        if ai >= 3.0 and risk >= 1.5 and vol <= -2.0:
            return "risk-on AI tape"
        if ai <= 0 and vol is not None and vol >= 2.0:
            return "risk-off de-risking"
        if ai >= 2.0 and risk is not None and risk < 0:
            return "narrow AI leadership"
        if defensive is not None and defensive >= 2.0 and ai is not None and ai < 1.0:
            return "defensive rotation"
    return "mixed macro tape"


def build_macro_block(prices: dict[str, dict]) -> dict[str, Any]:
    scores: dict[str, float | None] = {
        "ai_momentum": _basket_mean(prices, SCORE_BASKETS["ai_momentum"]),
        "risk_momentum": _basket_mean(prices, SCORE_BASKETS["risk_momentum"]),
        "defensive_momentum": _basket_mean(prices, SCORE_BASKETS["defensive_momentum"]),
        "vol_move": round(_five_day(prices, "^VIX"), 2) if _five_day(prices, "^VIX") is not None else None,
        "rates_move": round(_five_day(prices, "^TNX"), 2) if _five_day(prices, "^TNX") is not None else None,
        "dollar_move": round(_five_day(prices, "UUP"), 2) if _five_day(prices, "UUP") is not None else None,
    }

    tape: list[dict[str, Any]] = []
    for row in MACRO_TAPE:
        sym = row["symbol"]
        px = prices.get(sym, {})
        five_d = _five_day(prices, sym)
        if five_d is None and px.get("last_price") is None:
            continue
        tape.append(
            {
                "symbol": sym,
                "label": row["label"],
                "lens": row["lens"],
                "last": px.get("last_price"),
                "change_pct": round(_one_day(prices, sym), 2) if _one_day(prices, sym) is not None else None,
                "five_day_pct": round(five_d, 2) if five_d is not None else None,
            }
        )

    regime = classify_regime(scores)
    return {
        "regime": regime,
        "scores": scores,
        "tape": tape,
        "playbook": list(MACRO_PLAYBOOK),
    }
