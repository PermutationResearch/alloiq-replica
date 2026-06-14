"""Small atomic file-write helpers for JSON/YAML pipeline artifacts."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import yaml


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Write a sibling temp file, fsync it, then atomically replace ``path``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        finally:
            raise


def atomic_write_json(
    path: Path,
    payload: Any,
    *,
    indent: int | None = None,
    separators: tuple[str, str] | None = None,
    allow_nan: bool = False,
) -> None:
    text = json.dumps(payload, indent=indent, separators=separators, allow_nan=allow_nan)
    if indent is not None:
        text += "\n"
    atomic_write_text(Path(path), text)


def atomic_write_yaml(path: Path, payload: Any) -> None:
    atomic_write_text(Path(path), yaml.safe_dump(payload, sort_keys=False))
