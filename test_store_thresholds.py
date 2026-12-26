import tempfile
from pathlib import Path
import unittest

import store


class HealthThresholdTests(unittest.TestCase):
    def test_boundaries(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.sqlite3"
            store.initialize(path)
            for latency, errors, expected in (
                (299, 1.9, "Healthy"), (300, 1.9, "Degraded"),
                (299, 2, "Degraded"), (699, 4.9, "Degraded"),
                (700, 0, "Critical"), (100, 5, "Critical"),
            ):
                with self.subTest(latency=latency, errors=errors):
                    with store.connection(path, write=True) as db:
                        db.execute(
                            "INSERT INTO samples(service,latency,errors,sampled_at) VALUES (?,?,?,?)",
                            ("jobs", latency, errors, store.now()),
                        )
                    with store.connection(path) as db:
                        jobs = next(s for s in store.dashboard(db)["services"] if s["id"] == "jobs")
                    self.assertEqual(jobs["status"], expected)
                    self.assertEqual(len(jobs["history"]), 12)
                    self.assertEqual(jobs["history"][-1]["latency"], latency)
