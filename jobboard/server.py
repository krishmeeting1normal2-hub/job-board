"""Show the board on this computer: python -m jobboard serve  ->  http://localhost:8000"""
from __future__ import annotations

import functools
import http.server
import webbrowser
from pathlib import Path


class _Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        if self.path.startswith("/data/"):
            self.send_header("Cache-Control", "no-store")   # always show the latest collection
        super().end_headers()

    def log_message(self, fmt, *args):  # keep the console quiet
        pass


def serve(site_dir: Path, port: int = 8000) -> None:
    handler = functools.partial(_Handler, directory=str(site_dir))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        url = f"http://localhost:{port}"
        print(f"Job board running at {url}  (press Ctrl+C to stop)")
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("Stopped.")
