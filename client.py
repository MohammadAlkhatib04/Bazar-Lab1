"""Host-side CLI. Uses only the Python standard library."""
import argparse
import json
import sys
from urllib.parse import quote
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description="Bazar.com book store client")
    parser.add_argument("--url", default="http://127.0.0.1:5000")
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("search").add_argument("topic")
    sub.add_parser("info").add_argument("item", type=int)
    sub.add_parser("purchase").add_argument("item", type=int)
    args = parser.parse_args()
    value = quote(args.topic, safe="") if args.operation == "search" else str(args.item)
    method = "POST" if args.operation == "purchase" else "GET"
    req = Request(f"{args.url.rstrip('/')}/{args.operation}/{value}", method=method)
    try:
        with urlopen(req, timeout=35) as response:
            data = json.load(response)
            print(f"HTTP {response.status}")
        if args.operation == "purchase":
            print(data["message"])
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0
    except HTTPError as error:
        print(f"HTTP {error.code}")
        print(error.read().decode("utf-8"))
        return 1
    except (URLError, TimeoutError, OSError) as error:
        print(f"Cannot reach the service: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
