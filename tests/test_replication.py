"""Four real independent SQLite stores with in-process REST delivery.

The frontend below is a barrier contract fixture. Real frontend integration is
tested after combining the two feature branches, not claimed by this fixture.
"""
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from flask import Flask, jsonify, request

from services import catalog, order
from services.common import connect
from services.replication import ProtocolError

TOKEN = "replication-test-only-token"
AUTH = {"Authorization": "Bearer " + TOKEN}


class ReplicatedStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="bazar-replicas-")
        self.addCleanup(self.temp.cleanup)
        self.paths = {node: str(Path(self.temp.name) / (node + ".sqlite3"))
                      for node in ("catalog1", "catalog2", "order1", "order2")}
        self.env = dict(REPLICA_MODE="1", INTERNAL_TOKEN=TOKEN,
                        CATALOG_PEER_URL="http://catalog2", ORDER_REPLICA_URLS="http://order1,http://order2",
                        FRONTEND_URL="http://frontend", CATALOG_LEADER_URL="http://catalog1")
        self.apps = {}
        for node in self.paths:
            self.reload(node)
        self.writer = self.completed = None
        self.events = []
        self.fail = None
        front = Flask("barrier-fixture")

        @front.post("/internal/cache/<action>")
        def barrier(action):
            self.assertEqual(request.headers.get("Authorization"), AUTH["Authorization"])
            oid = request.json["operation_id"]
            if action == "begin":
                if self.writer not in (None, oid) or self.completed == oid:
                    return jsonify(error="busy/completed"), 409
                self.writer = oid
            else:
                if self.writer is None and self.completed == oid:
                    return jsonify(status="ok")
                if self.writer != oid:
                    return jsonify(error="not owner"), 409
                self.writer, self.completed = None, oid
            self.events.append(("frontend", action, oid))
            return jsonify(status="ok")

        self.apps["frontend"] = front

        def transport(base, path, method="GET", body=None, headers=None):
            node = urlsplit(base).hostname
            failure = (node, path)
            if self.fail == (failure, "before"):
                return {"error": "simulated unreachable peer"}, 503
            if path.startswith("/internal/replication/") and method == "POST":
                real_cache = self.apps["frontend"].extensions.get("read_cache")
                owns_gate = real_cache.stats()["write_blocked"] if real_cache is not None else self.writer is not None
                self.assertTrue(owns_gate, "Participant changed before frontend begin")
                self.events.append((node, path.rsplit("/", 1)[1], body["operation_id"]))
            with self.apps[node].test_client() as client:
                response = client.open(path, method=method, json=body, headers=headers or {})
            if self.fail == (failure, "after"):
                return {"error": "simulated lost ACK"}, 503
            return response.get_json(), response.status_code

        self.transport = transport

        for target in ("services.coordinator.http_json", "services.order.http_json", "services.catalog.http_json"):
            patcher = patch(target, side_effect=transport)
            patcher.start()
            self.addCleanup(patcher.stop)

    def reload(self, node):
        config = {**self.env, "DB_PATH": self.paths[node], "NODE_ID": node,
                  "REPLICA_ROLE": "leader" if node == "catalog1" else "follower"}
        with patch.dict(os.environ, config):
            self.apps[node] = catalog.create_app() if node.startswith("catalog") else order.create_app()

    def call(self, node, path, method="GET", body=None, key=None, auth=False):
        headers = dict(AUTH) if auth else {}
        if key is not None:
            headers["Idempotency-Key"] = key
        with self.apps[node].test_client() as client:
            return client.open(path, method=method, json=body, headers=headers)

    def sale(self, key="sale-1", node="order1", item=2):
        return self.call(node, f"/purchase/{item}", "POST", key=key)

    def assert_equal(self, revision, quantity, orders):
        states = [self.apps[node].extensions["replica_store"].state() for node in self.paths]
        self.assertTrue(all(s["revision"] == revision and s["pending_operation"] is None for s in states))
        self.assertEqual(states[0]["data_digest"], states[1]["data_digest"])
        self.assertEqual(states[2]["data_digest"], states[3]["data_digest"])
        for node in ("catalog1", "catalog2"):
            self.assertEqual(self.call(node, "/info/2").json["quantity"], quantity)
        for node in ("order1", "order2"):
            self.assertEqual(len(self.call(node, "/orders").json), orders)

    def test_seven_books_and_independent_databases(self):
        self.assertEqual(len(set(self.paths.values())), 4)
        for node in ("catalog1", "catalog2"):
            self.assertEqual(self.call(node, "/info/5").json["title"], "How to finish Project 3 on time")
            self.assertEqual(self.call(node, "/info/6").json["title"], "Why theory classes are so hard.")
            self.assertEqual(self.call(node, "/info/7").json["title"], "Spring in the Pioneer Valley")
            self.assertEqual(len(self.call(node, "/search/distributed%20systems").json), 3)
            self.assertEqual(len(self.call(node, "/search/undergraduate%20school").json), 4)

    def test_sale_restock_price_and_idempotency_across_order_nodes(self):
        first = self.sale()
        self.assertEqual(first.status_code, 201)
        replay = self.sale(node="order2")
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(first.json, replay.json)
        self.assert_equal(1, 4, 1)
        self.assertEqual(self.sale(item=1).status_code, 409)
        update = self.call("catalog2", "/update/2", "POST", {"quantity_delta": 3, "price": 42.75}, key="restock")
        self.assertEqual(update.status_code, 200)
        self.assertEqual(self.sale("sale-2", "order2").json["price"], 42.75)
        self.assert_equal(3, 6, 2)
        self.assertIsNone(self.writer)

    def test_parallel_purchases_cannot_oversell_or_duplicate_logs(self):
        with ThreadPoolExecutor(12) as workers:
            statuses = list(workers.map(lambda i: self.sale(f"buyer-{i}", f"order{i % 2 + 1}").status_code, range(20)))
        self.assertEqual(statuses.count(201), 5)
        self.assertEqual(statuses.count(409), 15)
        self.assert_equal(5, 0, 5)

    def test_persistent_restart_keeps_revisions_stock_and_both_order_logs(self):
        self.assertEqual(self.sale().status_code, 201)
        for node in self.paths:
            self.reload(node)
        self.assert_equal(1, 4, 1)
        self.assertEqual(self.sale(node="order2").status_code, 201)
        self.assert_equal(1, 4, 1)

    def test_prepare_peer_failure_blocks_then_durable_recovery_completes_once(self):
        self.fail = (("catalog2", "/internal/replication/prepare"), "before")
        self.assertEqual(self.sale().status_code, 503)
        self.assertEqual(self.writer, "sale-1")
        self.assertEqual(self.call("catalog1", "/info/2").status_code, 503)
        self.assertEqual(self.sale("another").status_code, 503)
        self.reload("catalog1")
        self.fail = None
        recovered = self.call("catalog1", "/internal/cluster/recover", "POST", auth=True)
        self.assertEqual(recovered.status_code, 200)
        self.assert_equal(1, 4, 1)
        self.assertIsNone(self.writer)

    def test_lost_commit_ack_and_leader_restart_do_not_decrement_twice(self):
        self.fail = (("order1", "/internal/replication/commit"), "after")
        self.assertEqual(self.sale().status_code, 503)
        self.assertEqual(self.call("catalog2", "/info/2").status_code, 503)
        self.assertEqual(self.call("order1", "/orders").status_code, 503)
        self.reload("catalog1")
        self.fail = None
        self.assertEqual(self.sale(node="order2").status_code, 201)
        self.assert_equal(1, 4, 1)

    def test_lost_finalize_ack_can_be_replayed(self):
        self.fail = (("catalog2", "/internal/replication/finalize"), "after")
        self.assertEqual(self.sale().status_code, 503)
        self.assertIsNotNone(self.writer)
        self.fail = None
        self.assertEqual(self.call("catalog1", "/internal/cluster/recover", "POST", auth=True).status_code, 200)
        self.assert_equal(1, 4, 1)

    def test_lost_end_ack_does_not_duplicate_completed_sale(self):
        self.fail = (("frontend", "/internal/cache/end"), "after")
        self.assertEqual(self.sale().status_code, 503)
        self.assertIsNone(self.writer)
        self.fail = None
        self.assertEqual(self.sale(node="order2").status_code, 201)
        self.assert_equal(1, 4, 1)

    def test_frontend_unavailable_prevents_all_database_writes(self):
        self.fail = (("frontend", "/internal/cache/begin"), "before")
        self.assertEqual(self.sale().status_code, 503)
        self.assert_equal(0, 5, 0)
        self.assertIsNone(self.apps["catalog1"].extensions["coordinator"].unfinished())

    def test_lost_begin_ack_can_retry_same_key_without_an_unjournaled_write(self):
        self.fail = (("frontend", "/internal/cache/begin"), "after")
        self.assertEqual(self.sale().status_code, 503)
        self.assertEqual(self.writer, "sale-1")
        self.assert_equal(0, 5, 0)
        self.assertIsNone(self.apps["catalog1"].extensions["coordinator"].unfinished())
        self.fail = None
        self.assertEqual(self.sale(node="order2").status_code, 201)
        self.assert_equal(1, 4, 1)

    def test_applied_operation_releases_after_controlled_frontend_restart(self):
        self.fail = (("frontend", "/internal/cache/end"), "before")
        self.assertEqual(self.sale().status_code, 503)
        self.assertEqual(self.writer, "sale-1")
        # Model a stopped/restarted frontend after the cluster has fully committed.
        self.writer = self.completed = None
        self.reload("catalog1")
        self.fail = None
        self.assertEqual(self.call("catalog1", "/internal/cluster/recover", "POST", auth=True).status_code, 200)
        self.assert_equal(1, 4, 1)
        self.assertIsNone(self.writer)

    def test_internal_authentication_and_bad_replication_payload(self):
        for node in self.paths:
            self.assertEqual(self.call(node, "/internal/replication/state").status_code, 401)
            self.assertEqual(self.call(node, "/internal/replication/prepare", "POST", {}, auth=True).status_code, 400)
        self.assertEqual(self.call("catalog1", "/internal/cluster/recover", "POST").status_code, 401)
        self.assertEqual(self.call("catalog1", "/internal/cluster/ready", auth=True).status_code, 200)

    def test_divergent_replica_is_not_silently_overwritten(self):
        with connect(self.paths["catalog2"]) as db:
            db.execute("UPDATE books SET quantity=99 WHERE id=2")
        self.assertEqual(self.sale().status_code, 503)
        self.assertIsNone(self.writer)
        self.assertEqual(self.call("catalog2", "/info/2").json["quantity"], 99)

    def test_participant_rejects_changed_replay_and_unprepared_commit(self):
        self.sale()
        coordinator = self.apps["catalog1"].extensions["coordinator"]
        with connect(self.paths["catalog1"]) as db:
            import json
            op = json.loads(db.execute("SELECT payload FROM coordinator_ops").fetchone()[0])
        peer = self.apps["catalog2"].extensions["replica_store"]
        op["order"]["created_at"] = "changed"
        with self.assertRaises(ProtocolError):
            peer.stage("prepare", op)
        op["operation_id"] = op["order"]["order_id"] = "unprepared"
        with self.assertRaises(ProtocolError):
            peer.stage("commit", op)


if __name__ == "__main__":
    unittest.main(verbosity=2)
