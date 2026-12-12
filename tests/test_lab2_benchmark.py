"""Check measurement failure accounting; fixture times are not lab results."""
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from tools.benchmark_lab2 import export, main, measure


class BenchmarkTests(unittest.TestCase):
    def test_failed_samples_do_not_lower_successful_latency_mean(self):
        rows = [dict(label="fixture", phase="info", sample=i, status=status,
                     cache="MISS", latency_ms=latency)
                for i, (status, latency) in enumerate(((200, 20), (200, 40), (503, 1), (0, 2)))]
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            summary = export(rows, output, "fixture", {"test_fixture": True})
            self.assertEqual(summary["info"]["mean_success_ms"], 30)
            self.assertEqual(summary["info"]["successful"], 2)
            self.assertEqual(summary["info"]["statuses"], {"200": 2, "503": 1, "0": 1})
            with (output / "fixture.csv").open(newline="", encoding="utf-8") as handle:
                self.assertEqual(len(list(csv.DictReader(handle))), 4)
            self.assertTrue(json.loads((output / "fixture.json").read_text())["metadata"]["test_fixture"])
            self.assertIn("<svg", (output / "fixture.svg").read_text())

    def test_http_error_status_and_payload_are_retained(self):
        error = HTTPError("http://test", 409, "Conflict", {}, io.BytesIO(b'{"error":"stock"}'))
        with patch("tools.benchmark_lab2.urlopen", side_effect=error):
            result, data = measure("http://test", "/purchase/2", "POST")
        self.assertEqual((result["status"], data["error"]), (409, "stock"))

    def test_network_failure_is_counted_and_never_retried(self):
        with patch("tools.benchmark_lab2.urlopen", side_effect=URLError("offline")) as transport:
            result, _ = measure("http://test", "/purchase/2", "POST")
        self.assertEqual(result["status"], 0)
        self.assertEqual(transport.call_count, 1)

    def test_cli_rejects_stale_cache_after_purchase_and_keeps_evidence(self):
        def response(status=200, cache="HIT", quantity=5):
            return {"status": status, "cache": cache, "latency_ms": 1}, {"quantity": quantity}
        # Two warmups, stock check, two measured reads, purchase, stale info.
        replies = [response(), response(), response(), response(), response(),
                   response(201, ""), response()]
        with tempfile.TemporaryDirectory() as temp:
            argv = ["benchmark", "--label", "cache-on", "--samples", "1",
                    "--buy-count", "1", "--output", temp]
            with patch("sys.argv", argv), patch("tools.benchmark_lab2.measure", side_effect=replies), redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "Post-purchase"):
                    main()
            data = json.loads((Path(temp) / "cache-on.json").read_text())
            self.assertIn("Post-purchase", data["metadata"]["failure"])
            self.assertEqual(data["results"]["first-info-after-purchase"]["cache"], {"HIT": 1})


if __name__ == "__main__":
    unittest.main()
