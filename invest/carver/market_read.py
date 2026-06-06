"""Turn Carver's futures positioning into an equity-book market read.

Carver runs a long/short systematic futures program (trend + carry). His
net asset-class stance is a clean, mechanical read on cross-asset
momentum. We translate that stance into risk-on/off and sector tilts for
the long-only equity book. This is an *interpretation layer* - it is
labelled as such in the UI, not presented as Carver's own equity calls.
"""

from __future__ import annotations

from .fetch import (
    CARVER_ENGINE_URL,
    CARVER_REPORTS_URL,
    fetch_carver_reports,
)
from .parse import (
    parse_instrument_list,
    parse_risk_report,
    parse_strategy_report,
)

# Net directional beta above/below this is treated as a meaningful tilt.
_TILT_THRESHOLD = 0.08
_STRONG_TILT = 0.25

# Human labels for Carver asset classes.
_ASSET_CLASS_LABEL = {
    "Equity": "Equity index",
    "Bond": "Government bonds",
    "FX": "Currencies (vs USD)",
    "Metals": "Metals",
    "OilGas": "Energy (oil & gas)",
    "Ags": "Agriculturals",
    "Vol": "Volatility",
    "Sector": "Equity sectors",
    "STIR": "Short-term rates",
    "Other": "Other",
}


def _direction(value: float | None) -> str:
    if value is None:
        return "flat"
    if value > 0:
        return "long"
    if value < 0:
        return "short"
    return "flat"


def _round(value, ndigits=2):
    try:
        return round(float(value), ndigits)
    except (TypeError, ValueError):
        return None


def _build_positions(
    instruments: list[dict],
    instrument_list: dict[str, dict[str, str]],
    strategy: dict[str, dict[str, float]],
) -> list[dict]:
    positions: list[dict] = []
    for inst in instruments:
        code = inst.get("code")
        if not code:
            continue
        pos = inst.get("position")
        if pos in (None, 0, 0.0):
            continue
        meta = instrument_list.get(code, {})
        strat = strategy.get(code, {})
        prev = strat.get("previous_position")
        opt = strat.get("optimised_position")
        changed = (
            prev is not None
            and opt is not None
            and abs((opt or 0) - (prev or 0)) > 1e-9
        )
        positions.append(
            {
                "code": code,
                "description": meta.get("description", code),
                "asset_class": meta.get("asset_class", "Other"),
                "region": meta.get("region", ""),
                "currency": meta.get("currency", ""),
                "contracts": _round(pos, 2),
                "direction": _direction(pos),
                "annual_risk_perc_capital": _round(inst.get("annual_risk_perc_capital")),
                "exposure_perc_capital": _round(inst.get("exposure_held_perc_capital")),
                "annual_vol_perc": _round(inst.get("annual_perc_stdev"), 1),
                "changed": bool(changed),
            }
        )
    positions.sort(
        key=lambda p: abs(p.get("annual_risk_perc_capital") or 0),
        reverse=True,
    )
    return positions


def _build_by_asset_class(
    beta: dict[str, float],
    risk_by_class: dict[str, float],
    positions: list[dict],
) -> list[dict]:
    long_counts: dict[str, int] = {}
    short_counts: dict[str, int] = {}
    for pos in positions:
        cls = pos.get("asset_class") or "Other"
        if pos.get("direction") == "long":
            long_counts[cls] = long_counts.get(cls, 0) + 1
        elif pos.get("direction") == "short":
            short_counts[cls] = short_counts.get(cls, 0) + 1

    classes = sorted(
        set(beta) | set(risk_by_class),
        key=lambda c: abs(beta.get(c, 0.0)),
        reverse=True,
    )
    rows: list[dict] = []
    for cls in classes:
        b = beta.get(cls)
        rows.append(
            {
                "asset_class": cls,
                "label": _ASSET_CLASS_LABEL.get(cls, cls),
                "beta": _round(b),
                "risk_pct": _round(risk_by_class.get(cls), 1),
                "stance": _direction(b),
                "long_count": long_counts.get(cls, 0),
                "short_count": short_counts.get(cls, 0),
            }
        )
    return rows


def _signed_phrase(value: float, long_text: str, short_text: str) -> str:
    return long_text if value > 0 else short_text


def _build_market_read(beta: dict[str, float], net_risk: float | None) -> dict:
    equity = beta.get("Equity", 0.0)
    bond = beta.get("Bond", 0.0)
    oilgas = beta.get("OilGas", 0.0)
    metals = beta.get("Metals", 0.0)
    ags = beta.get("Ags", 0.0)
    fx = beta.get("FX", 0.0)
    vol = beta.get("Vol", 0.0)

    implications: list[dict] = []

    def add(label: str, detail: str, lean: str, driver: str):
        implications.append({"label": label, "detail": detail, "lean": lean, "driver": driver})

    if abs(equity) >= _TILT_THRESHOLD:
        add(
            "Equity index",
            _signed_phrase(
                equity,
                "Net long global equity-index futures - trend models lean risk-on.",
                "Net short equity-index futures - trend models lean risk-off / defensive.",
            ),
            "risk-on" if equity > 0 else "risk-off",
            f"Equity beta {equity:+.2f}",
        )
    if abs(bond) >= _TILT_THRESHOLD:
        add(
            "Duration",
            _signed_phrase(
                bond,
                "Net long bonds - duration bid; disinflation / flight-to-safety lean.",
                "Net short bonds - positioned for higher / sticky yields (reflation).",
            ),
            "duration-long" if bond > 0 else "duration-short",
            f"Bond beta {bond:+.2f}",
        )
    if abs(oilgas) >= _TILT_THRESHOLD or abs(metals) >= _TILT_THRESHOLD or abs(ags) >= _TILT_THRESHOLD:
        commod = oilgas + metals + ags
        add(
            "Commodities",
            _signed_phrase(
                commod,
                "Net long commodities (energy / metals / ags) - inflation-sensitive lean.",
                "Net short commodities - disinflation / demand-softness lean.",
            ),
            "inflation" if commod > 0 else "disinflation",
            f"OilGas {oilgas:+.2f}, Metals {metals:+.2f}, Ags {ags:+.2f}",
        )
    if abs(fx) >= _TILT_THRESHOLD:
        add(
            "US dollar",
            _signed_phrase(
                fx,
                "Net long non-USD FX - USD-bearish lean (tailwind for multinationals / EM).",
                "Net long USD - USD-bullish lean (headwind for multinationals / EM).",
            ),
            "usd-bearish" if fx > 0 else "usd-bullish",
            f"FX beta {fx:+.2f}",
        )
    if abs(vol) >= 0.02:
        add(
            "Volatility",
            _signed_phrase(
                vol,
                "Net long volatility - hedged / stress-aware stance.",
                "Net short volatility - assumes a benign, low-vol regime.",
            ),
            "vol-long" if vol > 0 else "vol-short",
            f"Vol beta {vol:+.2f}",
        )

    # Equity-sector tilts for the long-only book.
    sectors: list[dict] = []

    def tilt(name: str, stance: str, detail: str):
        sectors.append({"sector": name, "stance": stance, "detail": detail})

    if bond < -_TILT_THRESHOLD:
        tilt("Financials", "favor", "Short-duration positioning favours banks / insurers on higher yields.")
        tilt("Utilities", "caution", "Bond-proxy; pressured if yields keep rising.")
        tilt("REITs", "caution", "Rate-sensitive; headwind from short-duration stance.")
        tilt("Long-duration growth", "caution", "High-multiple tech de-rates as discount rates rise.")
    elif bond > _TILT_THRESHOLD:
        tilt("Utilities", "favor", "Duration bid supports bond-proxy defensives.")
        tilt("REITs", "favor", "Falling-yield lean is supportive.")
        tilt("Long-duration growth", "favor", "Lower discount rates support high-multiple names.")

    if oilgas > _TILT_THRESHOLD:
        tilt("Energy", "favor", "Long oil & gas futures - supportive for energy equities.")
    elif oilgas < -_TILT_THRESHOLD:
        tilt("Energy", "caution", "Short energy futures - headwind for energy equities.")

    if metals > _TILT_THRESHOLD:
        tilt("Materials", "favor", "Long metals - supportive for miners / materials.")
    elif metals < -_TILT_THRESHOLD:
        tilt("Materials", "caution", "Short metals - headwind for miners / materials.")

    if equity > _TILT_THRESHOLD and vol < 0:
        tilt("Cyclicals / high-beta", "favor", "Risk-on lean with short vol favours cyclicals and beta.")
    elif equity < -_TILT_THRESHOLD:
        tilt("Defensives / staples", "favor", "Risk-off lean favours low-beta defensives.")

    # Headline stance.
    score = 0
    if equity > _TILT_THRESHOLD:
        score += 1
    elif equity < -_TILT_THRESHOLD:
        score -= 1
    if vol < -0.02:
        score += 1
    elif vol > 0.02:
        score -= 1
    if net_risk is not None:
        if net_risk > 2:
            score += 1
        elif net_risk < -2:
            score -= 1

    if score >= 2:
        headline = "Risk-on"
    elif score <= -2:
        headline = "Risk-off"
    else:
        headline = "Mixed"
    if headline == "Risk-on" and vol > 0:
        headline = "Risk-on (hedged)"
    if headline == "Risk-on" and bond < -_STRONG_TILT:
        headline = "Risk-on (reflationary)"

    summary = _headline_summary(headline, equity, bond, oilgas, metals, ags, vol)

    return {
        "headline": headline,
        "summary": summary,
        "score": score,
        "equity_beta": _round(equity),
        "bond_beta": _round(bond),
        "vol_beta": _round(vol),
        "implications": implications,
        "sector_tilts": sectors,
    }


def _headline_summary(headline, equity, bond, oilgas, metals, ags, vol) -> str:
    parts: list[str] = []
    if equity > _TILT_THRESHOLD:
        parts.append("net long equities")
    elif equity < -_TILT_THRESHOLD:
        parts.append("net short equities")
    if bond < -_TILT_THRESHOLD:
        parts.append("short duration")
    elif bond > _TILT_THRESHOLD:
        parts.append("long duration")
    if (oilgas + metals + ags) > _TILT_THRESHOLD:
        parts.append("long commodities")
    elif (oilgas + metals + ags) < -_TILT_THRESHOLD:
        parts.append("short commodities")
    if vol < -0.02:
        parts.append("short vol")
    elif vol > 0.02:
        parts.append("long vol")
    if not parts:
        return f"{headline}: Carver's trend book is broadly flat across asset classes."
    return f"{headline}: Carver's trend book is " + ", ".join(parts) + "."


def build_carver_block(reports: dict | None = None) -> dict:
    """Assemble the full ``carver`` payload block from the report files."""
    if reports is None:
        reports = fetch_carver_reports()

    risk = parse_risk_report(reports.get("risk_report"))
    strategy = parse_strategy_report(reports.get("strategy_report"))
    instrument_list = parse_instrument_list(reports.get("instrument_list"))

    instruments = risk.get("instruments") or []
    beta = risk.get("beta_loadings") or {}
    risk_by_class = risk.get("risk_by_asset_class") or {}
    net_risk = risk.get("net_risk_pct")

    positions = _build_positions(instruments, instrument_list, strategy)
    by_asset_class = _build_by_asset_class(beta, risk_by_class, positions)
    market_read = _build_market_read(beta, net_risk)

    sources = reports.get("sources") or {}
    commits = reports.get("commits") or {}
    status = "ok" if reports.get("ok") else "unavailable"
    if reports.get("ok") and not reports.get("live"):
        status = "cached"

    return {
        "status": status,
        "as_of": risk.get("produced_at"),
        "fetched_at": reports.get("fetched_at"),
        "sources": sources,
        "commits": commits,
        "totals": {
            "total_risk_pct": risk.get("total_risk_pct"),
            "margin_pct": risk.get("margin_pct"),
            "net_risk_pct": net_risk,
            "gross_risk_pct": risk.get("gross_risk_pct"),
            "position_count": len(positions),
        },
        "market_read": market_read,
        "by_asset_class": by_asset_class,
        "positions": positions,
        "meta": {
            "reports_url": CARVER_REPORTS_URL,
            "commits_url": "https://github.com/robcarver17/reports/commits",
            "engine_url": CARVER_ENGINE_URL,
            "strategy": "dynamic_TF_carry (trend + carry)",
            "note": (
                "Carver trades a long/short systematic futures program. The "
                "market read is an interpretation of his net asset-class "
                "stance for this long-only equity book - not his own equity calls."
            ),
        },
    }
