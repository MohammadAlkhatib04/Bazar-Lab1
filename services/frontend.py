"""One frontend process: read cache, independent replica pools, write callbacks."""
import hmac
import os
from urllib.parse import quote

from flask import abort, jsonify, request

from services.common import http_json, make_app, serve
from services.read_cache import ReadCache, WriteBusy
from services.routing import RoundRobin


def create_app():
    app = make_app("frontend")
    def pool(plural, singular, fallback):
        return RoundRobin(os.getenv(plural, os.getenv(singular, fallback)).split(","))

    catalog = pool("CATALOG_URLS", "CATALOG_URL", "http://127.0.0.1:5001")
    order = pool("ORDER_URLS", "ORDER_URL", "http://127.0.0.1:5002")
    enabled_value = os.getenv("CACHE_ENABLED", "0")
    if enabled_value not in ("0", "1"):
        raise ValueError("CACHE_ENABLED must be 0 or 1")
    token = os.getenv("INTERNAL_TOKEN", "")
    if (enabled_value == "1" or token) and len(token) < 16:
        raise ValueError("Caching requires INTERNAL_TOKEN of at least 16 characters")
    cache = ReadCache(enabled_value == "1",
                      int(os.getenv("CACHE_CAPACITY", "256")),
                      float(os.getenv("CACHE_TTL_SECONDS", "30")))
    app.extensions["read_cache"] = cache

    def read(path):
        try:
            with cache.read():
                found, data = cache.get(path)
                status = 200
                if not found:
                    data, status = http_json(catalog.next(), path)
                    if status == 200:
                        cache.put(path, data)
                response = jsonify(data)
                response.status_code = status
                response.headers["X-Cache"] = ("HIT" if found else "MISS") if cache.enabled else "BYPASS"
                # Prevent clients/proxies from independently serving stale reads.
                response.headers["Cache-Control"] = "no-store"
                return response
        except WriteBusy:
            return jsonify(error="Catalog write in progress; retry read"), 503, {"Retry-After": "1", "X-Cache": "BLOCKED", "Cache-Control": "no-store"}

    def forward_write(target, path, body=None):
        # Never cache or retry a mutation: a lost response may hide a committed sale.
        key = request.headers.get("Idempotency-Key")
        if key is not None:
            if not key.strip() or len(key) > 128:
                abort(400, "Idempotency-Key must be nonempty and up to 128 characters")
            data, status = http_json(target.next(), path, "POST", body,
                                     headers={"Idempotency-Key": key})
        elif body is None:
            data, status = http_json(target.next(), path, "POST")
        else:
            data, status = http_json(target.next(), path, "POST", body)
        return jsonify(data), status

    @app.get("/search/<path:topic>")
    def search(topic):
        return read("/search/" + quote(topic, safe=""))

    @app.get("/info/<int:item_id>")
    def info(item_id):
        return read(f"/info/{item_id}")

    @app.post("/purchase/<int:item_id>")
    def purchase(item_id):
        return forward_write(order, f"/purchase/{item_id}")

    @app.post("/update/<int:item_id>")
    def update(item_id):
        body = request.get_json()
        if not isinstance(body, dict) or not body:
            abort(400, "Expected a nonempty update object")
        return forward_write(catalog, f"/update/{item_id}", body)

    def authenticate():
        if not token:
            abort(503, "Internal protocol not configured")
        supplied = request.headers.get("Authorization", "")
        if not hmac.compare_digest(supplied.encode(), ("Bearer " + token).encode()):
            abort(401, "Invalid internal token")

    @app.get("/internal/cache/stats")
    def cache_stats():
        authenticate()
        return jsonify(cache.stats())

    @app.post("/internal/cache/<action>")
    def write_barrier(action):
        authenticate()
        if action not in ("begin", "end"):
            abort(404)
        body = request.get_json()
        operation_id = body.get("operation_id") if isinstance(body, dict) else None
        if (not isinstance(operation_id, str) or not operation_id.strip()
                or len(operation_id) > 128):
            abort(400, "operation_id must be a nonempty string up to 128 characters")
        try:
            if action == "begin":
                cache.begin(operation_id)
            else:
                cache.end(operation_id)
        except WriteBusy as error:
            return jsonify(error=str(error)), 409
        except TimeoutError as error:
            return jsonify(error=str(error)), 503
        return jsonify(status="ok", operation_id=operation_id)

    return app


if __name__ == "__main__":
    serve(create_app(), 5000)
