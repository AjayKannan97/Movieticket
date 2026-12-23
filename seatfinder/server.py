"""Local HTTP server: the page, static files, the streaming search, the bookmarklet."""
import json
import os
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .cinemark import Client
from .search import MAX_GROUP, BadInput, parse_params, run_search

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8"}
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def bookmarklet_source(n: int) -> str:
    """runs.js + bookmarklet.js wrapped in one function with N baked in."""
    parts = []
    for name in ("runs.js", "bookmarklet.js"):
        with open(os.path.join(STATIC, name), encoding="utf-8") as f:
            parts.append(f.read())
    return "(function(){var N=%d;\n%s\n})();" % (n, "\n".join(parts))


def make_handler(client):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SeatFinder"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, status, ctype, body: bytes):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _text(self, status, msg):
            self._send(status, "text/plain; charset=utf-8", msg.encode())

        def _host_ok(self) -> bool:
            # Only answer requests addressed to this machine (blocks DNS-rebinding pages).
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].lower()
            return host in LOCAL_HOSTS

        def _origin_ok(self) -> bool:
            # Browsers add Origin to cross-site requests; refuse any that is not this app.
            origin = self.headers.get("Origin")
            if not origin:
                return True
            port = self.server.server_address[1]
            return origin.lower() in ["http://%s:%d" % (h, port) for h in LOCAL_HOSTS]

        def do_GET(self):
            if not self._host_ok() or not self._origin_ok():
                return self._text(403, "Forbidden")
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
            if url.path == "/":
                return self._static("index.html")
            if url.path.startswith("/static/"):
                return self._static(url.path[len("/static/"):])
            if url.path == "/bookmarklet.js":
                return self._bookmarklet(q)
            if url.path == "/api/search":
                return self._search(q)
            self._text(404, "Not found")

        def _static(self, name):
            ext = os.path.splitext(name)[1]
            if "/" in name or "\\" in name or ".." in name or ext not in TYPES:
                return self._text(404, "Not found")
            try:
                with open(os.path.join(STATIC, name), "rb") as f:
                    body = f.read()
            except OSError:
                return self._text(404, "Not found")
            self._send(200, TYPES[ext], body)

        def _bookmarklet(self, q):
            try:
                n = int(q.get("n", ""))
            except ValueError:
                return self._text(400, "n must be a whole number")
            if not 1 <= n <= MAX_GROUP:
                return self._text(400, "n out of range")
            self._send(200, TYPES[".js"], bookmarklet_source(n).encode())

        def _search(self, q):
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()  # HTTP/1.0: body ends when the connection closes

            def emit(event):
                self.wfile.write((json.dumps(event) + "\n").encode())
                self.wfile.flush()

            try:
                try:
                    params = parse_params(q, date.today())
                except BadInput as e:
                    return emit({"type": "error", "message": str(e)})
                for event in run_search(params, client, datetime.now(timezone.utc)):
                    emit(event)
            except (BrokenPipeError, ConnectionResetError):
                pass  # page was closed mid-search
            except Exception as e:  # never leave the page hanging without an answer
                try:
                    emit({"type": "error", "message": "Unexpected error: %s" % e.__class__.__name__})
                except OSError:
                    pass

    return Handler


def make_server(port: int = 8765, client=None, cache_dir: str = ".cache"):
    client = client or Client(cache_dir=cache_dir)
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(client))
