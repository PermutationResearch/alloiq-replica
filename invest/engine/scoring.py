from __future__ import annotations

from dataclasses import dataclass

from invest.config import bucket_for
from invest.engine.consensus import SymbolConsensus

SENTIMENT_CATALYST_SCALE = 10.0
SENTIMENT_CATALYST_CAP = 5.0


def sentiment_catalyst_bonus(
    alpha_news_sentiment: float | None,
    *,
    cap: float = SENTIMENT_CATALYST_CAP,
) -> float:
    """Map Alpha Vantage sentiment (-1..1 typical) into catalyst points."""
    if alpha_news_sentiment is None:
        return 0.0
    raw = float(alpha_news_sentiment) * SENTIMENT_CATALYST_SCALE
    return max(-cap, min(cap, raw))


@dataclass
class SymbolScore:
    symbol: str
    bucket: str
    score: float
    score_components: dict[str, float]
    signal_families: list[str]
    signal_family_count: int
    manager_count: int
    portfolio_weight: float
    peer_avg_weight: float
    five_day_pct: float | None
    last_price: float | None
    put_heavy: bool
    news_count: int
    important_news_count: int
    event_types: list[str]
    event_score: float
    alpha_news_sentiment: float | None = None


def score_symbol(
    sym: str,
    consensus: SymbolConsensus | None,
    portfolio_weight: float,
    five_day_pct: float | None,
    last_price: float | None,
    news_count: int,
    event_types: list[str],
    limits: dict,
    important_news_count: int = 0,
    alpha_news_sentiment: float | None = None,
) -> SymbolScore:
    c = consensus or SymbolConsensus(symbol=sym, bucket=bucket_for(sym))
    mgr_max = limits["scoring"]["manager_max"]
    cat_max = limits["scoring"]["catalyst_max"]
    fit_max = limits["scoring"]["portfolio_fit_max"]
    px_max = limits["scoring"]["price_action_max"]
    opt_max = limits["scoring"]["option_tilt_max"]

    manager_pts = min(mgr_max, c.common_manager_count * 2.5 + c.tier1_avg_weight * 40)
    rss_catalyst_pts = len(event_types) * 6 + min(news_count, 15) * 0.5
    sentiment_pts = sentiment_catalyst_bonus(alpha_news_sentiment)
    catalyst_pts = min(cat_max, rss_catalyst_pts + sentiment_pts)
    fit_pts = fit_max if portfolio_weight > 0 else min(fit_max, c.tier1_manager_count * 3)
    px_pts = 0.0
    if five_day_pct is not None:
        if -8 <= five_day_pct <= 12:
            px_pts = min(px_max, abs(five_day_pct) * 0.8)
        elif five_day_pct < -8:
            px_pts = px_max * 0.3
        else:
            px_pts = px_max * 0.5
    opt_pts = opt_max if c.call_value > c.put_value else (-opt_max if c.put_heavy else 0)

    components = {
        "manager": round(manager_pts, 2),
        "catalyst": round(catalyst_pts, 2),
        "catalyst_rss": round(min(cat_max, rss_catalyst_pts), 2),
        "catalyst_sentiment": round(sentiment_pts, 2),
        "portfolio_fit": round(fit_pts, 2),
        "price_action": round(px_pts, 2),
        "option_tilt": round(opt_pts, 2),
    }
    total = sum(components.values())
    families = [k for k, v in components.items() if v >= 3]
    return SymbolScore(
        symbol=sym,
        bucket=c.bucket,
        score=round(total, 2),
        score_components=components,
        signal_families=families,
        signal_family_count=len(families),
        manager_count=c.common_manager_count,
        portfolio_weight=portfolio_weight,
        peer_avg_weight=c.peer_avg_weight or c.tier1_avg_weight,
        five_day_pct=five_day_pct,
        last_price=last_price,
        put_heavy=c.put_heavy,
        news_count=news_count,
        important_news_count=int(important_news_count or 0),
        event_types=event_types,
        event_score=round(catalyst_pts, 2),
        alpha_news_sentiment=alpha_news_sentiment,
    )
