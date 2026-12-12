"""Metrics fixtures are temporary; never publish them as observed lab results."""
import json
import tempfile
import unittest
from pathlib import Path

from tools.run_docker_experiments import compare, verify_states


class ExperimentReportingTests(unittest.TestCase):
    def test_divergence_and_pending_writes_are_rejected(self):
        states = [dict(kind=kind, revision=3, pending_operation=None, data_digest=checksum)
                  for kind, checksum in (("catalog", "books"), ("catalog", "books"), ("order", "orders"), ("order", "orders"))]
        verify_states(states, 3)
        for change in ({"revision": 2}, {"pending_operation": "unresolved"}, {"data_digest": "different"}):
            altered = [dict(state) for state in states]
            altered[1].update(change)
            with self.assertRaises(RuntimeError):
                verify_states(altered, 3)

    def test_negative_cache_benefit_is_reported_without_hiding_it(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            for mode, mean in (("cache-on", 30), ("cache-off", 20)):
                data = dict(metadata={"failure": None}, results={"info": dict(attempts=10, successful=10, mean_success_ms=mean)})
                (path / (mode + ".json")).write_text(json.dumps(data))
            result = compare(path)[0]
            self.assertAlmostEqual(result["speedup"], 2 / 3)
            self.assertEqual(result["improvement_percent"], -50)
            self.assertTrue((path / "comparison.csv").exists())

    def test_failed_samples_prevent_a_successful_comparison(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            for mode in ("cache-on", "cache-off"):
                data = dict(metadata={"failure": None}, results={"info": dict(attempts=10, successful=9, mean_success_ms=20)})
                (path / (mode + ".json")).write_text(json.dumps(data))
            with self.assertRaises(RuntimeError):
                compare(path)
            self.assertFalse((path / "comparison.csv").exists())


if __name__ == "__main__":
    unittest.main()
