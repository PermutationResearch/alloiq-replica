from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RunProfile:
    kind: str
    refresh_13f: bool
    fetch_news_headlines: bool
    news_headline_limit: int
    rebuild_study_ideas: bool
    study_ideas_limit: int
    include_research_questions: bool
    rebuild_calendars: bool
    refresh_finra_flow: bool
    finra_period_days: int
    refresh_carver: bool
    refresh_portfolio_allocation: bool
    portfolio_allocation_full: bool
    refresh_quant: bool
    quant_max_tickers: int
    refresh_external_signals: bool
    external_signals_max_symbols: int
    description: str


PROFILES: dict[str, RunProfile] = {
    "premarket": RunProfile(
        kind="premarket",
        refresh_13f=False,
        fetch_news_headlines=True,
        news_headline_limit=60,
        rebuild_study_ideas=False,
        study_ideas_limit=0,
        include_research_questions=False,
        rebuild_calendars=False,
        refresh_finra_flow=True,
        finra_period_days=10,
        refresh_carver=True,
        refresh_portfolio_allocation=False,
        portfolio_allocation_full=False,
        refresh_quant=True,
        quant_max_tickers=320,
        refresh_external_signals=False,
        external_signals_max_symbols=0,
        description="Prices, news headlines, macro, FINRA flow, trade tickets, and quant; reuse cached 13F and weekly study queue.",
    ),
    "postmarket": RunProfile(
        kind="postmarket",
        refresh_13f=False,
        fetch_news_headlines=True,
        news_headline_limit=60,
        rebuild_study_ideas=False,
        study_ideas_limit=0,
        include_research_questions=False,
        rebuild_calendars=False,
        refresh_finra_flow=True,
        finra_period_days=10,
        refresh_carver=True,
        refresh_portfolio_allocation=True,
        portfolio_allocation_full=False,
        refresh_quant=True,
        quant_max_tickers=320,
        refresh_external_signals=True,
        external_signals_max_symbols=9,
        description="End-of-day prices, news headlines, FINRA flow, allocation/risk tables, quant factor refresh, and ticket state.",
    ),
    "weekly": RunProfile(
        kind="weekly",
        refresh_13f=True,
        fetch_news_headlines=True,
        news_headline_limit=80,
        rebuild_study_ideas=True,
        study_ideas_limit=25,
        include_research_questions=True,
        rebuild_calendars=True,
        refresh_finra_flow=True,
        finra_period_days=14,
        refresh_carver=True,
        refresh_portfolio_allocation=True,
        portfolio_allocation_full=True,
        refresh_quant=True,
        quant_max_tickers=320,
        refresh_external_signals=True,
        external_signals_max_symbols=20,
        description="Full 13F refresh, headline feed, thesis/falsifier study queue, model portfolios, quant block, and calendar rebuild.",
    ),
}


def run_profile(kind: str) -> RunProfile:
    return PROFILES.get(kind, PROFILES["premarket"])
