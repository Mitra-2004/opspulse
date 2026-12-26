"""Vercel WSGI adapter with private, conditional SQLite snapshot storage."""
from http import HTTPStatus
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from app import ASSETS, STATIC
import store

BLOB_PATH = "opspulse.sqlite3"
MAX_DB_BYTES = 1_048_576


class StorageUnavailable(Exception):
    pass


class BlobDatabase:
    def __init__(self):
        self.token = os.getenv("BLOB_READ_WRITE_TOKEN", "")
        match = re.fullmatch(r"vercel_blob_rw_([A-Za-z0-9]+)_.+", self.token)
        if not match:
            raise StorageUnavailable
        self.store_id = match[1]

    def load(self, path):
        url = f"https://{self.store_id}.private.blob.vercel-storage.com/{BLOB_PATH}?cache=0"
        request = Request(url, headers={"Authorization": f"Bearer {self.token}"})
        try:
            with urlopen(request, timeout=8) as result:
                etag = result.headers.get("ETag")
                data = result.read(MAX_DB_BYTES + 1)
        except HTTPError as error:
            if error.code != 404:
                raise
            store.initialize(path)
            return None
        if not etag or len(data) > MAX_DB_BYTES:
            raise StorageUnavailable
        path.write_bytes(data)
        return etag

    def save(self, path, etag):
        data = path.read_bytes()
        if len(data) > MAX_DB_BYTES:
            raise store.Problem(507, "The demo database has reached its storage limit.")
        headers = {
            "Authorization": f"Bearer {self.token}",
            "x-api-version": "13",
            "x-vercel-blob-store-id": self.store_id,
            "x-vercel-blob-access": "private",
            "x-add-random-suffix": "0",
            "x-allow-overwrite": "1" if etag else "0",
            "x-api-blob-request-id": uuid4().hex,
            "x-api-blob-request-attempt": "0",
            "x-content-length": str(len(data)),
            "x-content-type": "application/octet-stream",
        }
        if etag:
            headers["x-if-match"] = etag
        request = Request(f"https://vercel.com/api/blob/?pathname={BLOB_PATH}",
                          data=data, headers=headers, method="PUT")
        try:
            with urlopen(request, timeout=8):
                return
        except HTTPError as error:
            detail = error.read(4096).decode(errors="replace").lower()
            if error.code in (409, 412) or "precondition_failed" in detail or (
                not etag and "already exists" in detail
            ):
                raise store.Problem(409, "Demo state changed. Refresh and try again.") from None
            raise


def dispatch(environ):
    method, path = environ["REQUEST_METHOD"], environ["PATH_INFO"]
    if method in ("GET", "HEAD") and path in ASSETS:
        name, mime = ASSETS[path]
        return 200, mime, (STATIC / name).read_bytes()

    incident = re.fullmatch(r"/api/incidents/([1-9][0-9]{0,17})", path)
    if method == "GET" and path in ("/api/health", "/api/dashboard"):
        payload = None
    elif (method == "POST" and path in ("/api/incidents", "/api/simulate")) or (
        method == "PATCH" and incident
    ):
        if environ.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
            raise store.Problem(415, "Use Content-Type application/json.")
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if not 1 <= length <= 4096:
            raise store.Problem(400, "JSON body must be 1 to 4096 bytes.")
        payload = json.loads(environ["wsgi.input"].read(length))
        if not isinstance(payload, dict):
            raise store.Problem(400, "Expected a JSON object.")
    else:
        raise store.Problem(404, "Route not found.")

    storage = BlobDatabase()
    with TemporaryDirectory() as folder:
        db_path = Path(folder) / BLOB_PATH
        version = storage.load(db_path)
        with store.connection(db_path, write=payload is not None) as db:
            status = 200
            if path == "/api/health":
                db.execute("SELECT 1 FROM services LIMIT 1").fetchone()
                body = {"status": "ok"}
            elif path == "/api/dashboard":
                body = store.dashboard(db)
            elif path == "/api/simulate":
                scenario = payload.get("scenario")
                if scenario not in ("degraded", "recovered"):
                    raise store.Problem(400, "Choose degraded or recovered.")
                store.sample(db, recover=scenario == "recovered")
                body = {"simulated": True}
            elif incident:
                body = store.transition(db, int(incident[1]), payload.get("state"))
            else:
                body, status = store.create(db, payload), 201
        if payload is not None or version is None:
            storage.save(db_path, version)
    return status, "application/json", json.dumps(body).encode()


def app(environ, start_response):
    try:
        status, mime, data = dispatch(environ)
    except (ValueError, RecursionError):
        status, mime, data = 400, "application/json", b'{"error":"Expected a valid JSON object."}'
    except store.Problem as error:
        status, mime, data = error.status, "application/json", json.dumps({"error": str(error)}).encode()
    except (OSError, StorageUnavailable):
        status, mime, data = 503, "application/json", b'{"error":"Demo storage is temporarily unavailable."}'
    start_response(f"{status} {HTTPStatus(status).phrase}", [
        ("Content-Type", mime + "; charset=utf-8"),
        ("Content-Length", str(len(data))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'"),
    ])
    return [b"" if environ["REQUEST_METHOD"] == "HEAD" else data]
