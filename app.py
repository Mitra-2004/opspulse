"""Dependency-free HTTP entry point for the OpsPulse demo."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re

import store

STATIC = Path(__file__).resolve().parent
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, body, mime="application/json"):
        data = json.dumps(body).encode() if mime == "application/json" else body
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ASSETS:
            name, mime = ASSETS[self.path]
            self.respond(200, (STATIC / name).read_bytes(), mime)
        elif self.path == "/api/dashboard":
            with store.connection(self.server.db_path) as db:
                data = store.dashboard(db)
            self.respond(200, data)
        elif self.path == "/api/health":
            with store.connection(self.server.db_path) as db:
                db.execute("SELECT 1 FROM services LIMIT 1").fetchone()
            self.respond(200, {"status": "ok"})
        else:
            self.respond(404, {"error": "Route not found."})

    def do_POST(self):
        self.mutate()

    def do_PATCH(self):
        self.mutate()

    def mutate(self):
        try:
            result, status = self.apply_mutation()
        except store.Problem as error:
            self.respond(error.status, {"error": str(error)})
        except (ValueError, UnicodeError, RecursionError):
            self.respond(400, {"error": "Expected a valid JSON object."})
        else:
            self.respond(status, result)

    def apply_mutation(self):
        if self.headers.get_content_type() != "application/json":
            raise store.Problem(415, "Use Content-Type application/json.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 1 <= length <= 4096:
            raise store.Problem(400, "JSON body must be 1 to 4096 bytes.")
        payload = json.loads(self.rfile.read(length))
        if not isinstance(payload, dict):
            raise store.Problem(400, "Expected a JSON object.")
        with store.connection(self.server.db_path, write=True) as db:
            if self.command == "POST" and self.path == "/api/incidents":
                return store.create(db, payload), 201
            if self.command == "POST" and self.path == "/api/simulate":
                scenario = payload.get("scenario")
                if scenario not in ("degraded", "recovered"):
                    raise store.Problem(400, "Choose degraded or recovered.")
                store.sample(db, recover=scenario == "recovered")
                return {"simulated": True}, 200
            incident = re.fullmatch(r"/api/incidents/([1-9][0-9]{0,17})", self.path)
            if self.command == "PATCH" and incident:
                return store.transition(db, int(incident[1]), payload.get("state")), 200
            raise store.Problem(404, "Route not found.")


def create_server(db_path, host="127.0.0.1", port=8000):
    store.initialize(db_path)
    server = ThreadingHTTPServer((host, port), Handler)
    server.db_path = db_path
    return server


if __name__ == "__main__":
    default_db = Path(__file__).resolve().parent / "opspulse.sqlite3"
    with create_server(os.getenv("OPSPULSE_DB", str(default_db)),
                       os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8000"))) as server:
        print(f"OpsPulse listening at http://{server.server_address[0]}:{server.server_port}", flush=True)
        server.serve_forever()
