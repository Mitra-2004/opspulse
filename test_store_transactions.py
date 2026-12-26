import tempfile
from pathlib import Path
import unittest

import store


class TransactionTests(unittest.TestCase):
    def test_rollback_removes_incident_and_timeline(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.sqlite3"
            store.initialize(path)
            with store.connection(path) as db:
                before = store.dashboard(db)
            with self.assertRaises(RuntimeError):
                with store.connection(path, write=True) as db:
                    store.create(db, {"service": "jobs", "title": "Rollback test", "severity": "SEV-2"})
                    raise RuntimeError("Abort transaction")
            store.initialize(path)
            with store.connection(path) as db:
                self.assertEqual(store.dashboard(db), before)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM incident_events").fetchone()[0], 1)
