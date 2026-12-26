import tempfile
from pathlib import Path
import unittest

import store


class IncidentValidationTests(unittest.TestCase):
    def test_title_limits_and_rejected_transition(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.sqlite3"
            store.initialize(path)
            with store.connection(path, write=True) as db:
                for title in ("ab", "a" * 101, "   "):
                    with self.assertRaises(store.Problem) as caught:
                        store.create(db, {"service": "jobs", "title": title, "severity": "SEV-1"})
                    self.assertEqual(caught.exception.status, 400)
                incident = store.create(db, {"service": "jobs", "title": "  abc  ", "severity": "SEV-1"})
                store.create(db, {"service": "jobs", "title": "a" * 100, "severity": "SEV-3"})
                with self.assertRaises(store.Problem) as caught:
                    store.transition(db, incident["id"], "Resolved")
                self.assertEqual(caught.exception.status, 409)
                item = next(i for i in store.dashboard(db)["incidents"] if i["id"] == incident["id"])
                self.assertEqual(item["title"], "abc")
                self.assertEqual([e["state"] for e in item["events"]], ["Open"])
