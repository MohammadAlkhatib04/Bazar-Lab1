"""Validate the combined frontend/backend; optional real five-process TCP suite."""
import argparse
import logging
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    patterns = ["test_services.py", "test_lab2_frontend.py", "test_lab2_benchmark.py",
                "test_replication.py", "test_publisher_identity.py", "test_cluster_frontend.py"]
    if args.http:
        patterns.append("test_cluster_http.py")
    suite = unittest.TestSuite(unittest.TestLoader().discover(str(ROOT / "tests"), pattern=p) for p in patterns)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8") as stream:
            result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    else:
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
