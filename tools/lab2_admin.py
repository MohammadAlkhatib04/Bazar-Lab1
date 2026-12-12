"""Authenticated cluster readiness/recovery without printing the shared token."""
import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def load_token(path):
    if os.getenv("INTERNAL_TOKEN"):
        return os.environ["INTERNAL_TOKEN"]
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("INTERNAL_TOKEN="):
            return line.split("=", 1)[1]
    raise ValueError("INTERNAL_TOKEN not configured")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("ready", "recover"))
    parser.add_argument("--url", default="http://127.0.0.1:5001")
    parser.add_argument("--config", type=Path, default=Path(__file__).resolve().parents[1] / ".env.lab2")
    args = parser.parse_args()
    try:
        token = load_token(args.config)
        req = Request(args.url.rstrip("/") + "/internal/cluster/" + args.action,
                      method="POST" if args.action == "recover" else "GET",
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        try:
            response = urlopen(req, timeout=120)
        except HTTPError as error:
            response = error
        with response:
            data, status = json.load(response), response.status
        print(json.dumps(data, indent=2))
        raise SystemExit(0 if status == 200 else 1)
    except (OSError, ValueError, URLError) as error:
        raise SystemExit("Cluster request failed: " + str(error))


if __name__ == "__main__":
    main()
