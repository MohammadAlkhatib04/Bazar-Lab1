"""Real frontend/cache with all four real SQLite-backed Flask participants.

Only HTTP delivery is adapted in-process. No replica or write callbacks are
mocked here. The separate test_cluster_http.py exercises TCP delivery too.
"""
import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from urllib.parse import urlsplit

import test_replication as fixtures
from services.frontend_cluster import create_cluster_app, wait_for_cluster


class IntegratedFrontendTests(unittest.TestCase):
    def setUp(self):
        self.cluster = fixtures.ReplicatedStoreTests("test_seven_books_and_independent_databases")
        self.addCleanup(self.cluster.doCleanups)
        self.cluster.setUp()
        self.configure_frontend("1")

    def configure_frontend(self, enabled):
        with patch.dict(os.environ, {**self.cluster.env, "CACHE_ENABLED": enabled,
                                    "CATALOG_URLS": "http://catalog1,http://catalog2",
                                    "ORDER_URLS": "http://order1,http://order2"}):
            self.cluster.apps["frontend"] = create_cluster_app()
        self.cache = self.cluster.apps["frontend"].extensions["read_cache"]
        patcher = patch("services.frontend.http_json", side_effect=self.cluster.transport)
        patcher.start()
        self.addCleanup(patcher.stop)
        with patch("services.frontend_cluster.http_json", side_effect=self.cluster.transport):
            # Before readiness verification all public frontend routes are blocked.
            self.assertEqual(self.call("/info/2").status_code, 503)
            wait_for_cluster(self.cluster.apps["frontend"])

    def call(self, path, method="GET", body=None, key=None):
        return self.cluster.call("frontend", path, method, body, key)

    def test_sale_restock_and_search_invalidation_with_real_callbacks(self):
        self.assertEqual(self.call("/info/2").headers["X-Cache"], "MISS")
        self.assertEqual(self.call("/info/2").headers["X-Cache"], "HIT")
        self.call("/search/distributed%20systems")
        self.assertEqual(self.call("/purchase/2", "POST", key="integrated-sale").status_code, 201)
        updated = self.call("/info/2")
        self.assertEqual((updated.headers["X-Cache"], updated.json["quantity"]), ("MISS", 4))
        self.assertEqual(self.call("/search/distributed%20systems").headers["X-Cache"], "MISS")
        self.assertEqual(self.call("/update/2", "POST", {"quantity_delta": 3, "price": 42.75}, "integrated-restock").status_code, 200)
        updated = self.call("/info/2")
        self.assertEqual((updated.headers["X-Cache"], updated.json["quantity"], updated.json["price"]), ("MISS", 7, 42.75))
        self.cluster.assert_equal(2, 7, 1)

    def test_same_key_crosses_frontend_and_both_order_nodes_once(self):
        first = self.call("/purchase/2", "POST", key="same-client-key")
        replay = self.call("/purchase/2", "POST", key="same-client-key")
        self.assertEqual((first.status_code, replay.status_code), (201, 201))
        self.assertEqual(first.json, replay.json)
        self.cluster.assert_equal(1, 4, 1)

    def test_uncertain_commit_blocks_real_cache_until_recovery(self):
        self.call("/info/2")
        self.assertEqual(self.call("/info/2").headers["X-Cache"], "HIT")
        self.cluster.fail = (("order2", "/internal/replication/commit"), "before")
        self.assertEqual(self.call("/purchase/2", "POST", key="uncertain-sale").status_code, 503)
        blocked = self.call("/info/2")
        self.assertEqual((blocked.status_code, blocked.headers["X-Cache"]), (503, "BLOCKED"))
        self.cluster.fail = None
        self.assertEqual(self.cluster.call("catalog1", "/internal/cluster/recover", "POST", auth=True).status_code, 200)
        updated = self.call("/info/2")
        self.assertEqual((updated.headers["X-Cache"], updated.json["quantity"]), ("MISS", 4))
        self.cluster.assert_equal(1, 4, 1)

    def test_cache_disabled_retains_real_backend_write_protocol(self):
        self.configure_frontend("0")
        for _ in range(2):
            self.assertEqual(self.call("/info/2").headers["X-Cache"], "BYPASS")
        self.assertEqual(self.call("/purchase/2", "POST", key="uncached-sale").status_code, 201)
        updated = self.call("/info/2")
        self.assertEqual((updated.headers["X-Cache"], updated.json["quantity"]), ("BYPASS", 4))
        self.assertEqual(self.cache.stats()["entries"], 0)
        self.cluster.assert_equal(1, 4, 1)

    def test_inflight_old_read_and_real_write_do_not_deadlock_or_refill_stale(self):
        fetched, release = Event(), Event()

        def delayed(base, path, method="GET", body=None, headers=None):
            result = self.cluster.transport(base, path, method, body, headers)
            if method == "GET" and path == "/info/2" and urlsplit(base).hostname.startswith("catalog"):
                fetched.set()
                if not release.wait(4):
                    raise AssertionError("In-flight read was not released")
            return result

        with patch("services.frontend.http_json", side_effect=delayed), ThreadPoolExecutor(2) as workers:
            old_read = workers.submit(self.call, "/info/2")
            self.assertTrue(fetched.wait(2))
            sale = workers.submit(self.call, "/purchase/2", "POST", None, "concurrent-sale")
            deadline = time.monotonic() + 2
            while not self.cache.stats()["write_blocked"] and time.monotonic() < deadline:
                Event().wait(0.01)
            self.assertTrue(self.cache.stats()["write_blocked"])
            self.assertEqual(self.call("/info/2").status_code, 503)
            release.set()
            self.assertEqual(old_read.result(3).json["quantity"], 5)
            self.assertEqual(sale.result(3).status_code, 201)
        updated = self.call("/info/2")
        self.assertEqual((updated.headers["X-Cache"], updated.json["quantity"]), ("MISS", 4))
        self.cluster.assert_equal(1, 4, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
