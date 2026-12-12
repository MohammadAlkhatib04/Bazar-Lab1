"""Durable participant journal for synchronous replication (one DB per node).

Prepared data is invisible. Committed data remains unreadable until the
coordinator confirms that every participant committed and sends finalize.
An uncertain operation never expires: repair and replay the durable decision.
"""
import hashlib
import hmac
import json
import os
from urllib.parse import urlsplit

from flask import abort, jsonify, request

from services.common import connect


class ProtocolError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def replica_enabled():
    value = os.getenv("REPLICA_MODE", "0")
    if value not in ("0", "1"):
        raise ValueError("REPLICA_MODE must be 0 or 1")
    return value == "1"


def internal_token():
    token = os.getenv("INTERNAL_TOKEN", "")
    if len(token) < 16:
        raise ValueError("Replica mode requires INTERNAL_TOKEN of at least 16 characters")
    return token


def origin(value):
    parsed = urlsplit(value)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("", "/")):
        raise ValueError("Replica URLs must be HTTP(S) origins")
    parsed.port
    return value.rstrip("/")


def operation_id(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ProtocolError("operation_id must be a nonempty string up to 128 characters", 400)
    return value


def authenticate(token):
    supplied = request.headers.get("Authorization", "")
    if not hmac.compare_digest(supplied.encode(), ("Bearer " + token).encode()):
        abort(401, "Invalid internal token")


def validate_operation(op):
    if not isinstance(op, dict) or set(op) != {"operation_id", "base_revision", "revision", "before", "after", "order"}:
        raise ProtocolError("Invalid replication operation", 400)
    operation_id(op["operation_id"])
    base, revision = op["base_revision"], op["revision"]
    if type(base) is not int or base < 0 or type(revision) is not int or revision != base + 1:
        raise ProtocolError("Invalid revision", 400)
    keys = {"id", "title", "topic", "quantity", "price_cents"}
    for book in (op["before"], op["after"]):
        if not isinstance(book, dict) or set(book) != keys:
            raise ProtocolError("Invalid book snapshot", 400)
        if (type(book["id"]) is not int or book["id"] < 1
                or type(book["quantity"]) is not int or book["quantity"] < 0
                or type(book["price_cents"]) is not int or not 0 <= book["price_cents"] <= 100_000_000
                or not isinstance(book["title"], str) or not book["title"]
                or not isinstance(book["topic"], str) or not book["topic"]):
            raise ProtocolError("Invalid book values", 400)
    if any(op["before"][key] != op["after"][key] for key in ("id", "title", "topic")):
        raise ProtocolError("Book identity is immutable", 400)
    sale = op["order"]
    if sale is not None:
        if not isinstance(sale, dict) or set(sale) != {"order_id", "item_id", "title", "price_cents", "created_at"}:
            raise ProtocolError("Invalid order snapshot", 400)
        if (sale["order_id"] != op["operation_id"] or sale["item_id"] != op["after"]["id"]
                or sale["title"] != op["after"]["title"] or sale["price_cents"] != op["after"]["price_cents"]
                or not isinstance(sale["created_at"], str) or not sale["created_at"]
                or op["after"]["quantity"] != op["before"]["quantity"] - 1
                or op["after"]["price_cents"] != op["before"]["price_cents"]):
            raise ProtocolError("Sale and stock snapshots disagree", 400)
    return canonical(op), digest(op)


class ReplicaStore:
    def __init__(self, path, kind):
        self.path, self.kind = path, kind
        with connect(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS replica_meta (singleton INTEGER PRIMARY KEY CHECK(singleton=1), revision INTEGER NOT NULL, pending TEXT)")
            db.execute("INSERT OR IGNORE INTO replica_meta VALUES (1, 0, NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS replica_ops (operation_id TEXT PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL, phase TEXT NOT NULL)")

    def state(self):
        with connect(self.path) as db:
            # One snapshot for revision, pending marker and public-data digest.
            db.execute("BEGIN")
            meta = db.execute("SELECT revision, pending FROM replica_meta WHERE singleton=1").fetchone()
            table, key = ("books", "id") if self.kind == "catalog" else ("orders", "order_id")
            rows = [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY {key}")]
        return dict(kind=self.kind, revision=meta["revision"],
                    pending_operation=meta["pending"], data_digest=digest(rows))

    def readable(self, db):
        # Called in the SAME read transaction as the public query, avoiding a
        # check-then-read race with a prepare/commit on another thread.
        meta = db.execute("SELECT pending FROM replica_meta WHERE singleton=1").fetchone()
        if meta["pending"] is not None:
            raise ProtocolError("Replica has an unresolved write", 503)

    def stage(self, action, op):
        if action not in ("prepare", "commit", "finalize"):
            raise ProtocolError("Unknown replication stage", 404)
        payload, checksum = validate_operation(op)
        oid = op["operation_id"]
        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM replica_ops WHERE operation_id=?", (oid,)).fetchone()
            meta = db.execute("SELECT * FROM replica_meta WHERE singleton=1").fetchone()
            if existing and existing["digest"] != checksum:
                raise ProtocolError("Operation ID reused with different data")
            if action == "prepare":
                if existing:
                    return dict(status="ok", phase=existing["phase"])
                if meta["pending"] is not None or meta["revision"] != op["base_revision"]:
                    raise ProtocolError("Replica revision/pending state disagrees")
                if self.kind == "catalog":
                    row = db.execute("SELECT * FROM books WHERE id=?", (op["before"]["id"],)).fetchone()
                    if row is None or dict(row) != op["before"]:
                        raise ProtocolError("Catalog preimage disagrees")
                elif op["order"] is not None:
                    if db.execute("SELECT 1 FROM orders WHERE order_id=?", (oid,)).fetchone():
                        raise ProtocolError("Order already exists outside operation journal")
                db.execute("INSERT INTO replica_ops VALUES (?, ?, ?, 'prepared')", (oid, payload, checksum))
                db.execute("UPDATE replica_meta SET pending=? WHERE singleton=1", (oid,))
            else:
                if existing is None:
                    raise ProtocolError("Operation was not prepared")
                if existing["phase"] == "done":
                    return dict(status="ok", phase="done")
                if meta["pending"] != oid:
                    raise ProtocolError("Operation does not own pending state")
                if action == "commit" and existing["phase"] == "prepared":
                    if meta["revision"] != op["base_revision"]:
                        raise ProtocolError("Commit revision mismatch")
                    if self.kind == "catalog":
                        book = op["after"]
                        db.execute("UPDATE books SET quantity=?, price_cents=? WHERE id=?",
                                   (book["quantity"], book["price_cents"], book["id"]))
                    elif op["order"] is not None:
                        sale = op["order"]
                        db.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
                                   tuple(sale[key] for key in ("order_id", "item_id", "title", "price_cents", "created_at")))
                    db.execute("UPDATE replica_meta SET revision=? WHERE singleton=1", (op["revision"],))
                    db.execute("UPDATE replica_ops SET phase='committed' WHERE operation_id=?", (oid,))
                elif action == "finalize":
                    if existing["phase"] != "committed" or meta["revision"] != op["revision"]:
                        raise ProtocolError("Cannot finalize an uncommitted operation")
                    db.execute("UPDATE replica_ops SET phase='done' WHERE operation_id=?", (oid,))
                    db.execute("UPDATE replica_meta SET pending=NULL WHERE singleton=1")
        return dict(status="ok", operation_id=oid)


def attach_replication(app, store, token, node_id):
    app.extensions["replica_store"] = store

    @app.errorhandler(ProtocolError)
    def protocol_error(error):
        return jsonify(error=str(error)), error.status

    @app.after_request
    def identify_node(response):
        response.headers["X-Backend-Node"] = node_id
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/internal/replication/state")
    def replica_state():
        authenticate(token)
        return jsonify(store.state())

    @app.post("/internal/replication/<action>")
    def replicate(action):
        authenticate(token)
        return jsonify(store.stage(action, request.get_json()))
