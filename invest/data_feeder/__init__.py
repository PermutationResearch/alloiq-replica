"""Auditable metric feeder primitives for quant snapshots.

This package borrows the useful part of the old Excel web feeder pattern:
a metric registry, a value cache, source adapters, and coverage diagnostics.
"""
from __future__ import annotations

from invest.data_feeder.builder import (
    DATA_FEEDER_LATEST_PATH,
    DATA_FEEDER_PUBLIC_PATH,
    build_data_feeder_snapshot,
    write_data_feeder_snapshot,
)
from invest.data_feeder.registry import MetricDefinition, MetricRegistry, load_metric_registry

__all__ = [
    "DATA_FEEDER_LATEST_PATH",
    "DATA_FEEDER_PUBLIC_PATH",
    "MetricDefinition",
    "MetricRegistry",
    "build_data_feeder_snapshot",
    "load_metric_registry",
    "write_data_feeder_snapshot",
]
