from __future__ import annotations

import os
import warnings
from pathlib import Path

from invest.config import ROOT

_ENV_LOADED = False


def silence_urllib3_libressl_warning() -> None:
    """urllib3 v2 warns on macOS system Python (LibreSSL); urllib3<2 avoids it."""
    warnings.filterwarnings(
        "ignore",
        message=r"urllib3 v2 only supports OpenSSL.*",
        category=Warning,
    )
    try:
        from urllib3.exceptions import NotOpenSSLWarning
    except ImportError:
        return
    warnings.filterwarnings("ignore", category=NotOpenSSLWarning)


def silence_shutdown_resource_tracker_warning() -> None:
    """Hide noisy semaphore cleanup warnings emitted by interrupted dependencies."""
    warnings.filterwarnings(
        "ignore",
        category=UserWarning,
        message=r"resource_tracker: There appear to be \d+ leaked semaphore objects to clean up at shutdown",
        module=r"multiprocessing\.resource_tracker",
    )


def configure_yfinance_cache() -> None:
    """Pin yfinance's SQLite caches to a repo-local writable directory."""
    cache_dir = Path(os.environ.get("YFINANCE_CACHE_DIR", ROOT / ".cache" / "xdg" / "py-yfinance"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("YFINANCE_CACHE_DIR", str(cache_dir))
    try:
        import yfinance.cache as yf_cache
    except Exception:
        return
    try:
        yf_cache.set_cache_location(str(cache_dir))
    except Exception:
        return


def configure_runtime_environment() -> None:
    """Use repo-local writable caches before heavy plotting/network imports."""
    cache_root = ROOT / ".cache"
    paths = {
        "MPLCONFIGDIR": cache_root / "matplotlib",
        "XDG_CACHE_HOME": cache_root / "xdg",
        "PYTHONPYCACHEPREFIX": cache_root / "pycache",
    }
    for key, path in paths.items():
        os.environ.setdefault(key, str(path))
        Path(os.environ[key]).mkdir(parents=True, exist_ok=True)
    silence_urllib3_libressl_warning()
    silence_shutdown_resource_tracker_warning()
    configure_yfinance_cache()


def load_env() -> None:
    """Load ROOT/.env into os.environ (does not override existing vars)."""
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    _ENV_LOADED = True
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value
