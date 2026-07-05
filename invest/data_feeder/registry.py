"""Metric registry for the quant data feeder.

The registry is intentionally small and boring: explicit YAML definitions for
important source-backed metrics, plus an auto-fill layer for existing quant
columns so the coverage report never silently ignores a metric already used by
the engine.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from invest.config import CONFIG_DIR


REGISTRY_PATH = CONFIG_DIR / "data_feeder_metrics.yaml"
NON_METRIC_KEYS = frozenset(
    {
        "Ticker",
        "Name",
        "Sector",
        "Industry",
        "Exchange",
        "Currency",
        "Replacement_For",
        "Replacement_Theme",
        "Replacement_Reason",
    }
)

_TOKEN_OVERRIDES = {
    "atr": "ATR",
    "cagr": "CAGR",
    "dbc": "DBC",
    "dma": "DMA",
    "eps": "EPS",
    "ev": "EV",
    "fcf": "FCF",
    "gld": "GLD",
    "macd": "MACD",
    "pe": "P/E",
    "ps": "P/Sales",
    "qoq": "QOQ",
    "rd": "R&D",
    "roa": "ROA",
    "roce": "ROCE",
    "roe": "ROE",
    "roic": "ROIC",
    "sg": "S&G",
    "spy": "SPY",
    "tl": "TL",
    "tlt": "TLT",
    "ttm": "TTM",
    "yoy": "YOY",
    "ytd": "YTD",
}


def human_label(key: str) -> str:
    """Convert a quant column name into a readable metric label."""
    if not key:
        return ""
    special = {
        "PE_Ratio": "P/E",
        "PS_Ratio": "P/Sales",
        "Piotroski_F-Score": "Piotroski F-Score",
        "EV_EBITDA": "EV/EBITDA",
        "EV_Sales": "EV/Sales",
        "EV_FCF": "EV/FCF",
        "FCF_to_Net_Income": "Free Cash Flow to Net Income",
        "CapEx_to_DepAmor": "CapEx / (Depr + Amor)",
        "Dividends_Plus_Buyback_to_FCF": "(Dividends + Share Buyback) / FCF",
    }
    if key in special:
        return special[key]
    words = str(key).replace("-", "_").split("_")
    out: list[str] = []
    for word in words:
        low = word.lower()
        out.append(_TOKEN_OVERRIDES.get(low, word if word.isupper() else word.capitalize()))
    return " ".join(out)


@dataclass(frozen=True)
class MetricDefinition:
    key: str
    label: str
    category: str = "uncategorized"
    source: str = "quant_result"
    aliases: tuple[str, ...] = field(default_factory=tuple)
    required: bool = False
    yfinance: Mapping[str, Any] = field(default_factory=dict)
    unit: str | None = None
    higher_is_better: bool | None = None
    description: str | None = None

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "MetricDefinition":
        key = str(row.get("key") or "").strip()
        if not key:
            raise ValueError("metric registry row is missing key")
        aliases = tuple(str(a).strip() for a in row.get("aliases") or [] if str(a).strip())
        return cls(
            key=key,
            label=str(row.get("label") or human_label(key)),
            category=str(row.get("category") or "uncategorized"),
            source=str(row.get("source") or "quant_result"),
            aliases=aliases,
            required=bool(row.get("required", False)),
            yfinance=dict(row.get("yfinance") or {}),
            unit=row.get("unit"),
            higher_is_better=row.get("higher_is_better"),
            description=row.get("description"),
        )

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "category": self.category,
            "source": self.source,
            "aliases": list(self.aliases),
            "required": self.required,
            "unit": self.unit,
            "higher_is_better": self.higher_is_better,
        }


@dataclass(frozen=True)
class MetricRegistry:
    definitions: tuple[MetricDefinition, ...]
    version: int = 1

    @property
    def by_key(self) -> dict[str, MetricDefinition]:
        return {definition.key: definition for definition in self.definitions}

    @property
    def keys(self) -> list[str]:
        return [definition.key for definition in self.definitions]

    def get(self, key: str) -> MetricDefinition | None:
        return self.by_key.get(key)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "metric_count": len(self.definitions),
            "metrics": [definition.to_public_dict() for definition in self.definitions],
        }


def _load_yaml_registry(path: Path) -> tuple[int, dict[str, MetricDefinition]]:
    if not path.exists():
        return 1, {}
    raw = yaml.safe_load(path.read_text()) or {}
    rows = raw.get("metrics") or []
    defs: dict[str, MetricDefinition] = {}
    for row in rows:
        definition = MetricDefinition.from_mapping(row)
        defs[definition.key] = definition
    return int(raw.get("version") or 1), defs


def _core_metric_defaults(metric_labels: Mapping[str, str] | None = None) -> list[MetricDefinition]:
    """Best-effort defaults from the current quant engine constants."""
    metric_keys: list[str] = []
    labels: dict[str, str] = dict(metric_labels or {})
    try:
        from invest.quant import core as qcore

        labels.update(getattr(qcore, "METRIC_NAME_MAP", {}) or {})
        for attr in ("columns", "REQUESTED_METRIC_COLUMNS", "IMPLEMENTED_METRIC_COLUMNS"):
            metric_keys.extend(str(col) for col in getattr(qcore, attr, []) or [])
        reverse = {label: key for key, label in labels.items()}
        for label in (getattr(qcore, "portfolio_ii_metric_weights", {}) or {}).keys():
            metric_keys.append(str(reverse.get(label, label)))
    except Exception:
        pass

    ordered = list(dict.fromkeys(key for key in metric_keys if key and key not in NON_METRIC_KEYS))
    return tuple(
        MetricDefinition(
            key=key,
            label=labels.get(key) or human_label(key),
            category="quant",
            source="quant_result",
        )
        for key in ordered
    )


def load_metric_registry(
    *,
    path: Path = REGISTRY_PATH,
    extra_metrics: Iterable[str] | None = None,
    metric_labels: Mapping[str, str] | None = None,
    include_core: bool = True,
) -> MetricRegistry:
    """Load explicit metrics, then auto-register existing quant columns."""
    version, defs = _load_yaml_registry(Path(path))
    labels = dict(metric_labels or {})

    if include_core:
        for definition in _core_metric_defaults(labels):
            defs.setdefault(definition.key, definition)

    for key in extra_metrics or []:
        if not key:
            continue
        key_s = str(key)
        if key_s in NON_METRIC_KEYS:
            continue
        defs.setdefault(
            key_s,
            MetricDefinition(
                key=key_s,
                label=labels.get(key_s) or human_label(key_s),
                category="quant",
                source="quant_result",
            ),
        )

    return MetricRegistry(tuple(defs.values()), version=version)
