"""Real five-process HTTP checks, enabled only after the frontend is integrated.

Temporary independent databases and random local ports; no running store touched.
Child logs are copied to tmp/cluster-http on failure for startup diagnostics.
"""
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def api(base, path, method="GET", body=None, headers=None):
    req = Request(base + path, method=method, headers={"Content-Type": "application/json", **(headers or {})},
                  data=None if body is None else json.dumps(body).encode())
    try:
        response = urlopen(req, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response), response.headers


@unittest.skipUnless((ROOT / "services" / "read_cache.py").is_file(), "Integrate frontend branch before five-process tests")
class ClusterHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="bazar-five-http-")
        cls.processes, cls.streams = {}, []
        cls.addClassCleanup(cls.cleanup)
        nodes = ("catalog1", "catalog2", "order1", "order2", "frontend")
        sockets = []
        try:
            for _ in nodes:
                sock = socket.socket()
                sock.bind(("127.0.0.1", 0))
                sockets.append(sock)
            cls.ports = {node: sock.getsockname()[1] for node, sock in zip(nodes, sockets)}
        finally:
            for sock in sockets:
                sock.close()
        cls.urls = {node: f"http://127.0.0.1:{port}" for node, port in cls.ports.items()}
        cls.token = secrets.token_urlsafe(24)
        cls.auth = {"Authorization": "Bearer " + cls.token}
        for node in nodes:
            cls.start(node)
        deadline = time.monotonic() + 12
        last_error = None
        while time.monotonic() < deadline:
            for node, process in cls.processes.items():
                if process.poll() is not None:
                    raise RuntimeError(f"{node} exited; see tmp/cluster-http/{node}.log")
            try:
                if api(cls.urls["frontend"], "/ready")[0] == 200:
                    return
            except OSError as error:
                last_error = str(error)
            time.sleep(0.1)
        raise RuntimeError("Five-process frontend did not become ready; last error: " + str(last_error))

    @classmethod
    def start(cls, node):
        env = os.environ.copy()
        env.update(REPLICA_MODE="1", INTERNAL_TOKEN=cls.token, HOST="127.0.0.1",
                   PORT=str(cls.ports[node]), DB_PATH=str(Path(cls.temp.name) / (node + ".sqlite3")),
                   NODE_ID=node, REPLICA_ROLE="leader" if node == "catalog1" else "follower",
                   CATALOG_PEER_URL=cls.urls["catalog2"], ORDER_REPLICA_URLS=cls.urls["order1"] + "," + cls.urls["order2"],
                   CATALOG_LEADER_URL=cls.urls["catalog1"], FRONTEND_URL=cls.urls["frontend"],
                   CATALOG_URLS=cls.urls["catalog1"] + "," + cls.urls["catalog2"],
                   ORDER_URLS=cls.urls["order1"] + "," + cls.urls["order2"], CACHE_ENABLED="1")
        module = "frontend_cluster" if node == "frontend" else "catalog" if node.startswith("catalog") else "order"
        stream = (Path(cls.temp.name) / (node + ".log")).open("a", encoding="utf-8")
        cls.streams.append(stream)
        cls.processes[node] = subprocess.Popen([sys.executable, "-m", "services." + module], cwd=ROOT, env=env,
                                               stdout=stream, stderr=stream,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    @classmethod
    def stop(cls, node):
        process = cls.processes[node]
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)

    @classmethod
    def cleanup(cls):
        for node in cls.processes:
            cls.stop(node)
        for stream in cls.streams:
            stream.close()
        destination = ROOT / "tmp" / "cluster-http"
        destination.mkdir(parents=True, exist_ok=True)
        for log in Path(cls.temp.name).glob("*.log"):
            shutil.copy2(log, destination / log.name)
        cls.temp.cleanup()

    def test_cache_purchase_restock_and_four_replica_contents(self):
        front = self.urls["frontend"]
        initial = api(front, "/info/2")
        self.assertEqual(initial[0], 200)
        self.assertEqual(initial[2]["X-Cache"], "MISS")
        self.assertEqual(api(front, "/info/2")[2]["X-Cache"], "HIT")
        self.assertEqual(api(front, "/purchase/2", "POST")[0], 201)
        changed = api(front, "/info/2")
        self.assertEqual(changed[2]["X-Cache"], "MISS")
        self.assertEqual(changed[1]["quantity"], initial[1]["quantity"] - 1)
        self.assertEqual(api(front, "/update/2", "POST", {"quantity_delta": 3, "price": 42.75})[0], 200)
        restocked = api(front, "/info/2")
        self.assertEqual(restocked[2]["X-Cache"], "MISS")
        self.assertEqual(restocked[1]["price"], 42.75)
        self.assertEqual(api(self.urls["catalog1"], "/info/2")[1], api(self.urls["catalog2"], "/info/2")[1])
        self.assertEqual(api(self.urls["order1"], "/orders")[1], api(self.urls["order2"], "/orders")[1])

    def test_idempotency_key_survives_frontend_and_different_order_nodes(self):
        front = self.urls["frontend"]
        initial = api(front, "/info/5")[1]["quantity"]
        first = api(front, "/purchase/5", "POST", headers={"Idempotency-Key": "http-retry-key"})
        replay = api(front, "/purchase/5", "POST", headers={"Idempotency-Key": "http-retry-key"})
        self.assertEqual((first[0], replay[0]), (201, 201))
        self.assertEqual(first[1], replay[1])
        self.assertEqual(api(front, "/info/5")[1]["quantity"], initial - 1)

    def test_peer_unavailable_then_restart_does_not_lose_or_duplicate_sale(self):
        front = self.urls["frontend"]
        initial = api(front, "/info/6")[1]["quantity"]
        self.stop("order2")
        try:
            self.assertEqual(api(front, "/purchase/6", "POST", headers={"Idempotency-Key": "peer-restart-key"})[0], 503)
        finally:
            self.start("order2")
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            try:
                if api(self.urls["order2"], "/health")[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)
        self.assertEqual(api(front, "/purchase/6", "POST", headers={"Idempotency-Key": "peer-restart-key"})[0], 201)
        self.assertEqual(api(front, "/info/6")[1]["quantity"], initial - 1)
        self.assertEqual(api(self.urls["order1"], "/orders")[1], api(self.urls["order2"], "/orders")[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
