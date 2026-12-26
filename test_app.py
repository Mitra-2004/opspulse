"""HTTP integration tests exercising an isolated, file-backed database."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import create_server


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db_path = Path(self.folder.name) / "test.sqlite3"
        self.start_server()
        self.addCleanup(self.stop_server)

    def start_server(self):
        self.server = create_server(self.db_path, port=0)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": .02})
        self.thread.start()

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path, method="GET", payload=None):
        request = Request(
            self.base + path, method=method,
            data=None if payload is None else json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            body = response.read()
            if response.headers.get_content_type() == "application/json":
                body = json.loads(body)
            return response.status, body

    def dashboard(self):
        status, body = self.request("/api/dashboard")
        self.assertEqual(status, 200)
        return body

    def test_dashboard_and_assets(self):
        self.assertEqual(self.request("/api/health"), (200, {"status": "ok"}))
        self.assertIn(b"Simulated telemetry", self.request("/")[1])
        for path in ("/app.css", "/app.js"):
            self.assertEqual(self.request(path)[0], 200)
        data = self.dashboard()
        self.assertTrue(data["simulated"])
        self.assertEqual(len(data["services"]), 4)
        self.assertTrue(all(len(service["history"]) == 12 for service in data["services"]))

    def test_simulation_recovers_and_degrades_job_runner(self):
        for scenario, expected in [("recovered", "Healthy"), ("degraded", "Degraded")]:
            self.assertEqual(self.request("/api/simulate", "POST", {"scenario": scenario})[0], 200)
            jobs = next(service for service in self.dashboard()["services"] if service["id"] == "jobs")
            self.assertEqual(jobs["status"], expected)

    def test_incident_workflow_and_restart_persistence(self):
        status, incident = self.request(
            "/api/incidents", "POST", {"service": "jobs", "severity": "SEV-2", "title": "Queue delay"}
        )
        self.assertEqual(status, 201)
        path = f"/api/incidents/{incident['id']}"
        self.assertEqual(self.request(path, "PATCH", {"state": "Resolved"})[0], 409)
        for state in ("Investigating", "Resolved"):
            self.assertEqual(self.request(path, "PATCH", {"state": state})[0], 200)
        self.assertEqual(self.request(path, "PATCH", {"state": "Open"})[0], 409)
        self.request("/api/simulate", "POST", {"scenario": "recovered"})
        before = self.dashboard()
        self.stop_server()
        self.start_server()
        self.assertEqual(self.dashboard(), before)
        item = next(item for item in before["incidents"] if item["id"] == incident["id"])
        self.assertEqual([event["state"] for event in item["events"]], ["Open", "Investigating", "Resolved"])

    def test_validation(self):
        invalid = [
            [], {"service": "missing", "title": "Queue delay", "severity": "SEV-2"},
            {"service": "jobs", "title": "  ", "severity": "SEV-2"},
            {"service": "jobs", "title": "Queue delay", "severity": "urgent"},
        ]
        for payload in invalid:
            self.assertEqual(self.request("/api/incidents", "POST", payload)[0], 400)
        self.assertEqual(self.request("/api/simulate", "POST", {"scenario": "unknown"})[0], 400)
        self.assertEqual(self.request("/api/incidents/999", "PATCH", {"state": "Resolved"})[0], 404)
        self.assertEqual(self.request("/missing")[0], 404)


if __name__ == "__main__":
    unittest.main()
