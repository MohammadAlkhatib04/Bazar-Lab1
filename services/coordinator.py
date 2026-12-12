"""Single catalog leader coordinates all four durable participant journals.

The frontend barrier covers every participant write. A durable COMMIT decision
is replayed after failure; uncertain work blocks new writes rather than guessing.
No automatic leader election: recovery requires the original leader database.
"""
import json
import threading
from datetime import datetime, timezone

from services.common import connect, http_json
from services.replication import ProtocolError, canonical, digest


class Coordinator:
    def __init__(self, store, peer, orders, frontend, token):
        self.store, self.peer = store, peer
        self.orders, self.frontend = tuple(orders), frontend
        self.headers = {"Authorization": "Bearer " + token}
        self.lock = threading.Lock()
        with connect(store.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS coordinator_ops (
                operation_id TEXT PRIMARY KEY, request_hash TEXT NOT NULL,
                payload TEXT NOT NULL, response TEXT NOT NULL, status INTEGER NOT NULL,
                phase TEXT NOT NULL)""")

    def unfinished(self, db=None):
        if db is not None:
            return db.execute("SELECT * FROM coordinator_ops WHERE phase!='complete' ORDER BY rowid LIMIT 1").fetchone()
        with connect(self.store.path) as connection:
            return self.unfinished(connection)

    def rpc(self, base, path, method="GET", body=None):
        data, status = http_json(base, path, method, body, headers=self.headers)
        if status != 200:
            # Never treat a timeout/error as proof that a participant did nothing.
            raise ProtocolError("Cluster operation unresolved; repair peers and recover", 503)
        return data

    def states(self):
        return [self.store.state()] + [self.rpc(url, "/internal/replication/state")
                                       for url in (self.peer, *self.orders)]

    def verify_equal(self, states, revision):
        if (any(state.get("revision") != revision or state.get("pending_operation") is not None for state in states)
                or [state.get("kind") for state in states] != ["catalog", "catalog", "order", "order"]
                or states[0].get("data_digest") != states[1].get("data_digest")
                or states[2].get("data_digest") != states[3].get("data_digest")):
            raise ProtocolError("Replica contents/revisions disagree; reconcile before writing", 503)

    def phase(self, oid, value):
        with connect(self.store.path) as db:
            db.execute("UPDATE coordinator_ops SET phase=? WHERE operation_id=?", (value, oid))

    def release(self, oid):
        # An 'applied' journal means all replicas were verified equal. Retry end
        # first: it is idempotent after a lost ACK. On coordinator restart the
        # frontend may also have restarted, so reacquire the same gate if needed.
        data, status = http_json(self.frontend, "/internal/cache/end", "POST",
                                 {"operation_id": oid}, headers=self.headers)
        if status == 409:
            self.rpc(self.frontend, "/internal/cache/begin", "POST", {"operation_id": oid})
            self.rpc(self.frontend, "/internal/cache/end", "POST", {"operation_id": oid})
        elif status != 200:
            raise ProtocolError("Replicas committed but frontend release is unconfirmed; recover", 503)

    def resume(self, journal):
        op = json.loads(journal["payload"])
        oid, phase = op["operation_id"], journal["phase"]
        if phase == "complete":
            return json.loads(journal["response"]), journal["status"]
        if phase == "applied":
            self.verify_equal(self.states(), op["revision"])
            self.release(oid)
        else:
            self.rpc(self.frontend, "/internal/cache/begin", "POST", {"operation_id": oid})
            if phase == "preparing":
                self.stage_all("prepare", op)
                # Once this decision is durable, every participant must commit.
                self.phase(oid, "commit")
            self.stage_all("commit", op)
            # All copies now contain the new data, but remain unreadable.
            # Finalize only after every commit ACK, so no old replica is readable.
            self.stage_all("finalize", op)
            self.verify_equal(self.states(), op["revision"])
            self.phase(oid, "applied")
            self.release(oid)
        self.phase(oid, "complete")
        return json.loads(journal["response"]), journal["status"]

    def stage_all(self, action, op):
        self.store.stage(action, op)
        for url in (self.peer, *self.orders):
            self.rpc(url, "/internal/replication/" + action, "POST", op)

    def execute(self, oid, item_id, delta=0, cents=None, purchase=False):
        fingerprint = digest(dict(item_id=item_id, delta=delta, cents=cents, purchase=purchase))
        if not self.lock.acquire(timeout=5):
            raise ProtocolError("Catalog leader busy; no new write started", 503)
        try:
            with connect(self.store.path) as db:
                journal = db.execute("SELECT * FROM coordinator_ops WHERE operation_id=?", (oid,)).fetchone()
                pending = self.unfinished(db)
            if journal is not None:
                if journal["request_hash"] != fingerprint:
                    raise ProtocolError("Idempotency key reused for another request")
                return self.resume(journal)
            if pending is not None:
                raise ProtocolError("Previous write unresolved; recover before accepting another write", 503)
            states = self.states()
            revision = states[0]["revision"]
            self.verify_equal(states, revision)
            with connect(self.store.path) as db:
                row = db.execute("SELECT * FROM books WHERE id=?", (item_id,)).fetchone()
            if row is None:
                raise ProtocolError("Book not found", 404)
            before = dict(row)
            after = {**before, "quantity": before["quantity"] + delta,
                     "price_cents": before["price_cents"] if cents is None else cents}
            if after["quantity"] < 0:
                raise ProtocolError("Insufficient stock", 409)
            sale = None
            response = {"id": item_id, "title": after["title"], "topic": after["topic"],
                        "quantity": after["quantity"], "price": after["price_cents"] / 100}
            status = 200
            if purchase:
                sale = dict(order_id=oid, item_id=item_id, title=after["title"],
                            price_cents=after["price_cents"], created_at=datetime.now(timezone.utc).isoformat())
                response = {key: value for key, value in sale.items() if key != "price_cents"}
                response.update(price=sale["price_cents"] / 100, message="bought book " + sale["title"])
                status = 201
            op = dict(operation_id=oid, base_revision=revision, revision=revision + 1,
                      before=before, after=after, order=sale)
            # Do not touch any persistent write journal or book until begin ACK.
            self.rpc(self.frontend, "/internal/cache/begin", "POST", {"operation_id": oid})
            with connect(self.store.path) as db:
                db.execute("INSERT INTO coordinator_ops VALUES (?, ?, ?, ?, ?, 'preparing')",
                           (oid, fingerprint, canonical(op), canonical(response), status))
                journal = db.execute("SELECT * FROM coordinator_ops WHERE operation_id=?", (oid,)).fetchone()
            return self.resume(journal)
        finally:
            self.lock.release()

    def recover(self):
        if not self.lock.acquire(timeout=5):
            raise ProtocolError("Catalog leader busy", 503)
        try:
            journal = self.unfinished()
            if journal is None:
                states = self.states()
                self.verify_equal(states, states[0]["revision"])
                return dict(status="ok", recovered=False), 200
            result, status = self.resume(journal)
            return dict(status="ok", recovered=True, result=result, original_status=status), 200
        finally:
            self.lock.release()
