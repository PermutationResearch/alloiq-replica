"""Fetch Rob Carver's published reports from raw.githubusercontent.com.

Mirrors the polite-request + graceful-fallback style used by
``invest/finra_flow.py``: a custom User-Agent, short timeout, throttle
between requests, and a bare ``except`` that degrades to the last cached
copy on disk so the pipeline never hard-fails on a transient network error.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from invest.config import DATA_DIR

CARVER_RAW_BASE = "https://raw.githubusercontent.com/robcarver17/reports/master"
CARVER_API_BASE = "https://api.github.com/repos/robcarver17/reports"
CARVER_REPORTS_URL = "https://github.com/robcarver17/reports/tree/master"
CARVER_ENGINE_URL = "https://github.com/pst-group/pysystemtrade"

CARVER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; ThelmaFinance/1.0; +https://github.com/thelma-finance)"
    )
}

# Report file name -> internal key used throughout the carver module.
CARVER_FILES: dict[str, str] = {
    "Risk_report": "risk_report",
    "Strategy_report": "strategy_report",
    "Instrument_list": "instrument_list",
}

CACHE_DIR = DATA_DIR / "carver"
REQUEST_GAP_SECONDS = 0.15
REQUEST_TIMEOUT_SECONDS = 25


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cache_path(file_name: str) -> Path:
    return CACHE_DIR / f"{file_name}.txt"


def _read_cached(file_name: str) -> str | None:
    path = _cache_path(file_name)
    try:
        if path.exists():
            return path.read_text()
    except Exception:
        return None
    return None


def _write_cached(file_name: str, text: str) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _cache_path(file_name).write_text(text)
    except Exception:
        pass


def _fetch_one(file_name: str) -> tuple[str | None, str]:
    """Return (text, source) where source is 'live', 'cache', or 'missing'."""
    url = f"{CARVER_RAW_BASE}/{file_name}"
    try:
        resp = requests.get(url, headers=CARVER_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
        resp.raise_for_status()
        text = resp.text
        if text and text.strip():
            _write_cached(file_name, text)
            return text, "live"
    except Exception:
        pass
    cached = _read_cached(file_name)
    if cached is not None:
        return cached, "cache"
    return None, "missing"


def _fetch_latest_commit(file_name: str) -> dict[str, str] | None:
    """Return GitHub commit metadata for the latest commit touching a report file."""
    try:
        resp = requests.get(
            f"{CARVER_API_BASE}/commits",
            params={"path": file_name, "per_page": 1},
            headers=CARVER_HEADERS,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        rows = resp.json()
        if not isinstance(rows, list) or not rows:
            return None
        row = rows[0]
        sha = str(row.get("sha") or "")
        commit = row.get("commit") or {}
        committer = commit.get("committer") or {}
        date = str(committer.get("date") or "")
        if not sha:
            return None
        return {
            "sha": sha,
            "short_sha": sha[:7],
            "date": date,
            "html_url": str(row.get("html_url") or f"https://github.com/robcarver17/reports/commit/{sha}"),
            "tree_url": f"https://github.com/robcarver17/reports/tree/{sha}",
            "blob_url": f"https://github.com/robcarver17/reports/blob/{sha}/{file_name}",
            "raw_url": f"https://raw.githubusercontent.com/robcarver17/reports/{sha}/{file_name}",
        }
    except Exception:
        return None


def fetch_carver_reports() -> dict[str, object]:
    """Fetch the Carver report files, returning text plus fetch metadata.

    Output shape::

        {
            "risk_report": str | None,
            "strategy_report": str | None,
            "instrument_list": str | None,
            "sources": {"risk_report": "live" | "cache" | "missing", ...},
            "fetched_at": iso8601,
            "ok": bool,         # at least the risk report is available
            "live": bool,       # at least one file came from the network
        }
    """
    out: dict[str, object] = {
        "sources": {},
        "fetched_at": _now_iso(),
    }
    sources: dict[str, str] = {}
    commits: dict[str, dict[str, str]] = {}
    live_any = False
    for idx, (file_name, key) in enumerate(CARVER_FILES.items()):
        if idx > 0:
            time.sleep(REQUEST_GAP_SECONDS)
        text, source = _fetch_one(file_name)
        out[key] = text
        sources[key] = source
        commit = _fetch_latest_commit(file_name)
        if commit:
            commits[key] = commit
        if source == "live":
            live_any = True
    out["sources"] = sources
    out["commits"] = commits
    out["live"] = live_any
    out["ok"] = bool(out.get("risk_report"))
    return out
