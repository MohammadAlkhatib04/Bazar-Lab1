"""Catalog owner: four books, persistent stock, price updates and queries."""
import math

from flask import jsonify, request

from services.common import connect, database_path, make_app, serve

BOOKS = [
    (1, "How to get a good grade in DOS in 40 minutes a day.",
     "distributed systems", 10, 4000),
    (2, "RPCs for Noobs.", "distributed systems", 5, 5000),
    (3, "Xen and the Art of Surviving Undergraduate School.",
     "undergraduate school", 8, 3500),
    (4, "Cooking for the Impatient Undergrad.", "undergraduate school", 6, 2500),
]


def public_book(row):
    return {"id": row["id"], "title": row["title"], "topic": row["topic"],
            "quantity": row["quantity"], "price": row["price_cents"] / 100}


def create_app():
    app = make_app("catalog")
    path = database_path("catalog")
    with connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, topic TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity >= 0),
            price_cents INTEGER NOT NULL CHECK(price_cents >= 0))""")
        # Re-running the service must not reset existing stock or prices.
        db.executemany("INSERT OR IGNORE INTO books VALUES (?, ?, ?, ?, ?)", BOOKS)

    @app.get("/search/<path:topic>")
    def search(topic):
        with connect(path) as db:
            rows = db.execute("SELECT id, title FROM books WHERE topic = ? COLLATE NOCASE ORDER BY id",
                              (topic.strip(),)).fetchall()
        return jsonify([dict(row) for row in rows])

    @app.get("/info/<int:item_id>")
    def info(item_id):
        with connect(path) as db:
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
