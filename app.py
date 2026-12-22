"""Keyscope: local browser UI, real Python guessing engine, no pip packages.

Run python app.py. The server only binds to this computer's loopback address.
"""

import argparse
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
import webbrowser

from engine import CHARSETS, COMMON_PASSWORDS, Config, Update, run_search, search_size


class Session:
    """One bounded worker. Only progress snapshots are shared with the UI."""
    def __init__(self):
        self.lock = threading.Lock()
        self.lifecycle = threading.Lock()
        self.worker = None
        self.stop = threading.Event()
        self.state = self.empty_state()

    @staticmethod
    def empty_state():
        return {**asdict(Update("ready", 0, 0.0, "")), "rate": 0.0,
                "active": False, "total": "0", "budget": 0}

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def start(self, payload):
        target = payload.get("password")
        if not isinstance(target, str) or not 1 <= len(target) <= 128:
            raise ValueError("Enter a test password of 1 to 128 characters.")
        words = payload.get("custom_words", [])
        if not isinstance(words, list):
            raise ValueError("Custom words must be a list.")
        config = Config(method=payload.get("method", "brute_force"),
                        charset=payload.get("charset", next(iter(CHARSETS))),
                        max_length=payload.get("max_length", 4),
                        max_attempts=payload.get("max_attempts", 100_000),
                        max_seconds=payload.get("max_seconds", 10),
                        custom_words=tuple(words), suffix_digits=payload.get("suffix_digits", 3))
        config.validate()
        with self.lifecycle:
            if self.worker and self.worker.is_alive():
                raise RuntimeError("A simulation is already running.")
            self.stop = threading.Event()
            total = search_size(config)
            with self.lock:
                self.state = {**asdict(Update("running", 0, 0.0, "")), "rate": 0.0,
                              "active": True, "total": str(total), "budget": min(total, config.max_attempts)}
            self.worker = threading.Thread(target=self._run, args=(target, config, self.stop),
                                           daemon=True, name="keyscope-guess-worker")
            self.worker.start()
        return self.snapshot()

    def _run(self, target, config, stop):
        def publish(update):
            with self.lock:
                self.state.update(asdict(update), rate=update.rate)
        try:
            run_search(target, config, stop, publish)
        except Exception:
            with self.lock:
                self.state.update(status="error", reason="worker_error",
                                  message="The search was interrupted. Reset and check the settings.")
        finally:
            with self.lock:
                self.state["active"] = False

    def request_stop(self):
        self.stop.set()
        return self.snapshot()

    def reset(self):
        with self.lifecycle:
            self.stop.set()
            if self.worker:
                self.worker.join(timeout=0.5)
                if self.worker.is_alive():
                    raise RuntimeError("The worker is stopping. Try Reset again.")
            self.worker = None
            with self.lock:
                self.state = self.empty_state()
        return self.snapshot()


WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/styles.css": ("styles.css", "text/css; charset=utf-8"),
          "/simulator.css": ("simulator.css", "text/css; charset=utf-8"),
          "/simulator.js": ("simulator.js", "text/javascript; charset=utf-8")}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, port=8765, host="127.0.0.1"):
        super().__init__((host, port), Handler)
        self.session = Session()
        self.token = secrets.token_urlsafe(32)
        self.origin = f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Never log request bodies, passwords, guesses, or tokens.

    def _reply(self, status, body, content_type="application/json; charset=utf-8"):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if isinstance(body, dict) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _check_origin(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self._reply(403, {"error": "Open the app using its printed 127.0.0.1 address."})
            return False
        if self.headers.get("Origin", self.server.origin) != self.server.origin:
            self._reply(403, {"error": "Requests must come from this local app."})
            return False
        return True

    def _authenticated(self):
        token = self.headers.get("X-Keyscope-Token", "")
        if not secrets.compare_digest(token, self.server.token):
            self._reply(403, {"error": "Reload the local app to reconnect."})
            return False
        return True

    def do_GET(self):
        if not self._check_origin():
            return
        route = self.path.split("?", 1)[0]
        if route in ASSETS:
            filename, content_type = ASSETS[route]
            self._reply(200, (WEB / filename).read_bytes(), content_type)
        elif route == "/api/bootstrap":
            self._reply(200, {"token": self.server.token, "alphabets": CHARSETS, "dictionary": COMMON_PASSWORDS})
        elif route == "/api/state" and self._authenticated():
            self._reply(200, self.server.session.snapshot())
        elif route != "/api/state":
            self._reply(404, {"error": "Not found."})

    def do_POST(self):
        if not self._check_origin() or not self._authenticated():
            return
        if self.headers.get("Content-Type", "").split(";", 1)[0] != "application/json":
            self._reply(415, {"error": "Expected JSON."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 131_072:
                raise ValueError("Request size is outside the allowed limit.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/start":
                state = self.server.session.start(payload)
            elif self.path == "/api/stop":
                state = self.server.session.request_stop()
            elif self.path == "/api/reset":
                state = self.server.session.reset()
            else:
                self._reply(404, {"error": "Not found."})
                return
            self._reply(200, state)
        except (ValueError, TypeError, AttributeError, UnicodeError) as error:
            self._reply(400, {"error": str(error) if isinstance(error, ValueError) else "Invalid settings."})
        except RuntimeError as error:
            self._reply(409, {"error": str(error)})


def main():
    parser = argparse.ArgumentParser(description="Keyscope local password learning lab")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1",
                        help="Use 0.0.0.0 inside Docker; published ports remain loopback-only in Compose.")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        server = LocalServer(args.port, args.host)
    except OSError:
        if args.host != "127.0.0.1":
            raise  # Docker requires the configured port to match its published port.
        server = LocalServer(0)  # An occupied port should not block starting the app.
    print(f"Keyscope is ready: {server.origin}", flush=True)
    print("Keep this terminal open. Press Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        webbrowser.open(server.origin)
    try:
        server.serve_forever(poll_interval=0.1)
    except KeyboardInterrupt:
        pass
    finally:
        server.session.reset()
        server.server_close()


if __name__ == "__main__":
    main()
