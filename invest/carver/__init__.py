"""Robert Carver positions + market-read integration.

Pulls Rob Carver's automatically published diagnostic reports
(https://github.com/robcarver17/reports) and turns his live futures
positioning into a market read for the long-only equity book, plus the
pysystemtrade volatility-targeted / forecast / buffered sizing logic used
for the Add/Trim cockpit.
"""

from __future__ import annotations

from .fetch import fetch_carver_reports
from .market_read import build_carver_block

__all__ = ["fetch_carver_reports", "build_carver_block"]
