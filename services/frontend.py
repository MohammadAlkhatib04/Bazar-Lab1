"""Stateless front tier routes search/info to catalog and purchase to order."""
import os
from urllib.parse import quote

from flask import jsonify

from services.common import http_json, make_app, serve


def create_app():
    app = make_app("frontend")
    catalog = os.getenv("CATALOG_URL", "http://127.0.0.1:5001")
    order = os.getenv("ORDER_URL", "http://127.0.0.1:5002")

    def forward(base, path, method="GET"):
        data, status = http_json(base, path, method)
        return jsonify(data), status

    @app.get("/search/<path:topic>")
    def search(topic):
        return forward(catalog, "/search/" + quote(topic, safe=""))

    @app.get("/info/<int:item_id>")
    def info(item_id):
        return forward(catalog, f"/info/{item_id}")

    @app.post("/purchase/<int:item_id>")
    def purchase(item_id):
        return forward(order, f"/purchase/{item_id}", "POST")

    return app


if __name__ == "__main__":
    serve(create_app(), 5000)
