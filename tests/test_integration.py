"""Integration tests use real HTTP processes and isolated temporary databases."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def api(base, path, method="GET", body=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(base + path, data=data, method=method,
                  headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=35) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="bazar-test-")
        self.processes = {}
        self.streams = []
        self.ports = {name: free_port() for name in ("catalog", "order", "frontend")}
        self.urls = {name: f"http://127.0.0.1:{port}" for name, port in self.ports.items()}
        self.addCleanup(self.cleanup)
        for service in ("catalog", "order", "frontend"):
            self.start(service)

    def cleanup(self):
        for process in self.processes.values():
            if process.poll() is None:
                process.terminate()
        for process in self.processes.values():
            process.wait(timeout=10)
        for stream in self.streams:
            stream.close()
        self.temp.cleanup()

    def start(self, service):
        env = os.environ.copy()
        env.update(PORT=str(self.ports[service]), HOST="127.0.0.1",
                   DB_PATH=str(Path(self.temp.name) / f"{service}.sqlite3"),
                   CATALOG_URL=self.urls["catalog"], ORDER_URL=self.urls["order"])
        stream = open(Path(self.temp.name) / f"{service}.log", "a", encoding="utf-8")
        self.streams.append(stream)
        process = subprocess.Popen([sys.executable, "-m", f"services.{service}"],
                                   cwd=ROOT, env=env, stdout=stream, stderr=stream)
        self.processes[service] = process
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if process.poll() is not None:
                stream.flush()
                self.fail(Path(stream.name).read_text())
            try:
                if api(self.urls[service], "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.05)
        self.fail(f"{service} did not become healthy")

    def test_queries_purchase_and_order_log(self):
        front = self.urls["frontend"]
        status, rows = api(front, "/search/" + quote("distributed systems"))
        self.assertEqual(status, 200)
        self.assertEqual([r["id"] for r in rows], [1, 2])
        self.assertEqual(len(api(front, "/search/undergraduate%20school")[1]), 2)
        self.assertEqual(api(front, "/search/unknown")[1], [])
        self.assertEqual(api(front, "/info/999")[0], 404)
        self.assertEqual(api(front, "/info/2")[1]["quantity"], 5)
        status, result = api(front, "/purchase/2", "POST")
        self.assertEqual(status, 201)
        self.assertEqual(result["message"], "bought book RPCs for Noobs.")
        self.assertEqual(api(front, "/info/2")[1]["quantity"], 4)
        self.assertEqual(len(api(self.urls["order"], "/orders")[1]), 1)
        self.assertEqual(api(front, "/purchase/999", "POST")[0], 404)
        self.assertEqual(api(front, "/purchase/2")[0], 405)

    def test_updates_validation_and_restock(self):
        cat = self.urls["catalog"]
        status, book = api(cat, "/update/2", "POST", {"price": 42.75, "quantity_delta": 3})
        self.assertEqual(status, 200)
        self.assertEqual((book["price"], book["quantity"]), (42.75, 8))
        self.assertEqual(api(cat, "/update/2", "POST", {"quantity_delta": -9})[0], 409)
        for body in ({"price": -1}, {"price": True}, {"price": "42"},
                     {"price": 3.123}, {"quantity_delta": True},
                     {"quantity_delta": 1.5}, {}, [], {"bad": 1}):
            self.assertEqual(api(cat, "/update/2", "POST", body)[0], 400, body)
        self.assertEqual(api(cat, "/info/2")[1]["quantity"], 8)
        self.assertEqual(api(cat, "/update/999", "POST", {"price": 1})[0], 404)

    def test_concurrent_buyers_cannot_oversell(self):
        front = self.urls["frontend"]
        # There are 5 copies, but 30 different customers buy concurrently.
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(lambda _: api(front, "/purchase/2", "POST"), range(30)))
        self.assertEqual(sum(status == 201 for status, _ in results), 5)
        self.assertEqual(sum(status == 409 for status, _ in results), 25)
        self.assertEqual(api(front, "/info/2")[1]["quantity"], 0)
        self.assertEqual(len(api(self.urls["order"], "/orders")[1]), 5)
        self.assertEqual(api(front, "/purchase/2", "POST")[0], 409)
        api(self.urls["catalog"], "/update/2", "POST", {"quantity_delta": 2})
        self.assertEqual(api(front, "/purchase/2", "POST")[0], 201)

    def test_persistence_after_service_restart(self):
        self.assertEqual(api(self.urls["frontend"], "/purchase/2", "POST")[0], 201)
        for name in ("catalog", "order"):
            self.processes[name].terminate()
            self.processes[name].wait(timeout=10)
            self.start(name)
        self.assertEqual(api(self.urls["frontend"], "/info/2")[1]["quantity"], 4)
        self.assertEqual(len(api(self.urls["order"], "/orders")[1]), 1)

    def test_backend_unavailable(self):
        self.processes["catalog"].terminate()
        self.processes["catalog"].wait(timeout=10)
        self.assertEqual(api(self.urls["frontend"], "/info/2")[0], 503)
        self.assertEqual(api(self.urls["frontend"], "/purchase/2", "POST")[0], 503)
        self.assertEqual(api(self.urls["order"], "/orders")[1], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
