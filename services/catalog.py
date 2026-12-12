"""Catalog queries plus optional two-catalog/two-order synchronous replication."""
import math
import os
from uuid import uuid4

from flask import jsonify, request

from services.common import connect, database_path, http_json, make_app, serve
from services.coordinator import Coordinator
from services.replication import (ProtocolError, ReplicaStore, attach_replication,
                                  authenticate, internal_token, operation_id,
                                  origin, replica_enabled)

BOOKS = [
    (1, "How to get a good grade in DOS in 40 minutes a day.",
     "distributed systems", 10, 4000),
    (2, "RPCs for Noobs.", "distributed systems", 5, 5000),
    (3, "Xen and the Art of Surviving Undergraduate School.",
     "undergraduate school", 8, 3500),
    (4, "Cooking for the Impatient Undergrad.", "undergraduate school", 6, 2500),
]

LAB2_BOOKS = [
    (5, "How to finish Project 3 on time", "distributed systems", 10, 4500),
    (6, "Why theory classes are so hard.", "undergraduate school", 10, 3000),
    (7, "Spring in the Pioneer Valley", "undergraduate school", 10, 2800),
]


def public_book(row):
    return {"id": row["id"], "title": row["title"], "topic": row["topic"],
            "quantity": row["quantity"], "price": row["price_cents"] / 100}


def create_app():
    app = make_app("catalog")
    replicated = replica_enabled()
    path = database_path("catalog")
    with connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, topic TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity >= 0),
            price_cents INTEGER NOT NULL CHECK(price_cents >= 0))""")
        # Re-running the service must not reset existing stock or prices.
        db.executemany("INSERT OR IGNORE INTO books VALUES (?, ?, ?, ?, ?)",
                       BOOKS + LAB2_BOOKS if replicated else BOOKS)

    store = coordinator = None
    if replicated:
        token = internal_token()
        role = os.getenv("REPLICA_ROLE", "")
        if role not in ("leader", "follower"):
            raise ValueError("Catalog REPLICA_ROLE must be leader or follower")
        store = ReplicaStore(path, "catalog")
        attach_replication(app, store, token, os.getenv("NODE_ID", "catalog-" + role))
        if role == "leader":
            peer = origin(os.environ["CATALOG_PEER_URL"])
            orders = [origin(value.strip()) for value in os.environ["ORDER_REPLICA_URLS"].split(",")]
            if len(orders) != 2 or len(set([peer, *orders])) != 3:
                raise ValueError("Configure two distinct order replicas and one catalog peer")
            coordinator = Coordinator(store, peer, orders, origin(os.environ["FRONTEND_URL"]), token)
            app.extensions["coordinator"] = coordinator
        else:
            leader = origin(os.environ["CATALOG_LEADER_URL"])

        @app.post("/internal/cluster/purchase/<int:item_id>")
        def cluster_purchase(item_id):
            authenticate(token)
            if coordinator is None:
                raise ProtocolError("Send coordinated purchases to the catalog leader", 409)
            body = request.get_json()
            oid = operation_id(body.get("operation_id") if isinstance(body, dict) else None)
            try:
                data, status = coordinator.execute(oid, item_id, delta=-1, purchase=True)
                return jsonify(data), status
            except ProtocolError as error:
                return jsonify(error=str(error), operation_id=oid), error.status

        @app.post("/internal/cluster/recover")
        def recover():
            authenticate(token)
            if coordinator is None:
                raise ProtocolError("Recovery is available only on the catalog leader", 409)
            data, status = coordinator.recover()
            return jsonify(data), status

        @app.get("/internal/cluster/ready")
        def cluster_ready():
            authenticate(token)
            if coordinator is None:
                raise ProtocolError("Readiness must be checked on the catalog leader", 409)
            if not coordinator.lock.acquire(blocking=False):
                raise ProtocolError("Write in progress", 503)
            try:
                if coordinator.unfinished() is not None:
                    raise ProtocolError("Recover pending write before admitting clients", 503)
                states = coordinator.states()
                coordinator.verify_equal(states, states[0]["revision"])
                return jsonify(status="ready", revision=states[0]["revision"])
            finally:
                coordinator.lock.release()

    def readable(db):
        if store is not None:
            db.execute("BEGIN")
            store.readable(db)
            if coordinator is not None and coordinator.unfinished(db) is not None:
                raise ProtocolError("Catalog coordinator is recovering a write", 503)

    @app.get("/search/<path:topic>")
    def search(topic):
        with connect(path) as db:
            readable(db)
            rows = db.execute("SELECT id, title FROM books WHERE topic = ? COLLATE NOCASE ORDER BY id",
                              (topic.strip(),)).fetchall()
        return jsonify([dict(row) for row in rows])

    @app.get("/info/<int:item_id>")
    def info(item_id):
        with connect(path) as db:
            readable(db)
            row = db.execute("SELECT * FROM books WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            return jsonify(error="Book not found"), 404
        return jsonify(public_book(row))

    @app.post("/update/<int:item_id>")
    def update(item_id):
        """Adjust stock by a signed delta and/or set a new nonnegative price."""
        body = request.get_json()
        if not isinstance(body, dict) or not body or set(body) - {"quantity_delta", "price"}:
            return jsonify(error="Use quantity_delta and/or price"), 400
        delta = body.get("quantity_delta", 0)
        if type(delta) is not int:
            return jsonify(error="quantity_delta must be an integer"), 400
        if abs(delta) > 1_000_000:
            return jsonify(error="quantity_delta is too large"), 400
        cents = None
        if "price" in body:
            price = body["price"]
            if type(price) not in (int, float) or not math.isfinite(price) or not 0 <= price <= 1_000_000:
                return jsonify(error="price must be a finite nonnegative number"), 400
            if abs(price * 100 - round(price * 100)) > 0.000001:
                return jsonify(error="price supports at most two decimal places"), 400
            cents = round(price * 100)
        if store is not None:
            oid = operation_id(request.headers.get("Idempotency-Key", str(uuid4())))
            if coordinator is None:
                data, status = http_json(leader, f"/update/{item_id}", "POST", body,
                                         headers={"Idempotency-Key": oid})
                return jsonify(data), status
            try:
                data, status = coordinator.execute(oid, item_id, delta=delta, cents=cents)
                return jsonify(data), status
            except ProtocolError as error:
                return jsonify(error=str(error), operation_id=oid), error.status
        with connect(path) as db:
            # One writer at a time. The check and mutation share a transaction.
            # A prior GET is informational; this check prevents overselling.
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM books WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                return jsonify(error="Book not found"), 404
            if row["quantity"] + delta < 0:
                return jsonify(error="Insufficient stock"), 409
            db.execute("UPDATE books SET quantity = quantity + ?, price_cents = COALESCE(?, price_cents) WHERE id = ?",
                       (delta, cents, item_id))
            result = db.execute("SELECT * FROM books WHERE id = ?", (item_id,)).fetchone()
        app.logger.info("Updated book %s: delta=%s price=%s", item_id, delta, cents)
        return jsonify(public_book(result))

    return app


if __name__ == "__main__":
    serve(create_app(), 5001)
