from __future__ import annotations

import mimetypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_CANDIDATES = (
    ROOT / "public",
    Path.cwd() / "public",
    Path(__file__).resolve().parent / "public",
)

ROUTES = {
    "/": "index.html",
    "/portfolio": "dashboard.html",
    "/dashboard": "dashboard.html",
    "/model-targets": "dashboard.html",
    "/risk-model": "dashboard.html",
    "/ai-thesis-core": "ai-thesis-core.html",
    "/symbol": "symbol.html",
}


def _public_root() -> Path:
    for candidate in PUBLIC_CANDIDATES:
        if candidate.exists():
            return candidate.resolve()
    return (ROOT / "public").resolve()


def _resolve_path(path: str) -> Path | None:
    public = _public_root()
    clean_path = path.split("?", 1)[0].split("#", 1)[0] or "/"
    if clean_path.startswith("/symbol/"):
        return public / "symbol.html"
    if clean_path in ROUTES:
        return public / ROUTES[clean_path]
    candidate = (public / clean_path.lstrip("/")).resolve()
    try:
        candidate.relative_to(public)
    except ValueError:
        return None
    if candidate.is_dir():
        candidate = candidate / "index.html"
    if not candidate.exists() and "." not in clean_path.rsplit("/", 1)[-1]:
        return public / "dashboard.html"
    return candidate


def _headers(path: Path) -> list[tuple[bytes, bytes]]:
    content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    headers = [(b"content-type", content_type.encode())]
    if path.suffix in {".html", ".json"}:
        headers.append((b"cache-control", b"no-cache, no-store, must-revalidate"))
    return headers


async def app(scope, receive, send):
    if scope.get("type") != "http":
        await send({"type": "http.response.start", "status": 404, "headers": []})
        await send({"type": "http.response.body", "body": b""})
        return

    path = _resolve_path(scope.get("path") or "/")
    if path is None or not path.exists() or not path.is_file():
        await send(
            {
                "type": "http.response.start",
                "status": 404,
                "headers": [(b"content-type", b"text/plain; charset=utf-8")],
            }
        )
        await send({"type": "http.response.body", "body": b"Not found"})
        return

    await send({"type": "http.response.start", "status": 200, "headers": _headers(path)})
    await send({"type": "http.response.body", "body": path.read_bytes()})
