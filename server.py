
"""Run FreshTrack with Python 3.12. No packages or build step required."""
import argparse
import hmac
import json
import os
import secrets
import sqlite3
import threading
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from inventory import Inventory, Problem, WASTE_REASONS

ROOT = Path(__file__).resolve().parent
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/styles.css": ("styles.css", "text/css")}


class Sessions:
    """Small, process-local demo sessions. Domain data lives separately in SQLite."""
    def __init__(self, passwords):
        self.passwords = passwords
        self.active = {}
        self.lock = threading.Lock()

    def login(self, role, password):
        if (not isinstance(role, str) or role not in self.passwords or not isinstance(password, str)
                or not hmac.compare_digest(self.passwords[role].encode(), password.encode())):
            raise Problem("Check the selected role and password.", 401)
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.active = {k: v for k, v in self.active.items() if v[1] > monotonic()}
            self.active[token] = (role, monotonic() + 8 * 3600)
        return token

    def role(self, token):
        with self.lock:
            item = self.active.get(token)
            if item and item[1] > monotonic():
                return item[0]
            self.active.pop(token, None)
        return None

    def logout(self, token):
        with self.lock:
            self.active.pop(token, None)


class Handler(BaseHTTPRequestHandler):
    server_version = "FreshTrack/1.0"

    def token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        value = cookie.get("ft_session")
        return value.value if value else ""

    def send_body(self, data, content_type, status=200, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def json(self, obj, status=200, headers=None):
        self.send_body(json.dumps(obj, allow_nan=False).encode(), "application/json", status, headers)

    def do_GET(self):
        path = urlsplit(self.path).path
        store = self.server.inventory
        try:
            if path in ASSETS:
                filename, mime = ASSETS[path]
                self.send_body((ROOT / "static" / filename).read_bytes(), mime)
            elif path == "/health":
                with store.db() as con:
                    con.execute("SELECT 1 FROM stations LIMIT 1").fetchone()
                self.json({"status": "ok", "source": "simulated"})
            elif path == "/api/dashboard":
                self.json({**store.dashboard(), "role": self.server.sessions.role(self.token()),
                           "source": "simulated", "waste_reasons": WASTE_REASONS})
            elif path == "/api/waste.csv":
                self.send_body(store.waste_csv().encode(), "text/csv",
                               headers={"Content-Disposition": 'attachment; filename="freshtrack-waste.csv"'})
            else:
                self.json({"error": "Page or endpoint was not found."}, 404)
        except sqlite3.Error:
            self.json({"error": "Database unavailable. Retry in a moment."}, 503)

    def read_json(self):
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            raise Problem("Use the application from its own browser address.", 403)
        if self.headers.get_content_type() != "application/json":
            raise Problem("Use application/json.", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= 8192:
                raise Problem("Send a JSON object no larger than 8 KiB.", 413)
            data = json.loads(self.rfile.read(size).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Problem("The request needs a valid JSON object.") from None
        if not isinstance(data, dict):
            raise Problem("The request needs a JSON object.")
        return data

    def do_POST(self):
        try:
            path = urlsplit(self.path).path
            data = self.read_json()
            sessions = self.server.sessions
            if path == "/api/session":
                token = sessions.login(data.get("role"), data.get("password"))
                sessions.logout(self.token())
                self.json({"role": data["role"]}, headers={"Set-Cookie": f"ft_session={token}; Path=/; HttpOnly; SameSite=Strict"})
                return
            if path == "/api/logout":
                sessions.logout(self.token())
                self.json({"signed_out": True}, headers={"Set-Cookie": "ft_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
                return
            if path not in ("/api/readings", "/api/settings", "/api/entries", "/api/decisions"):
                raise Problem("Endpoint was not found.", 404)
            role = sessions.role(self.token())
            if not role:
                raise Problem("Sign in before making changes.", 401)
            if path in ("/api/settings", "/api/decisions") and role != "manager":
                raise Problem("A manager must make this change.", 403)
            store = self.server.inventory
            if path == "/api/readings":
                result = store.record_reading(data)
            elif path == "/api/entries":
                result = store.log(data, role)
            elif path == "/api/settings":
                result = store.settings(data)
            else:
                result = store.decide(data, role)
            self.json(result)
        except Problem as exc:
            self.json({"error": str(exc)}, exc.status)
        except sqlite3.Error:
            self.json({"error": "Database unavailable. Retry in a moment."}, 503)


def make_server(host, port, db_path, *, passwords=None):
    inventory = Inventory(db_path)
    server = ThreadingHTTPServer((host, port), Handler)
    server.inventory = inventory
    server.sessions = Sessions(passwords or {
        "staff": os.environ.get("FRESHTRACK_STAFF_PASSWORD") or "staff-demo",
        "manager": os.environ.get("FRESHTRACK_MANAGER_PASSWORD") or "manager-demo",
    })
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FreshTrack five-station inventory prototype")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default=str(ROOT / "data" / "freshtrack.sqlite3"))
    args = parser.parse_args()
    with make_server(args.host, args.port, args.db) as service:
        print(f"FreshTrack listening on {args.host}:{service.server_port} | Simulated sensor data", flush=True)
        try:
            service.serve_forever()
        except KeyboardInterrupt:
            pass
