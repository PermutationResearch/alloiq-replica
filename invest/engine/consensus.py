from __future__ import annotations

from dataclasses import dataclass, field

from invest.config import bucket_for


@dataclass
class ManagerHolding:
    manager_key: str
    manager_name: str
    manager_tier: str
    symbol: str | None
    issuer: str
    fund_weight: float
    long_value: float
    put_value: float
    call_value: float
    rank: int
    filing_url: str
    filing_date: str
    report_date: str


@dataclass
class SymbolConsensus:
    symbol: str
    issuers: list[str] = field(default_factory=list)
    bucket: str = "unmapped"
    common_manager_count: int = 0
    common_managers: list[str] = field(default_factory=list)
    common_value: float = 0.0
    put_manager_count: int = 0
    put_managers: list[str] = field(default_factory=list)
    put_value: float = 0.0
    call_manager_count: int = 0
    call_managers: list[str] = field(default_factory=list)
    call_value: float = 0.0
    tier1_avg_weight: float = 0.0
    tier1_manager_count: int = 0
    peer_avg_weight: float = 0.0
    consensus_score: float = 0.0

    @property
    def put_heavy(self) -> bool:
        if self.common_value <= 0:
            return self.put_value > 0
        return (self.put_value / self.common_value) >= 0.15


def build_consensus(holdings: list[ManagerHolding], tier1_keys: set[str]) -> dict[str, SymbolConsensus]:
    by_symbol: dict[str, SymbolConsensus] = {}
    manager_weight: dict[tuple[str, str], float] = {}
    manager_names: dict[tuple[str, str], str] = {}
    seen_puts: set[tuple[str, str]] = set()
    seen_calls: set[tuple[str, str]] = set()

    for h in holdings:
        if not h.symbol:
            continue
        sym = h.symbol.upper()
        ms = (h.manager_key, sym)
        row = by_symbol.setdefault(sym, SymbolConsensus(symbol=sym, bucket=bucket_for(sym, h.issuer)))
        if h.issuer and h.issuer not in row.issuers:
            row.issuers.append(h.issuer)
        manager_names[ms] = h.manager_name
        if h.long_value > 0:
            row.common_value += h.long_value * 1000.0
            manager_weight[ms] = manager_weight.get(ms, 0.0) + h.fund_weight
        if h.put_value > 0 and ms not in seen_puts:
            seen_puts.add(ms)
            row.put_value += h.put_value * 1000.0
            if h.manager_name not in row.put_managers:
                row.put_managers.append(h.manager_name)
                row.put_manager_count += 1
        if h.call_value > 0 and ms not in seen_calls:
            seen_calls.add(ms)
            row.call_value += h.call_value * 1000.0
            if h.manager_name not in row.call_managers:
                row.call_managers.append(h.manager_name)
                row.call_manager_count += 1

    weights_by_symbol: dict[str, list[float]] = {}
    tier1_by_symbol: dict[str, list[float]] = {}
    for (mgr_key, sym), wt in manager_weight.items():
        weights_by_symbol.setdefault(sym, []).append(wt)
        if mgr_key in tier1_keys:
            tier1_by_symbol.setdefault(sym, []).append(wt)

    for sym, row in by_symbol.items():
        row.common_managers = [manager_names[(mk, sym)] for (mk, s), _ in manager_weight.items() if s == sym]
        row.common_manager_count = len(weights_by_symbol.get(sym, []))
        focus = weights_by_symbol.get(sym, [])
        if focus:
            row.peer_avg_weight = sum(focus) / len(focus)
        tier1 = tier1_by_symbol.get(sym, [])
        if tier1:
            row.tier1_avg_weight = sum(tier1) / len(tier1)
            row.tier1_manager_count = len(tier1)
        row.consensus_score = row.common_manager_count * 10 + (row.tier1_avg_weight * 100)
        if row.put_heavy:
            row.consensus_score -= row.put_manager_count * 8
        if row.call_value > row.put_value:
            row.consensus_score += 4
    return by_symbol
