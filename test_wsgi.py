import io
import json
import unittest
from unittest.mock import patch

import main


class WsgiTests(unittest.TestCase):
    def request(self, method, path, raw=b"", content_type="application/json"):
        result = {}
        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path,
                   "CONTENT_TYPE": content_type, "CONTENT_LENGTH": str(len(raw)),
                   "wsgi.input": io.BytesIO(raw)}
        result["body"] = b"".join(main.app(environ, start))
        return result

    def test_assets_and_head(self):
        with patch("main.BlobDatabase", side_effect=AssertionError("No storage expected")):
            get = self.request("GET", "/")
            head = self.request("HEAD", "/")
            self.assertEqual(get["status"], 200)
            self.assertEqual(head["status"], 200)
            self.assertEqual(head["body"], b"")
            self.assertEqual(head["headers"]["Content-Length"], str(len(get["body"])))

    def test_reject_malformed_requests_before_storage(self):
        with patch("main.BlobDatabase", side_effect=AssertionError("No storage expected")):
            for raw, mime, status in [(b"[]", "application/json", 400),
                                       (b"{", "application/json", 400),
                                       (b"{}", "text/plain", 415),
                                       (b"x" * 4097, "application/json", 400)]:
                with self.subTest(status=status, raw=raw[:8]):
                    response = self.request("POST", "/api/incidents", raw, mime)
                    self.assertEqual(response["status"], status)
                    self.assertIn("error", json.loads(response["body"]))
