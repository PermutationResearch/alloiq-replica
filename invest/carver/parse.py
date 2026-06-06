"""Parsers for Rob Carver's plain-text report files.

The reports are section-delimited fixed-format text. Each parser is
defensive: malformed or missing sections yield empty results rather than
raising, so a partial report still produces a usable block.
"""

from __future__ import annotations

import re

_SCI_FLOAT = re.compile(r"^-?\d+(?:\.\d+)?[eE][+-]?\d+$")
_FLOAT = re.compile(r"^-?\d+(?:\.\d+)?$")


def _is_float_token(tok: str) -> bool:
    return bool(_SCI_FLOAT.match(tok) or _FLOAT.match(tok))


def _to_float(tok: str) -> float | None:
    try:
        return float(tok)
    except (TypeError, ValueError):
        return None


def _section_lines(text: str, header: str) -> list[str]:
    """Return the non-empty data lines for a ``===`` banner section.

    The header text is sandwiched between banner lines and followed by a
    blank line before the data, e.g.::

        ===================
        Risk by asset class
        ===================

        Ags 1.6
        ...
        dtype: float64

    Leading banner/blank lines are skipped; capture stops at the next
    banner, a blank gap after data, a ``dtype:`` marker, or a footer.
    """
    lines = text.splitlines()
    out: list[str] = []
    capturing = False
    for raw in lines:
        line = raw.strip()
        if not capturing:
            if line == header:
                capturing = True
            continue
        if line and set(line) <= {"="}:
            if out:
                break
            continue
        if not line:
            if out:
                break
            continue
        if line.startswith("dtype:") or line.startswith("Sum of") or line.startswith("Net sum"):
            break
        out.append(line)
    return out


def _parse_keyed_floats(text: str, header: str) -> dict[str, float]:
    """Parse a section of ``Label value`` rows into a dict."""
    result: dict[str, float] = {}
    for line in _section_lines(text, header):
        parts = line.split()
        if len(parts) < 2:
            continue
        val = _to_float(parts[-1])
        if val is None:
            continue
        label = " ".join(parts[:-1])
        result[label] = val
    return result


def parse_risk_report(text: str | None) -> dict[str, object]:
    """Parse Carver's ``Risk_report`` text into structured fields."""
    if not text:
        return {}
    out: dict[str, object] = {}

    m = re.search(r"Risk report produced on\s+([\d/]+\s+[\d:]+)", text)
    if m:
        out["produced_at"] = m.group(1).strip()

    m = re.search(r"Total risk across all strategies, annualised percentage\s+([\d.]+)", text)
    if m:
        out["total_risk_pct"] = _to_float(m.group(1))

    m = re.search(r"Percentage of capital used for margin\s+([\d.]+)", text)
    if m:
        out["margin_pct"] = _to_float(m.group(1))

    m = re.search(r"Net sum of annualised risk % capital\s+(-?[\d.]+)", text)
    if m:
        out["net_risk_pct"] = _to_float(m.group(1))
    m = re.search(r"Sum of abs\(annualised risk % capital\)\s+(-?[\d.]+)", text)
    if m:
        out["gross_risk_pct"] = _to_float(m.group(1))

    out["risk_by_asset_class"] = _parse_keyed_floats(text, "Risk by asset class")
    # Two beta sections exist; we want the full-portfolio loadings.
    out["beta_loadings"] = _parse_keyed_floats(
        text, "Beta loadings of full portfolio positions on asset class"
    )

    out["instruments"] = _parse_instrument_risk(text)
    return out


def _parse_instrument_risk(text: str) -> list[dict[str, object]]:
    """Parse the ``Instrument risk`` table (signed positions + risk)."""
    lines = text.splitlines()
    header_cols: list[str] | None = None
    rows: list[dict[str, object]] = []
    in_table = False
    saw_banner = False
    for raw in lines:
        line = raw.strip()
        if line == "Instrument risk":
            saw_banner = True
            continue
        if not saw_banner:
            continue
        if header_cols is None:
            # First content line after the banner is the column header.
            if not line or set(line) <= {"="}:
                continue
            header_cols = line.split()
            in_table = True
            continue
        if not line:
            if rows:
                break
            continue
        if line.startswith("Sum of") or line.startswith("Net sum") or set(line) <= {"*"}:
            break
        parts = line.split()
        if len(parts) < 2:
            continue
        code = parts[0]
        values = parts[1:]
        if not all(_is_float_token(t) for t in values):
            continue
        record: dict[str, object] = {"code": code}
        for col, tok in zip(header_cols, values):
            record[col] = _to_float(tok)
        rows.append(
            {
                "code": code,
                "position": record.get("position"),
                "annual_risk_perc_capital": record.get("annual_risk_perc_capital"),
                "exposure_held_perc_capital": record.get("exposure_held_perc_capital"),
                "annual_perc_stdev": record.get("annual_perc_stdev"),
            }
        )
        _ = in_table
    return rows


def parse_strategy_report(text: str | None) -> dict[str, dict[str, float]]:
    """Parse the ``Optimal positions`` table from the ``Strategy_report``.

    Returns ``{code: {optimised_position, previous_position, optimum_weight,
    optimised_weight}}`` for change detection.
    """
    if not text:
        return {}
    lines = text.splitlines()
    header_cols: list[str] | None = None
    saw_banner = False
    out: dict[str, dict[str, float]] = {}
    for raw in lines:
        line = raw.strip()
        if line == "Optimal positions":
            saw_banner = True
            continue
        if not saw_banner:
            continue
        if header_cols is None:
            if not line or set(line) <= {"="}:
                continue
            header_cols = line.split()
            continue
        if not line or set(line) <= {"="} or set(line) <= {"*"}:
            if out:
                break
            continue
        parts = line.split()
        # Rows look like: <strategy> <code> <bool> <bool> <14 numeric cols...>
        if len(parts) < len(header_cols) + 2:
            continue
        code = parts[1]
        rest = parts[2:]
        mapped: dict[str, float] = {}
        for col, tok in zip(header_cols, rest):
            val = _to_float(tok)
            if val is not None:
                mapped[col] = val
        out[code] = {
            "optimised_position": mapped.get("optimised_position", 0.0),
            "previous_position": mapped.get("previous_position", 0.0),
            "optimum_weight": mapped.get("optimum_weight", 0.0),
            "optimised_weight": mapped.get("optimised_weight", 0.0),
        }
    return out


def parse_instrument_list(text: str | None) -> dict[str, dict[str, str]]:
    """Parse the ``Instrument_list`` into ``{code: {description, asset_class,
    region, currency}}``."""
    if not text:
        return {}
    out: dict[str, dict[str, str]] = {}
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        code = parts[0]
        if code in {"Description", "Columns"} or set(code) <= {"=", "*"}:
            continue
        # Pointsize is the first scientific-notation / float token after code.
        pt_idx: int | None = None
        for i in range(1, len(parts)):
            if _SCI_FLOAT.match(parts[i]):
                pt_idx = i
                break
        if pt_idx is None:
            for i in range(1, len(parts)):
                if _is_float_token(parts[i]):
                    pt_idx = i
                    break
        if pt_idx is None or pt_idx + 2 >= len(parts):
            continue
        description = " ".join(parts[1:pt_idx]).strip()
        currency = parts[pt_idx + 1]
        asset_class = parts[pt_idx + 2]
        region = parts[pt_idx + 6] if pt_idx + 6 < len(parts) else ""
        out[code] = {
            "description": description or code,
            "asset_class": asset_class,
            "region": region,
            "currency": currency,
        }
    return out
