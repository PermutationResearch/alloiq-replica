from __future__ import annotations

from statistics import median

from invest.config import bucket_for


HORIZON_META = [
    ("5d", "5D"),
    ("1m", "1M"),
    ("3m", "3M"),
    ("ytd", "YTD"),
    ("1y", "1Y"),
]

BENCHMARK_ETFS = {
    "Nasdaq 100": "QQQ",
    "S&P 500": "SPY",
    "Semiconductors": "SOXX",
    "Software": "IGV",
}


def weighted_portfolio_return(weights: dict[str, float], prices: dict[str, dict], horizon: str) -> tuple[float | None, float]:
    """Return (portfolio_return_pct, price_coverage_pct)."""
    total_w = sum(weights.values()) or 1.0
    covered = 0.0
    acc = 0.0
    for sym, w in weights.items():
        px = prices.get(sym, {})
        r = px.get("returns", {}).get(horizon)
        if r is None:
            r = px.get("five_day_pct") if horizon == "5d" else None
        if r is None:
            continue
        covered += w
        acc += w * r
    if covered <= 0:
        return None, 0.0
    return acc / covered, (covered / total_w) * 100.0


def manager_proxy_return(manager: dict, prices: dict[str, dict], horizon: str, top_n: int = 10) -> float | None:
    positions = (manager.get("positions") or manager.get("top_positions") or [])[:top_n]
    if not positions:
        return None
    total = sum(p.get("fund_weight", 0) for p in positions) or 1.0
    acc = 0.0
    covered = 0.0
    for p in positions:
        sym = p.get("symbol")
        if not sym:
            continue
        w = p.get("fund_weight", 0) / total
        px = prices.get(sym, {})
        r = px.get("returns", {}).get(horizon)
        if r is None:
            continue
        acc += w * r
        covered += w
    return acc / covered if covered > 0 else None


def build_horizon_returns(gw: dict[str, float], prices: dict[str, dict]) -> list[dict]:
    rows = []
    for key, label in HORIZON_META:
        ret, cov = weighted_portfolio_return(gw, prices, key)
        rows.append(
            {
                "key": key,
                "label": label,
                "portfolio_return": round(ret, 2) if ret is not None else None,
                "price_coverage_pct": round(cov, 2),
                "basis": "current_weight_price_proxy",
                "is_actual_return": False,
            }
        )
    return rows


def build_attribution(gw: dict[str, float], prices: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    rows = []
    for sym, w in gw.items():
        px = prices.get(sym, {})
        five_d = px.get("five_day_pct")
        if five_d is None:
            continue
        contrib = w * five_d / 100.0 * 100  # pp contribution
        rows.append(
            {
                "symbol": sym,
                "weight": w,
                "bucket": bucket_for(sym),
                "five_day_pct": round(five_d, 2),
                "contribution_pct": round(contrib, 2),
            }
        )
    contributors = sorted([r for r in rows if r["contribution_pct"] > 0], key=lambda x: -x["contribution_pct"])
    detractors = sorted([r for r in rows if r["contribution_pct"] < 0], key=lambda x: x["contribution_pct"])
    return contributors[:8], detractors[:5]


def build_benchmarks(
    gw: dict[str, float],
    prices: dict[str, dict],
    manager_payloads: list[dict],
    tier1_keys: set[str],
    primary_horizon: str = "3m",
) -> list[dict]:
    port_ret, _ = weighted_portfolio_return(gw, prices, primary_horizon)
    out = []

    tier1_returns = []
    for m in manager_payloads:
        if m.get("manager_key") not in tier1_keys:
            continue
        r = manager_proxy_return(m, prices, primary_horizon)
        if r is not None:
            tier1_returns.append(r)
    peer_median = median(tier1_returns) if tier1_returns else None

    if peer_median is not None and port_ret is not None:
        out.append(
            {
                "name": "AI Thesis Core median proxy",
                "symbol": "13F proxy",
                "horizon": primary_horizon,
                "return_pct": round(peer_median, 2),
                "return_5d": round(peer_median, 2),
                "portfolio_vs_benchmark": round(port_ret - peer_median, 2),
                "active_vs_portfolio": round(port_ret - peer_median, 2),
            }
        )

    for name, etf in BENCHMARK_ETFS.items():
        px = prices.get(etf, {})
        r = px.get("returns", {}).get(primary_horizon)
        if r is None:
            continue
        vs = round(port_ret - r, 2) if port_ret is not None else None
        out.append(
            {
                "name": name,
                "symbol": etf,
                "horizon": primary_horizon,
                "return_pct": round(r, 2),
                "return_5d": round(px.get("returns", {}).get("5d") or r, 2),
                "portfolio_vs_benchmark": vs,
            }
        )
    return out


def build_study_queue(
    gw: dict[str, float],
    prices: dict[str, dict],
    exposure_gaps: list[dict],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    contributors, detractors = build_attribution(gw, prices)
    for row in contributors[:6]:
        items.append(
            {
                "symbol": row["symbol"],
                "signal": "return attribution",
                "portfolio_weight": row["weight"],
                "five_day_pct": row["five_day_pct"],
                "contribution_pct": row["contribution_pct"],
                "question": "Did the gain improve forward expected return, or mostly reduce the margin of safety?",
            }
        )
    for row in detractors[:3]:
        items.append(
            {
                "symbol": row["symbol"],
                "signal": "return attribution",
                "portfolio_weight": row["weight"],
                "five_day_pct": row["five_day_pct"],
                "contribution_pct": row["contribution_pct"],
                "question": "Is the drawdown a thesis violation, macro beta, or a better entry?",
            }
        )
    for gap in exposure_gaps:
        if gap.get("type") != "risk_review":
            continue
        items.append(
            {
                "symbol": gap["symbol"],
                "signal": "risk_review",
                "portfolio_weight": gap.get("portfolio_weight"),
                "peer_avg_weight": gap.get("peer_avg_weight"),
                "score": gap.get("score"),
                "question": gap.get("action") or "Re-underwrite sizing, hedge need, and falsifier before adding exposure.",
            }
        )
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in items:
        key = f"{item['symbol']}:{item['signal']}"
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped[:12]


def build_portfolio_benchmark(
    gw: dict[str, float],
    prices: dict[str, dict],
    manager_payloads: list[dict],
    tier1_keys: set[str],
    action_queue: list[dict],
    exposure_gaps: list[dict],
) -> dict:
    horizon_returns = build_horizon_returns(gw, prices)
    primary = next((h for h in horizon_returns if h["key"] == "3m"), horizon_returns[0])
    contributors, detractors = build_attribution(gw, prices)
    ret_5d, cov_5d = weighted_portfolio_return(gw, prices, "5d")
    study_queue = build_study_queue(gw, prices, exposure_gaps)

    return {
        "action_queue": action_queue,
        "exposure_gaps": exposure_gaps,
        "study_queue": study_queue,
        "horizon_returns": horizon_returns,
        "benchmarks": build_benchmarks(gw, prices, manager_payloads, tier1_keys),
        "primary_horizon": primary["key"],
        "primary_label": primary["label"],
        "primary_portfolio_return": primary["portfolio_return"],
        "primary_price_coverage_pct": primary["price_coverage_pct"],
        "portfolio_return_5d": round(ret_5d, 2) if ret_5d is not None else None,
        "price_coverage_pct": round(cov_5d, 2),
        "return_basis": "current_weight_price_proxy",
        "actual_return_available": False,
        "peer_basis": "tier_1_focus_managers",
        "top_contributors": contributors,
        "top_detractors": detractors,
    }
