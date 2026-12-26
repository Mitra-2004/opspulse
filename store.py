"""SQLite persistence for the service simulator and incident log."""
from contextlib import contextmanager
from datetime import datetime, timezone
import random
import sqlite3

SERVICES = [
    ("gateway", "API Gateway", "Traffic routing", 92, 0.2),
    ("identity", "Identity", "Authentication", 135, 0.3),
    ("jobs", "Job Runner", "Background processing", 410, 2.7),
    ("storage", "Data Store", "Persistence", 74, 0.1),
]
NEXT = {"Open": "Investigating", "Investigating": "Resolved"}


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connection(path, write=False):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    finally:
        db.close()


def initialize(path):
    with connection(path, write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS services (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS samples (
            id INTEGER PRIMARY KEY, service TEXT NOT NULL REFERENCES services(id),
            latency INTEGER NOT NULL, errors REAL NOT NULL, sampled_at TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS sample_service ON samples(service, id)")
        db.execute("""CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY, service TEXT NOT NULL REFERENCES services(id),
            title TEXT NOT NULL, severity TEXT NOT NULL, state TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS incident_events (
            id INTEGER PRIMARY KEY, incident_id INTEGER NOT NULL REFERENCES incidents(id),
            state TEXT NOT NULL, recorded_at TEXT NOT NULL
        )""")
        if not db.execute("SELECT 1 FROM services LIMIT 1").fetchone():
            db.executemany("INSERT INTO services VALUES (?, ?, ?)", [row[:3] for row in SERVICES])
            for _ in range(12):
                sample(db)
            create(db, {"service": "jobs", "title": "Elevated job processing latency", "severity": "SEV-2"})


def sample(db, recover=False):
    for service, _, _, latency, errors in SERVICES:
        if service == "jobs" and recover:
            latency, errors = 140, 0.4
        db.execute(
            "INSERT INTO samples(service, latency, errors, sampled_at) VALUES (?, ?, ?, ?)",
            (service, latency + random.randint(-15, 15), round(errors + random.random() * .3, 1), now()),
        )


def dashboard(db):
    services = []
    for row in db.execute("SELECT * FROM services ORDER BY rowid"):
        history = [dict(point) for point in db.execute(
            "SELECT latency, errors, sampled_at FROM samples WHERE service = ? ORDER BY id DESC LIMIT 12",
            (row["id"],),
        )][::-1]
        latest = history[-1]
        latency, errors = latest["latency"], latest["errors"]
        status = "Critical" if latency >= 700 or errors >= 5 else (
            "Degraded" if latency >= 300 or errors >= 2 else "Healthy"
        )
        services.append(dict(row) | latest | {"history": history, "status": status})
    incidents = []
    for row in db.execute("""SELECT incidents.*, services.name AS service_name
                             FROM incidents JOIN services ON services.id = incidents.service
                             ORDER BY incidents.id DESC"""):
        events = [dict(event) for event in db.execute(
            "SELECT state, recorded_at FROM incident_events WHERE incident_id = ? ORDER BY id", (row["id"],)
        )]
        incidents.append(dict(row) | {"events": events})
    return {"simulated": True, "services": services, "incidents": incidents}


def create(db, payload):
    title = payload.get("title")
    severity = payload.get("severity")
    service = payload.get("service")
    if not isinstance(title, str) or not 3 <= len(title.strip()) <= 100:
        raise Problem(400, "Enter a title of 3 to 100 characters.")
    if severity not in ("SEV-1", "SEV-2", "SEV-3"):
        raise Problem(400, "Select a valid severity.")
    if not isinstance(service, str) or not db.execute(
        "SELECT 1 FROM services WHERE id = ?", (service,)
    ).fetchone():
        raise Problem(400, "Select a valid service.")
    timestamp = now()
    incident_id = db.execute(
        "INSERT INTO incidents(service, title, severity, state, created_at) VALUES (?, ?, ?, 'Open', ?)",
        (service, title.strip(), severity, timestamp),
    ).lastrowid
    db.execute("INSERT INTO incident_events VALUES (NULL, ?, 'Open', ?)", (incident_id, timestamp))
    return {"id": incident_id, "state": "Open"}


def transition(db, incident_id, state):
    row = db.execute("SELECT state FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if row is None:
        raise Problem(404, "Incident does not exist.")
    if not isinstance(state, str) or NEXT.get(row["state"]) != state:
        raise Problem(409, "Allowed sequence is Open → Investigating → Resolved.")
    db.execute("UPDATE incidents SET state = ? WHERE id = ?", (state, incident_id))
    db.execute("INSERT INTO incident_events VALUES (NULL, ?, ?, ?)", (incident_id, state, now()))
    return {"id": incident_id, "state": state}
