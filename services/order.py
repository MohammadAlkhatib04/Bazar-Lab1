"""Order owner. Calls the catalog over HTTP before recording each purchase."""
import os
from datetime import datetime, timezone
from uuid import uuid4

from flask import jsonify, request

from services.common import connect, database_path, http_json, make_app, serve
from services.replication import (ReplicaStore, attach_replication, internal_token,
                                  operation_id, origin, replica_enabled)


def create_app():
    app = make_app("order")
    path = database_path("orders")
    catalog = os.getenv("CATALOG_URL", "http://127.0.0.1:5001")
    with connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY, item_id INTEGER NOT NULL,
            title TEXT NOT NULL, price_cents INTEGER NOT NULL,
            created_at TEXT NOT NULL)""")

    store = None
    if replica_enabled():
        token = internal_token()
        leader = origin(os.environ["CATALOG_LEADER_URL"])
        store = ReplicaStore(path, "order")
        attach_replication(app, store, token, os.getenv("NODE_ID", "order"))

    @app.post("/purchase/<int:item_id>")
    def purchase(item_id):
        if store is not None:
            # Both order nodes forward to one durable coordinator. Stock AND
            # both order logs participate in the same replicated sale decision.
            oid = operation_id(request.headers.get("Idempotency-Key", str(uuid4())))
            data, status = http_json(leader, f"/internal/cluster/purchase/{item_id}", "POST",
                                     {"operation_id": oid}, headers={"Authorization": "Bearer " + token})
            return jsonify(data), status
        book, status = http_json(catalog, f"/info/{item_id}")
        if status != 200:
            return jsonify(book), status
        if book["quantity"] == 0:
            return jsonify(error="Book is out of stock"), 409
        # The catalog rechecks stock atomically, since another buyer may win
        # after the GET above. Never decrement a local cached copy of stock.
        updated, status = http_json(catalog, f"/update/{item_id}", "POST",
                                    {"quantity_delta": -1})
        if status != 200:
            return jsonify(updated), status
        order_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        with connect(path) as db:
            db.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
                       (order_id, item_id, updated["title"],
                        round(updated["price"] * 100), created_at))
        message = f"bought book {updated['title']}"
        app.logger.info(message)
        return jsonify(order_id=order_id, item_id=item_id, title=updated["title"],
                       price=updated["price"], message=message, created_at=created_at), 201

    @app.get("/orders")
    def orders():
        with connect(path) as db:
            if store is not None:
                db.execute("BEGIN")
                store.readable(db)
            rows = db.execute("SELECT * FROM orders ORDER BY created_at, order_id").fetchall()
        return jsonify([{"order_id": r["order_id"], "item_id": r["item_id"],
                         "title": r["title"], "price": r["price_cents"] / 100,
                         "created_at": r["created_at"]} for r in rows])

    return app


if __name__ == "__main__":
    serve(create_app(), 5002)
