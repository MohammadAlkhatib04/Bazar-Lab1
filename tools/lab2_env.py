"""Generate a private shared lab token; never overwrite an existing config."""
import secrets
from pathlib import Path

if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / ".env.lab2"
    try:
        with path.open("x", encoding="utf-8") as output:
            output.write("INTERNAL_TOKEN=" + secrets.token_urlsafe(32) + "\nCACHE_ENABLED=1\n")
    except FileExistsError:
        raise SystemExit(".env.lab2 already exists; kept the existing shared token")
    print("Created private .env.lab2 (ignored by git). Keep the same token on all five services.")
