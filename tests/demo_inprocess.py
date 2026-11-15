"""Produce honest route-level demonstration output without TCP networking."""
import json
from tests.test_services import ServiceTests


def main():
    case = ServiceTests()
    case.setUp()
    print("Bazar.com route-level demonstration")
    print("Transport: in-process Flask test clients; NOT a Docker/TCP execution.\n")
    try:
        for path, method in (("/search/distributed%20systems", "GET"),
                             ("/search/undergraduate%20school", "GET"),
                             ("/info/2", "GET"), ("/purchase/2", "POST"),
                             ("/info/2", "GET"), ("/info/999", "GET")):
            print(f"CLIENT {method} {path}")
            status, data = case.call("frontend", path, method)
            print(f"STATUS {status}")
            if method == "POST" and status == 201:
                print(data["message"])
            print(json.dumps(data, indent=2))
            print()
        print("PERSISTENT ORDER LOG")
        print(json.dumps(case.call("order", "/orders")[1], indent=2))
    finally:
        case.doCleanups()


if __name__ == "__main__":
    main()
