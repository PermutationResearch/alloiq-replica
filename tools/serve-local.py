#!/usr/bin/env python3
"""Serve Thelma Finance with clean URL routing."""

from __future__ import annotations

import argparse
import http.server
import socketserver
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "public"

ROUTES = {
    "/": "index.html",
    "/portfolio": "dashboard.html",
    "/ai-thesis-core": "ai-thesis-core.html",
    "/trade-os": "dashboard.html",
    "/dashboard": "dashboard.html",
    "/fr/dashboard": "dashboard.html",
    "/fr/trade-os": "dashboard.html",
    "/model-targets": "dashboard.html",
    "/risk-model": "dashboard.html",
    "/symbol": "symbol.html",
}


class ThreadingTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        self._no_cache = False
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def _route_clean_url(self) -> None:
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path in ROUTES:
            self.path = "/" + ROUTES[path]
            self._no_cache = True
        elif path.startswith("/symbol/"):
            self.path = "/symbol.html"
            self._no_cache = True
        elif path.endswith("/") and path[:-1] in ROUTES:
            self.path = "/" + ROUTES[path[:-1]]
            self._no_cache = True
        else:
            self._no_cache = path.endswith(".html")

    def do_GET(self) -> None:
        self._route_clean_url()
        return super().do_GET()

    def do_HEAD(self) -> None:
        self._route_clean_url()
        return super().do_HEAD()

    def end_headers(self) -> None:
        if self._no_cache:
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
        super().end_headers()


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve Thelma Finance")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument(
        "--view",
        choices=("portfolio", "trade-os", "dashboard", "home", "ai-core"),
        default="portfolio",
        help="Initial page to open when the server starts.",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Serve only; do not open the app in a browser.",
    )
    args = parser.parse_args()
    with ThreadingTCPServer(("", args.port), Handler) as httpd:
        base = f"http://127.0.0.1:{args.port}"
        initial_path = {
            "portfolio": "/portfolio",
            "trade-os": "/trade-os",
            "dashboard": "/trade-os",
            "home": "/",
            "ai-core": "/ai-thesis-core",
        }[args.view]
        initial_url = f"{base}{initial_path}"
        print(f"Serving {ROOT}")
        print(f"  Home:       {base}/")
        print(f"  Portfolio:  {base}/portfolio")
        print(f"  AI Core:    {base}/ai-thesis-core")
        print(f"  Trade OS:   {base}/trade-os")
        print(f"  Targets:    {base}/model-targets")
        print(f"  Risk Model: {base}/risk-model")
        print(f"  Symbol:     {base}/symbol/AMZN")
        print(f"  Trade Feed: {base}/trade-os#moves")
        print(f"  Insiders:   {base}/trade-os#insiders")
        print(f"Opening: {initial_url}")
        print("Use the localhost URL above, not file:///.../public/dashboard.html")
        if not args.no_open:
            threading.Timer(0.4, lambda: webbrowser.open(initial_url)).start()
        httpd.serve_forever()


if __name__ == "__main__":
    main()
