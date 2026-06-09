from __future__ import annotations

import math
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any

from invest.sec_edgar import SESSION, accession_no_dashes, cik_pad, fetch_json

FORM4_VERSION = "2026-06-sec-form4-v1"
OWNERSHIP_FORMS = {"3", "3/A", "4", "4/A", "5", "5/A"}
TRADE_FORMS = {"4", "4/A"}

TRANSACTION_CODE_LABELS = {
    "P": "Open-market purchase",
    "S": "Open-market sale",
    "A": "Award / grant",
    "D": "Disposition to issuer",
    "F": "Tax withholding",
    "G": "Gift",
    "M": "Option exercise",
    "C": "Derivative conversion",
    "J": "Other transaction",
}


@dataclass(frozen=True)
class OwnershipFilingMeta:
    symbol: str
    issuer_cik: str
    accession_number: str
    filing_date: str
    report_date: str
    form: str
    primary_document: str
    url: str
    document_url: str


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _children_by_local(el: ET.Element, local: str) -> list[ET.Element]:
    return [child for child in list(el) if _strip_ns(child.tag) == local]


def _child(el: ET.Element | None, local: str) -> ET.Element | None:
    if el is None:
        return None
    for child in list(el):
        if _strip_ns(child.tag) == local:
            return child
    return None


def _text(el: ET.Element | None, *path: str) -> str | None:
    node = el
    for part in path:
        node = _child(node, part)
        if node is None:
            return None
    value = node.text if node is not None else None
    if value is None:
        return None
    value = value.strip()
    return value or None


def _float(value: Any) -> float | None:
    if value is None:
        return None
    raw = str(value).strip().replace(",", "")
    if not raw:
        return None
    try:
        out = float(raw)
    except ValueError:
        return None
    return out if math.isfinite(out) else None


def _bool_text(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


@lru_cache(maxsize=1)
def sec_ticker_cik_map() -> dict[str, str]:
    """Return uppercase ticker -> padded issuer CIK from SEC public ticker metadata."""
    try:
        data = fetch_json("https://www.sec.gov/files/company_tickers_exchange.json")
        fields = list(data.get("fields") or [])
        rows = list(data.get("data") or [])
        cik_idx = fields.index("cik") if "cik" in fields else 0
        ticker_idx = fields.index("ticker") if "ticker" in fields else 2
        return {
            str(row[ticker_idx]).upper(): cik_pad(str(row[cik_idx]))
            for row in rows
            if len(row) > max(cik_idx, ticker_idx) and row[ticker_idx]
        }
    except Exception:
        data = fetch_json("https://www.sec.gov/files/company_tickers.json")
        return {
            str(row.get("ticker")).upper(): cik_pad(str(row.get("cik_str")))
            for row in data.values()
            if isinstance(row, dict) and row.get("ticker") and row.get("cik_str")
        }


def latest_ownership_filings(
    symbol: str,
    *,
    form_types: set[str] | None = None,
    since: date | None = None,
    limit: int = 4,
) -> list[OwnershipFilingMeta]:
    symbol = symbol.upper()
    cik = sec_ticker_cik_map().get(symbol)
    if not cik:
        return []
    wanted = form_types or TRADE_FORMS
    data = fetch_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
    recent = data.get("filings", {}).get("recent", {})
    forms = list(recent.get("form") or [])
    out: list[OwnershipFilingMeta] = []
    cik_int = str(int(cik))
    for i, form in enumerate(forms):
        if str(form) not in wanted:
            continue
        filing_date = str((recent.get("filingDate") or [""])[i] or "")
        if since and filing_date:
            try:
                if datetime.fromisoformat(filing_date).date() < since:
                    continue
            except ValueError:
                pass
        acc = str((recent.get("accessionNumber") or [""])[i] or "")
        if not acc:
            continue
        primary = str((recent.get("primaryDocument") or [""])[i] or "")
        report_date = str((recent.get("reportDate") or [""])[i] or "")
        acc_path = accession_no_dashes(acc)
        index_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_path}/{acc}-index.html"
        doc_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_path}/{primary}" if primary else ""
        out.append(
            OwnershipFilingMeta(
                symbol=symbol,
                issuer_cik=cik,
                accession_number=acc,
                filing_date=filing_date,
                report_date=report_date,
                form=str(form),
                primary_document=primary,
                url=index_url,
                document_url=doc_url,
            )
        )
        if len(out) >= limit:
            break
    return out


def discover_ownership_document(index_url: str) -> str | None:
    resp = SESSION.get(index_url, timeout=60)
    resp.raise_for_status()
    html = resp.text
    matches = re.findall(r'href="(/Archives/edgar/data/\d+/\d+/[^"]+)"', html, re.I)
    xml_matches = [m for m in matches if m.lower().endswith(".xml") and "/xsl" not in m.lower()]
    for path in xml_matches:
        name = path.rsplit("/", 1)[-1].lower()
        if "ownership" in name or "form4" in name or "doc4" in name or "primary" in name:
            return "https://www.sec.gov" + path
    if xml_matches:
        return "https://www.sec.gov" + xml_matches[0]
    return None


def fetch_ownership_xml(filing: OwnershipFilingMeta) -> bytes:
    urls = [filing.document_url] if filing.document_url else []
    discovered = discover_ownership_document(filing.url)
    if discovered and discovered not in urls:
        urls.append(discovered)
    last_error: Exception | None = None
    for url in urls:
        if not url:
            continue
        try:
            resp = SESSION.get(url, timeout=90)
            resp.raise_for_status()
            content = resp.content.strip()
            if b"<ownershipDocument" in content[:5000] or b"<ownershipDocument" in content:
                return content
        except Exception as exc:
            last_error = exc
    if last_error:
        raise last_error
    raise ValueError(f"No ownership XML document discovered for {filing.accession_number}")


def parse_ownership_document(xml: bytes | str, filing: OwnershipFilingMeta | None = None) -> dict[str, Any]:
    root = ET.fromstring(xml)
    issuer = _child(root, "issuer")
    symbol = _text(issuer, "issuerTradingSymbol") or (filing.symbol if filing else "") or ""
    issuer_cik = _text(issuer, "issuerCik") or (filing.issuer_cik if filing else "")
    issuer_name = _text(issuer, "issuerName") or ""
    period = _text(root, "periodOfReport") or (filing.report_date if filing else "")
    form = _text(root, "documentType") or (filing.form if filing else "")
    owners = _parse_reporting_owners(root)
    owner = owners[0] if owners else {}
    transactions = []
    for table_name, derivative in (("nonDerivativeTable", False), ("derivativeTable", True)):
        table = _child(root, table_name)
        if table is None:
            continue
        for node in _children_by_local(table, "derivativeTransaction" if derivative else "nonDerivativeTransaction"):
            tx = _parse_transaction_node(node, derivative=derivative)
            if tx is None:
                continue
            tx.update(
                {
                    "symbol": symbol.upper(),
                    "issuer_cik": cik_pad(issuer_cik) if issuer_cik else "",
                    "issuer_name": issuer_name,
                    "period_of_report": period,
                    "form": form,
                    "filing_date": filing.filing_date if filing else None,
                    "accession_number": filing.accession_number if filing else None,
                    "filing_url": filing.url if filing else None,
                    "document_url": filing.document_url if filing else None,
                    "reporting_owner": owner.get("name"),
                    "reporting_owner_cik": owner.get("cik"),
                    "owner_roles": owner.get("roles") or [],
                    "officer_title": owner.get("officer_title"),
                    "is_director": owner.get("is_director"),
                    "is_officer": owner.get("is_officer"),
                    "is_ten_percent_owner": owner.get("is_ten_percent_owner"),
                }
            )
            tx["importance_score"] = transaction_importance_score(tx)
            transactions.append(tx)
    return {
        "symbol": symbol.upper(),
        "issuer_cik": cik_pad(issuer_cik) if issuer_cik else "",
        "issuer_name": issuer_name,
        "period_of_report": period,
        "form": form,
        "owners": owners,
        "transactions": transactions,
    }


def _parse_reporting_owners(root: ET.Element) -> list[dict[str, Any]]:
    owners = []
    for node in _children_by_local(root, "reportingOwner"):
        owner_id = _child(node, "reportingOwnerId")
        rel = _child(node, "reportingOwnerRelationship")
        is_director = _bool_text(_text(rel, "isDirector"))
        is_officer = _bool_text(_text(rel, "isOfficer"))
        is_ten = _bool_text(_text(rel, "isTenPercentOwner"))
        roles = []
        if is_director:
            roles.append("Director")
        if is_officer:
            title = _text(rel, "officerTitle")
            roles.append(title or "Officer")
        if is_ten:
            roles.append("10% owner")
        owners.append(
            {
                "name": _text(owner_id, "rptOwnerName"),
                "cik": cik_pad(_text(owner_id, "rptOwnerCik") or "0"),
                "is_director": is_director,
                "is_officer": is_officer,
                "is_ten_percent_owner": is_ten,
                "officer_title": _text(rel, "officerTitle"),
                "roles": roles,
            }
        )
    return owners


def _parse_transaction_node(node: ET.Element, *, derivative: bool) -> dict[str, Any] | None:
    amounts = _child(node, "transactionAmounts")
    coding = _child(node, "transactionCoding")
    date_value = _text(node, "transactionDate", "value")
    shares = _float(_text(amounts, "transactionShares", "value"))
    price = _float(_text(amounts, "transactionPricePerShare", "value"))
    code = (_text(coding, "transactionCode") or "").upper()
    acquired_disposed = (_text(amounts, "transactionAcquiredDisposedCode", "value") or "").upper()
    if not date_value and not shares and not code:
        return None
    security_title = _text(node, "securityTitle", "value") or ""
    dollar_value = shares * price if shares is not None and price is not None else None
    direction = transaction_direction(code, acquired_disposed) if not derivative else "other"
    post_amounts = _child(node, "postTransactionAmounts")
    return {
        "transaction_date": date_value,
        "transaction_code": code,
        "transaction_label": TRANSACTION_CODE_LABELS.get(code, "Other transaction"),
        "acquired_disposed": acquired_disposed,
        "direction": direction,
        "security_title": security_title,
        "shares": shares,
        "price_per_share": price,
        "dollar_value": dollar_value,
        "shares_owned_after": _float(_text(post_amounts, "sharesOwnedFollowingTransaction", "value")),
        "ownership_nature": _text(node, "ownershipNature", "directOrIndirectOwnership", "value"),
        "derivative": derivative,
        "open_market": (not derivative) and code in {"P", "S"},
    }


def transaction_direction(code: str, acquired_disposed: str) -> str:
    if code == "P":
        return "buy"
    if code == "S":
        return "sell"
    return "other"


def transaction_importance_score(tx: dict[str, Any]) -> float:
    value = abs(float(tx.get("dollar_value") or 0.0))
    score = math.log10(value + 1.0) * 12.0
    code = str(tx.get("transaction_code") or "").upper()
    direction = tx.get("direction")
    if tx.get("open_market") and code == "P":
        score += 30
    elif tx.get("open_market") and code == "S":
        score += 18
    elif code in {"A", "M", "F"}:
        score += 4
    if tx.get("is_director"):
        score += 4
    if tx.get("is_officer"):
        score += 5
    if tx.get("is_ten_percent_owner"):
        score += 3
    if direction == "buy":
        score += 4
    return round(score, 2)


def build_insider_transactions_block(
    symbols: list[str] | set[str],
    *,
    prices: dict[str, dict[str, Any]] | None = None,
    as_of: str | None = None,
    lookback_days: int = 120,
    max_symbols: int = 60,
    filings_per_symbol: int = 4,
    max_transactions: int = 80,
) -> dict[str, Any]:
    as_of = as_of or date.today().isoformat()
    since = date.today() - timedelta(days=lookback_days)
    requested_symbols = [s.upper() for s in symbols if isinstance(s, str) and s.strip()]
    requested_symbols = sorted(dict.fromkeys(requested_symbols))[:max_symbols]
    transactions: list[dict[str, Any]] = []
    filing_rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    checked_symbols = 0
    cik_map = sec_ticker_cik_map()

    for symbol in requested_symbols:
        if symbol not in cik_map:
            continue
        checked_symbols += 1
        try:
            filings = latest_ownership_filings(
                symbol,
                form_types=TRADE_FORMS,
                since=since,
                limit=filings_per_symbol,
            )
            for filing in filings:
                time.sleep(0.1)
                try:
                    doc = parse_ownership_document(fetch_ownership_xml(filing), filing)
                except Exception as exc:
                    errors.append({"symbol": symbol, "accession_number": filing.accession_number, "error": str(exc)})
                    continue
                filing_rows.append(
                    {
                        "symbol": symbol,
                        "issuer_name": doc.get("issuer_name"),
                        "form": filing.form,
                        "filing_date": filing.filing_date,
                        "report_date": filing.report_date or doc.get("period_of_report"),
                        "accession_number": filing.accession_number,
                        "url": filing.url,
                        "transaction_count": len(doc.get("transactions") or []),
                    }
                )
                transactions.extend(doc.get("transactions") or [])
        except Exception as exc:
            errors.append({"symbol": symbol, "error": str(exc)})

    for tx in transactions:
        px = (prices or {}).get(str(tx.get("symbol") or "").upper()) or {}
        if isinstance(px, dict) and px.get("last_price") is not None:
            tx["last_price"] = px.get("last_price")
            tx["trade_vs_last_price_pct"] = _trade_vs_last_price(tx.get("price_per_share"), px.get("last_price"))

    transactions.sort(
        key=lambda tx: (
            1 if tx.get("open_market") else 0,
            1 if tx.get("direction") in {"buy", "sell"} else 0,
            float(tx.get("importance_score") or 0.0),
            str(tx.get("transaction_date") or ""),
            abs(float(tx.get("dollar_value") or 0.0)),
        ),
        reverse=True,
    )
    top_transactions = transactions[:max_transactions]
    by_symbol = _summarize_by_symbol(top_transactions)
    top_buys = [tx for tx in top_transactions if tx.get("direction") == "buy"][:15]
    top_sells = [tx for tx in top_transactions if tx.get("direction") == "sell"][:15]
    status = "ok" if checked_symbols else "partial"
    if not transactions and errors:
        status = "partial"
    return {
        "version": FORM4_VERSION,
        "status": status,
        "as_of": as_of,
        "lookback_days": lookback_days,
        "requested_symbol_count": len(requested_symbols),
        "checked_symbol_count": checked_symbols,
        "filing_count": len(filing_rows),
        "transaction_count": len(transactions),
        "open_market_transaction_count": sum(1 for tx in transactions if tx.get("open_market")),
        "summary": _summary_text(transactions, checked_symbols, len(requested_symbols)),
        "transactions": top_transactions,
        "top_buys": top_buys,
        "top_sells": top_sells,
        "by_symbol": by_symbol,
        "filings": filing_rows[:120],
        "errors": errors[:20],
        "methodology": (
            "Ranks public SEC Form 4 non-derivative transactions by notional value, transaction code, "
            "and reporting-owner role. Open-market purchases and sales receive the highest priority."
        ),
    }


def _trade_vs_last_price(price: Any, last_price: Any) -> float | None:
    price_f = _float(price)
    last_f = _float(last_price)
    if price_f is None or last_f in (None, 0):
        return None
    return round((price_f / last_f - 1.0) * 100.0, 2)


def _summarize_by_symbol(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_symbol: dict[str, dict[str, Any]] = {}
    for tx in transactions:
        symbol = str(tx.get("symbol") or "").upper()
        if not symbol:
            continue
        row = by_symbol.setdefault(
            symbol,
            {
                "symbol": symbol,
                "issuer_name": tx.get("issuer_name"),
                "buy_count": 0,
                "sell_count": 0,
                "other_count": 0,
                "buy_value": 0.0,
                "sell_value": 0.0,
                "net_buy_value": 0.0,
                "top_owner": tx.get("reporting_owner"),
                "latest_transaction_date": tx.get("transaction_date"),
                "top_importance_score": 0.0,
            },
        )
        direction = tx.get("direction")
        value = abs(float(tx.get("dollar_value") or 0.0))
        if direction == "buy":
            row["buy_count"] += 1
            row["buy_value"] += value
            row["net_buy_value"] += value
        elif direction == "sell":
            row["sell_count"] += 1
            row["sell_value"] += value
            row["net_buy_value"] -= value
        else:
            row["other_count"] += 1
        score = float(tx.get("importance_score") or 0.0)
        if score > float(row.get("top_importance_score") or 0.0):
            row["top_importance_score"] = score
            row["top_owner"] = tx.get("reporting_owner")
        if str(tx.get("transaction_date") or "") > str(row.get("latest_transaction_date") or ""):
            row["latest_transaction_date"] = tx.get("transaction_date")
    rows = list(by_symbol.values())
    for row in rows:
        row["buy_value"] = round(float(row["buy_value"]), 2)
        row["sell_value"] = round(float(row["sell_value"]), 2)
        row["net_buy_value"] = round(float(row["net_buy_value"]), 2)
    rows.sort(key=lambda row: abs(float(row.get("net_buy_value") or 0.0)), reverse=True)
    return rows


def _summary_text(transactions: list[dict[str, Any]], checked: int, requested: int) -> str:
    buys = sum(1 for tx in transactions if tx.get("direction") == "buy")
    sells = sum(1 for tx in transactions if tx.get("direction") == "sell")
    return f"Checked {checked}/{requested} SEC issuers; found {buys} buy-side and {sells} sell-side Form 4 transactions."
