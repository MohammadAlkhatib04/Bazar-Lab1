"""Real Flask/SQLite tests with an in-process HTTP adapter (no TCP sockets).

These supplement, and do not replace, test_integration.py / Docker validation.
"""
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from services import catalog, frontend, order


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="bazar-routes-")
        self.addCleanup(self.temp.cleanup)
        self.paths = {name: str(Path(self.temp.name) / f"{name}.sqlite3")
                      for name in ("catalog", "order")}
        self.apps = {}
        self.reload_apps()

        def transport(base, path, method="GET", body=None):
            app = self.apps[urlsplit(base).hostname]
            with app.test_client() as client:
                response = client.open(path, method=method, json=body)
                return response.get_json(), response.status_code

        for target in ("services.frontend.http_json", "services.order.http_json"):
            patcher = patch(target, side_effect=transport)
            patcher.start()
            self.addCleanup(patcher.stop)

    def reload_apps(self):
        with patch.dict(os.environ, {"DB_PATH": self.paths["catalog"]}):
            self.apps["catalog"] = catalog.create_app()
        with patch.dict(os.environ, {"DB_PATH": self.paths["order"], "CATALOG_URL": "http://catalog"}):
            self.apps["order"] = order.create_app()
        with patch.dict(os.environ, {"CATALOG_URL": "http://catalog", "ORDER_URL": "http://order"}):
            self.apps["frontend"] = frontend.create_app()

    def call(self, service, path, method="GET", body=None):
        with self.apps[service].test_client() as client:
            response = client.open(path, method=method, json=body)
            return response.status_code, response.get_json()

    def test_search_info_purchase(self):
        status, rows = self.call("frontend", "/search/distributed%20systems")
        self.assertEqual(status, 200)
        self.assertEqual([r["id"] for r in rows], [1, 2])
        self.assertEqual(len(self.call("frontend", "/search/undergraduate%20school")[1]), 2)
        self.assertEqual(self.call("frontend", "/search/unknown")[1], [])
        self.assertEqual(self.call("frontend", "/info/2")[1]["quantity"], 5)
        status, result = self.call("frontend", "/purchase/2", "POST")
        self.assertEqual(status, 201)
        self.assertEqual(result["message"], "bought book RPCs for Noobs.")
        self.assertEqual(self.call("frontend", "/info/2")[1]["quantity"], 4)
        self.assertEqual(len(self.call("order", "/orders")[1]), 1)

    def test_validation_and_unknown_items(self):
        for body in ({"price": -1}, {"price": True}, {"price": "42"},
                     {"price": 3.123}, {"quantity_delta": True},
                     {"quantity_delta": 1.5}, {}, [], {"bad": 1}):
            self.assertEqual(self.call("catalog", "/update/2", "POST", body)[0], 400)
        self.assertEqual(self.call("frontend", "/info/999")[0], 404)
        self.assertEqual(self.call("frontend", "/purchase/999", "POST")[0], 404)
        self.assertEqual(self.call("frontend", "/purchase/2")[0], 405)
        with self.apps["catalog"].test_client() as client:
            self.assertEqual(client.post("/update/2", data="{bad", content_type="application/json").status_code, 400)

    def test_concurrent_purchases_and_restock(self):
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(lambda _: self.call("frontend", "/purchase/2", "POST"), range(30)))
        self.assertEqual(sum(status == 201 for status, _ in results), 5)
        self.assertEqual(sum(status == 409 for status, _ in results), 25)
        self.assertEqual(self.call("frontend", "/info/2")[1]["quantity"], 0)
        self.assertEqual(len(self.call("order", "/orders")[1]), 5)
        self.call("catalog", "/update/2", "POST", {"quantity_delta": 2, "price": 42.75})
        status, result = self.call("frontend", "/purchase/2", "POST")
        self.assertEqual(status, 201)
        self.assertEqual(result["price"], 42.75)
        self.assertEqual(self.call("frontend", "/info/2")[1]["quantity"], 1)

    def test_persistence_on_app_recreation(self):
        self.call("frontend", "/purchase/2", "POST")
        self.call("catalog", "/update/2", "POST", {"price": 42.75})
        self.reload_apps()
        book = self.call("frontend", "/info/2")[1]
        self.assertEqual((book["quantity"], book["price"]), (4, 42.75))
        self.assertEqual(len(self.call("order", "/orders")[1]), 1)

    def test_dependency_error_forwarding(self):
        with patch("services.frontend.http_json", return_value=({"error": "Backend unavailable"}, 503)):
            self.assertEqual(self.call("frontend", "/info/2")[0], 503)
        with patch("services.order.http_json", return_value=({"error": "Backend unavailable"}, 503)):
            self.assertEqual(self.call("frontend", "/purchase/2", "POST")[0], 503)
        self.assertEqual(self.call("order", "/orders")[1], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
