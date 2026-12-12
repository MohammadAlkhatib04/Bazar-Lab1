"""Run focused frontend/benchmark checks plus Lab 1 route regressions."""
import argparse
import logging
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", action="store_true", help="Also run three-process TCP integration tests")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    loader = unittest.TestLoader()
    patterns = ["test_services.py", "test_lab2_frontend.py", "test_lab2_benchmark.py"]
    if args.network:
        patterns.append("test_integration.py")
    suite = unittest.TestSuite(loader.discover(str(ROOT / "tests"), pattern=p) for p in patterns)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8") as stream:
            result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    else:
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
