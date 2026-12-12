"""Small shared helpers. Services communicate by HTTP, never by shared DBs."""
import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException


def make_app(name):
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    app = Flask(name)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024

    @app.get("/health")
    def health():
        return jsonify(status="ok", service=name)

    @app.after_request
    def log_response(response):
        app.logger.info("%s %s -> %s", request.method, request.path,
                        response.status_code)
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.errorhandler(sqlite3.Error)
    def database_error(error):
        app.logger.exception("Database operation failed")
        return jsonify(error="Database temporarily unavailable"), 503

    return app


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=10000")
    try:
        with db:
            yield db
    finally:
        db.close()


def database_path(service):
    path = Path(os.getenv("DB_PATH", f"data/{service}.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


def http_json(base, path, method="GET", body=None, headers=None):
    """Return upstream JSON and status. Do not retry a possibly committed sale."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = Request(base.rstrip("/") + path, data=data, method=method,
                  headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urlopen(req, timeout=15) as response:
            return json.load(response), response.status
    except HTTPError as error:
        try:
            return json.load(error), error.code
        except (ValueError, UnicodeError):
            return {"error": "Invalid response from backend"}, 502
    except (URLError, TimeoutError, OSError, ValueError):
        return {"error": "Backend unavailable; purchase outcome may be unknown"}, 503


def serve(app, port):
    from waitress import serve as waitress_serve
    waitress_serve(app, host=os.getenv("HOST", "127.0.0.1"),
                   port=int(os.getenv("PORT", str(port))), threads=16)
