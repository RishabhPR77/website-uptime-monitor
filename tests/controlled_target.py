"""Loopback-only HTTP fixture for live worker and browser tests."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    status = 200

    def do_GET(self):
        self.send_response(self.status if self.path == "/health" else 404)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"fixture healthy" if self.status == 200 else b"fixture unavailable")

    def do_POST(self):
        modes = {"/healthy": 200, "/unhealthy": 500}
        if self.path not in modes:
            self.send_error(404)
            return
        Handler.status = modes[self.path]
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
