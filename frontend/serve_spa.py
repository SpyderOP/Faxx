"""Local static SPA server for FAXX frontend (supports refreshing /admin, /history, /check/:id)."""

from __future__ import annotations

import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

FRONTEND_DIR = Path(__file__).resolve().parent


class SpaRequestHandler(SimpleHTTPRequestHandler):
    """Serve static assets when present, otherwise fall back to index.html for SPA routes."""

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        rel_path = parsed.path.lstrip("/")
        target = (FRONTEND_DIR / rel_path).resolve()

        # Serve index.html for root or any non-file SPA route (e.g. /admin, /history, /check/:id)
        if not rel_path or not target.is_file():
            self.path = "/index.html"
        super().do_GET()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "3000"))
    handler = partial(SpaRequestHandler, directory=str(FRONTEND_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    print(f"FAXX Frontend SPA server running at http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
