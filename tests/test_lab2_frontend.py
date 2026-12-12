"""Frontend contract tests, including the stale in-flight fill race.

Replica HTTP is simulated; these do NOT prove backend replication or Docker.
"""
import os
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from services.frontend import create_app
from services.read_cache import ReadCache, WriteBusy
from services.routing import RoundRobin

TOKEN = "test-only-internal-token"
AUTH = {"Authorization": "Bearer " + TOKEN}
ENV = {"CATALOG_URLS": "http://catalog1:5001,http://catalog2:5001",
       "ORDER_URLS": "http://order1:5002,http://order2:5002",
       "CACHE_ENABLED": "1", "INTERNAL_TOKEN": TOKEN}


class FrontendTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, ENV):
            self.app = create_app()

    def call(self, path, method="GET", body=None, auth=False):
        with self.app.test_client() as client:
            return client.open(path, method=method, json=body,
                               headers=AUTH if auth else {})

    def barrier(self, action, op="write-1"):
        return self.call("/internal/cache/" + action, "POST",
                         {"operation_id": op}, True)

    def test_info_and_search_hits_and_independent_replica_pools(self):
        with patch("services.frontend.http_json", return_value=({"quantity": 5}, 200)) as backend:
            for path in ("/info/2", "/search/distributed%20systems"):
                self.assertEqual(self.call(path).headers["X-Cache"], "MISS")
                self.assertEqual(self.call(path).headers["X-Cache"], "HIT")
            self.assertEqual([c.args[0] for c in backend.call_args_list],
                             ["http://catalog1:5001", "http://catalog2:5001"])
            backend.reset_mock()
            for _ in range(4):
                self.assertEqual(self.call("/purchase/2", "POST").status_code, 200)
            self.assertEqual([c.args[0] for c in backend.call_args_list],
                             ["http://order1:5002", "http://order2:5002"] * 2)
            self.assertTrue(all(c.args[2] == "POST" for c in backend.call_args_list))

    def test_backend_push_invalidates_info_and_search_before_mutation(self):
        state = {"quantity": 5}
        with patch("services.frontend.http_json", side_effect=lambda *args: (dict(state), 200)):
            self.call("/info/2")
            self.call("/search/topic")
            self.assertEqual(self.barrier("begin").status_code, 200)
            for path in ("/info/2", "/search/topic"):
                blocked = self.call(path)
                self.assertEqual(blocked.status_code, 503)
                self.assertEqual(blocked.headers["X-Cache"], "BLOCKED")
            # Simulate a backend write replicated to both nodes before end.
            state["quantity"] = 4
            self.assertEqual(self.barrier("end", "wrong-id").status_code, 409)
            self.assertEqual(self.barrier("end").status_code, 200)
            for path in ("/info/2", "/search/topic"):
                response = self.call(path)
                self.assertEqual(response.headers["X-Cache"], "MISS")
                self.assertEqual(response.json["quantity"], 4)
                self.assertEqual(self.call(path).headers["X-Cache"], "HIT")

    def test_failed_write_stays_closed_and_callbacks_are_idempotent(self):
        self.assertEqual(self.barrier("begin").status_code, 200)
        self.assertEqual(self.barrier("begin").status_code, 200)
        self.assertEqual(self.barrier("begin", "different").status_code, 409)
        self.assertEqual(self.call("/info/2").status_code, 503)
        self.assertEqual(self.barrier("end").status_code, 200)
        self.assertEqual(self.barrier("end").status_code, 200)
        self.assertEqual(self.barrier("begin").status_code, 409)

    def test_authentication_and_callback_validation(self):
        self.assertEqual(self.call("/internal/cache/begin", "POST", {"operation_id": "x"}).status_code, 401)
        for body in ({}, [], {"operation_id": 1}, {"operation_id": " "}, {"operation_id": "x" * 129}):
            self.assertEqual(self.call("/internal/cache/begin", "POST", body, True).status_code, 400)
        with self.app.test_client() as client:
            response = client.post("/internal/cache/begin", data="bad", content_type="application/json", headers=AUTH)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(client.get("/internal/cache/stats").status_code, 401)
            self.assertEqual(client.get("/internal/cache/stats", headers={"Authorization": "Bearer wrong"}).status_code, 401)
        self.assertEqual(self.call("/internal/cache/stats", auth=True).json["entries"], 0)

    def test_errors_are_not_cached_and_mutations_are_not_retried(self):
        for status in (404, 409, 500, 503):
            with self.subTest(status=status), patch("services.frontend.http_json", return_value=({"error": "upstream"}, status)) as backend:
                for _ in range(2):
                    self.assertEqual(self.call("/info/999").status_code, status)
                self.assertEqual(backend.call_count, 2)
                backend.reset_mock()
                self.assertEqual(self.call("/purchase/2", "POST").status_code, status)
                self.assertEqual(backend.call_count, 1)

    def test_idempotency_key_is_forwarded_without_retry(self):
        with patch("services.frontend.http_json", return_value=({"error": "unknown"}, 503)) as backend:
            with self.app.test_client() as client:
                response = client.post("/purchase/2", headers={"Idempotency-Key": "client-sale-key"})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(backend.call_count, 1)
                self.assertEqual(backend.call_args.kwargs["headers"], {"Idempotency-Key": "client-sale-key"})
                response = client.post("/purchase/2", headers={"Idempotency-Key": " "})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(backend.call_count, 1)

    def test_restock_body_forwarding(self):
        with patch("services.frontend.http_json", return_value=({"quantity": 10}, 200)) as backend:
            response = self.call("/update/2", "POST", {"quantity_delta": 5})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(backend.call_args.args,
                             ("http://catalog1:5001", "/update/2", "POST", {"quantity_delta": 5}))
            self.assertEqual(self.call("/update/2", "POST", []).status_code, 400)

    def test_sale_and_restock_follow_backend_callback_contract(self):
        # Model the agreed backend callbacks, not an implementation of replication.
        # The state becomes visible only after end; real backend tests remain Mosab's.
        state = {"quantity": 5, "price": 20}

        def backend(base, path, method="GET", body=None):
            if method == "GET":
                return dict(state), 200
            op = "sale" if path.startswith("/purchase/") else "restock"
            self.assertEqual(self.barrier("begin", op).status_code, 200)
            self.assertEqual(self.call("/info/2").status_code, 503)
            state["quantity"] += -1 if op == "sale" else body["quantity_delta"]
            if body and "price" in body:
                state["price"] = body["price"]
            self.assertEqual(self.barrier("end", op).status_code, 200)
            return dict(state), 201 if op == "sale" else 200

        with patch("services.frontend.http_json", side_effect=backend):
            self.call("/info/2")
            self.assertEqual(self.call("/info/2").headers["X-Cache"], "HIT")
            self.assertEqual(self.call("/purchase/2", "POST").status_code, 201)
            after_sale = self.call("/info/2")
            self.assertEqual((after_sale.headers["X-Cache"], after_sale.json["quantity"]), ("MISS", 4))
            self.call("/update/2", "POST", {"quantity_delta": 3, "price": 42.75})
            after_restock = self.call("/info/2")
            self.assertEqual((after_restock.headers["X-Cache"], after_restock.json["quantity"],
                              after_restock.json["price"]), ("MISS", 7, 42.75))

    def test_disabled_cache_still_obeys_barrier(self):
        with patch.dict(os.environ, {**ENV, "CACHE_ENABLED": "0"}):
            self.app = create_app()
        with patch("services.frontend.http_json", return_value=({}, 200)) as backend:
            for _ in range(2):
                response = self.call("/info/2")
                self.assertEqual(response.headers["X-Cache"], "BYPASS")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(backend.call_count, 2)
            self.barrier("begin")
            self.assertEqual(self.call("/info/2").status_code, 503)

    def test_startup_rejects_unsafe_configuration(self):
        for change in ({"INTERNAL_TOKEN": ""}, {"INTERNAL_TOKEN": "short"},
                       {"CACHE_ENABLED": "yes"}, {"CACHE_CAPACITY": "0"},
                       {"CACHE_TTL_SECONDS": "nan"}, {"CATALOG_URLS": ""},
                       {"CATALOG_URLS": "file:///tmp/db"}):
            with self.subTest(change=change), patch.dict(os.environ, {**ENV, **change}):
                with self.assertRaises(ValueError):
                    create_app()

    def test_inflight_old_response_cannot_refill_after_granted_write(self):
        started, release = Event(), Event()
        cache = self.app.extensions["read_cache"]

        def slow_backend(*args):
            started.set()
            if not release.wait(3):
                raise AssertionError("Test did not release backend")
            return {"quantity": 5}, 200

        with patch("services.frontend.http_json", side_effect=slow_backend), ThreadPoolExecutor(2) as pool:
            read_future = pool.submit(self.call, "/info/2")
            self.assertTrue(started.wait(2))
            # Timeout deliberately retains ownership and invalidates before drain.
            with self.assertRaises(TimeoutError):
                cache.begin("race", timeout=0)
            self.assertEqual(self.call("/info/2").status_code, 503)
            release.set()
            self.assertEqual(read_future.result(3).json["quantity"], 5)
        cache.begin("race")
        self.assertEqual(cache.stats()["entries"], 0)
        cache.end("race")
        with patch("services.frontend.http_json", return_value=({"quantity": 4}, 200)):
            response = self.call("/info/2")
            self.assertEqual((response.headers["X-Cache"], response.json["quantity"]), ("MISS", 4))


class CacheAndRoutingTests(unittest.TestCase):
    def test_ttl_lru_and_value_isolation(self):
        now = [0]
        cache = ReadCache(True, capacity=2, ttl=5, clock=lambda: now[0])
        source = {"quantity": [5]}
        cache.put("a", source)
        source["quantity"][0] = 99
        cache.put("b", {})
        hit, data = cache.get("a")
        self.assertTrue(hit)
        self.assertEqual(data, {"quantity": [5]})
        data["quantity"][0] = 88
        cache.put("c", {})
        self.assertFalse(cache.get("b")[0])
        self.assertEqual(cache.get("a")[1], {"quantity": [5]})
        now[0] = 5
        self.assertFalse(cache.get("a")[0])
        self.assertEqual(cache.stats()["entries"], 0)

    def test_parallel_round_robin_is_balanced(self):
        pool = RoundRobin(["http://a:5001", "http://b:5001"])
        with ThreadPoolExecutor(16) as workers:
            counts = Counter(workers.map(lambda _: pool.next(), range(1000)))
        self.assertEqual(counts, {"http://a:5001": 500, "http://b:5001": 500})

    def test_ungranted_writer_cannot_release_while_reads_active(self):
        cache = ReadCache(True)
        with cache.read():
            with self.assertRaises(TimeoutError):
                cache.begin("x", timeout=0)
            with self.assertRaises(WriteBusy):
                cache.end("x")
        cache.begin("x")
        cache.end("x")
        with cache.read():
            pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
