"""Start three real HTTP processes locally; Ctrl+C stops only these children."""
import os
import subprocess
import sys
import time
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    children = []
    try:
        for service in ("catalog", "order", "frontend"):
            env = os.environ.copy()
            env["HOST"] = "127.0.0.1"
            children.append(subprocess.Popen([sys.executable, "-m", f"services.{service}"],
                                             cwd=root, env=env))
        print("Bazar services: frontend 5000, catalog 5001, order 5002. Ctrl+C to stop.", flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise RuntimeError("A service exited; check its log above.")
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            child.wait(timeout=10)


if __name__ == "__main__":
    main()
