"""Start the integrated frontend only admitting clients after cluster checks.

The HTTP server starts first so recovery callbacks can reach it while public
routes remain unavailable. Requires Mohammad's frontend feature branch merged.
Restart frontend only after draining writers; startup checks are not epoch fencing.
"""
import logging
import os
from threading import Event, Thread

from flask import jsonify, request

from services.common import http_json, serve
from services.frontend import create_app
from services.replication import internal_token, origin


def create_cluster_app():
    app = create_app()
    if "read_cache" not in app.extensions:
        raise RuntimeError("Merge feature/lab2-frontend-cache before running the Lab 2 deployment")
    ready = Event()
    app.extensions["cluster_ready"] = ready
    # Capture validated startup settings before creating the worker thread.
    app.extensions["cluster_connection"] = (origin(os.environ["CATALOG_LEADER_URL"]), internal_token())

    @app.before_request
    def startup_barrier():
        if request.path.startswith(("/info/", "/search/", "/purchase/", "/update/")) and not ready.is_set():
            return jsonify(error="Cluster startup verification/recovery pending"), 503

    @app.get("/ready")
    def readiness():
        return jsonify(status="ready" if ready.is_set() else "initializing"), 200 if ready.is_set() else 503

    return app


def wait_for_cluster(app, stop=None):
    leader, token = app.extensions["cluster_connection"]
    stop = stop or Event()
    logger = logging.getLogger("cluster-startup")
    while not stop.is_set():
        _, status = http_json(leader, "/internal/cluster/ready", headers={"Authorization": "Bearer " + token})
        if status == 200:
            app.extensions["cluster_ready"].set()
            logger.info("Both catalog and both order replicas verified; frontend admitted clients")
            return
        stop.wait(1)


if __name__ == "__main__":
    application = create_cluster_app()
    Thread(target=wait_for_cluster, args=(application,), daemon=True).start()
    serve(application, 5000)
