from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any

import requests

USER_AGENT = "ThelmaFinance contact@example.com"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"})

NS = {"ns": "http://www.sec.gov/edgar/document/thirteenf/informationtable"}


@dataclass
class Holding:
    issuer: str
    cusip: str
    value: float  # thousands USD
    shares: float
    put_call: str | None


@dataclass
class FilingMeta:
    cik: str
    accession_number: str
    filing_date: str
    report_date: str
    url: str
    info_table_url: str


def _tag(local: str) -> str:
    return f"{{{NS['ns']}}}{local}"


def cik_pad(cik: str) -> str:
    return str(int(cik)).zfill(10)


def accession_no_dashes(acc: str) -> str:
    return acc.replace("-", "")


def fetch_json(url: str) -> dict[str, Any]:
    resp = SESSION.get(url, timeout=60)
    resp.raise_for_status()
    return resp.json()


def latest_13f(cik: str) -> FilingMeta | None:
    url = f"https://data.sec.gov/submissions/CIK{cik_pad(cik)}.json"
    data = fetch_json(url)
    recent = data["filings"]["recent"]
    for i, form in enumerate(recent["form"]):
        if form not in ("13F-HR", "13F-HR/A"):
            continue
        acc = recent["accessionNumber"][i]
        filing_date = recent["filingDate"][i]
        report_date = recent["reportDate"][i]
        cik_int = str(int(cik))
        acc_path = accession_no_dashes(acc)
        index_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_path}/{acc}-index.htm"
        info_url = discover_info_table(index_url)
        if not info_url:
            continue
        return FilingMeta(
            cik=cik_int,
            accession_number=acc,
            filing_date=filing_date,
            report_date=report_date,
            url=index_url,
            info_table_url=info_url,
        )
    return None


def discover_info_table(index_url: str) -> str | None:
    resp = SESSION.get(index_url, timeout=60)
    resp.raise_for_status()
    html = resp.text
    candidates: list[str] = []
    for match in re.findall(r'href="(/Archives/edgar/data/\d+/\d+/[^"]+\.xml)"', html, re.I):
        if "primary_doc" in match.lower():
            continue
        if "/xsl" in match.lower():
            continue
        candidates.append(match)
    # prefer filenames that look like 13F info tables
    for path in candidates:
        name = path.lower()
        if "info" in name or "13f" in name or name.endswith("xml.xml"):
            return "https://www.sec.gov" + path
    if candidates:
        return "https://www.sec.gov" + candidates[0]
    return None


def parse_info_table(url: str) -> list[Holding]:
    resp = SESSION.get(url, timeout=120)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)
    rows: list[Holding] = []
    for table in root.findall(_tag("infoTable")):
        issuer = (table.findtext(_tag("nameOfIssuer")) or "").strip()
        cusip = (table.findtext(_tag("cusip")) or "").strip()
        value_raw = table.findtext(_tag("value")) or "0"
        put_call = (table.findtext(_tag("putCall")) or "").strip() or None
        shares_el = table.find(_tag("shrsOrPrnAmt"))
        shares = 0.0
        if shares_el is not None:
            shares = float(shares_el.findtext(_tag("sshPrnamt")) or 0)
        rows.append(
            Holding(
                issuer=issuer,
                cusip=cusip,
                value=float(value_raw),
                shares=shares,
                put_call=put_call,
            )
        )
    return rows


def aggregate_holdings(rows: list[Holding], long_only: bool = True) -> list[dict]:
    """Aggregate long equity by issuer+cusip."""
    by_key: dict[tuple[str, str], dict] = {}
    for row in rows:
        if long_only and row.put_call:
            continue
        key = (row.issuer.upper(), row.cusip)
        entry = by_key.setdefault(
            key,
            {"issuer": row.issuer, "cusip": row.cusip, "value": 0.0, "shares": 0.0},
        )
        entry["value"] += row.value
        entry["shares"] += row.shares
    total = sum(v["value"] for v in by_key.values()) or 1.0
    out = []
    for entry in by_key.values():
        entry["fund_weight"] = entry["value"] / total
        out.append(entry)
    out.sort(key=lambda r: r["fund_weight"], reverse=True)
    for i, row in enumerate(out, start=1):
        row["rank"] = i
    return out


def option_exposure_by_cusip(rows: list[Holding]) -> dict[str, dict[str, float]]:
    """Sum put/call value ($ thousands) once per CUSIP."""
    out: dict[str, dict[str, float]] = {}
    for row in rows:
        if not row.put_call:
            continue
        bucket = out.setdefault(row.cusip, {"put": 0.0, "call": 0.0})
        side = row.put_call.lower()
        if side == "put":
            bucket["put"] += row.value
        else:
            bucket["call"] += row.value
    return out
