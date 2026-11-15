# Validation status - 15 November 2026

## Verified

- Python 3.14.10 on Windows; Flask 3.1.2 and Waitress 3.0.2 installed in the
  conversation workspace virtual environment.
- Five Flask/SQLite route tests passed in 0.480 seconds. Test transport was an
  in-process adapter, not TCP. See `route_test_output.txt`.
- Concurrent test: 30 purchase attempts, 12 client threads, 5 starting copies,
  exactly 5 HTTP-style 201 results and 25 HTTP-style 409 results, stock 0,
  and 5 stored orders. Restocking and a new purchase also passed.
- Search by both topics, information, order creation, input validation,
  persistence on application recreation, and dependency-error forwarding passed.
- `output_local.txt` contains actual route-level demonstration output;
  `component_logs_local.txt` contains matching service logs.
- Docker Desktop 4.99.0 installed with the per-user WSL 2 configuration.
  Docker Engine 29.9.3 runs Linux/amd64; Compose version is 5.7.0.
  The exact client/server environment is in `docker_environment.txt`.
- The required three-container deployment completed successfully. Catalog,
  order and frontend all reported healthy; see `docker_status.txt`.
- A Python client on Windows performed real HTTP requests through the frontend:
  search returned books 1 and 2, info returned quantity 4 and price 50,
  purchase returned 201 and an order ID, and another info returned quantity 3.
  See `docker_client_output.txt` and the matching `docker_output.txt` logs.
- Genuine incremental local Git commits and a complete history bundle are
  included in the final package.

## Blocked / not verified

- Real three-process HTTP integration was attempted. All five tests stopped at
  service startup because the managed execution environment forbids the socket
  connection used by Waitress: `PermissionError: [WinError 10013]`.
  See `test_output.txt`. These are not passing integration tests.
- Direct Docker access from the managed terminal is denied. The successful
  deployment evidence was produced by `verify_windows.cmd` in a regular Windows
  session and inspected afterward. Docker itself is installed and running.
- The private repository `MohammadAlkhatib04/Bazar-Lab1` was created through
  the user's existing Chrome session. The local `origin` is configured.
- Content upload is not yet confirmed. A managed-terminal push failed because
  it could not resolve `github.com`. Run `push_github.cmd` in a normal Windows
  session; its successful output will be saved in `docs/github_push.txt`.
  Local Git history is also preserved in the delivery bundle.

## Required completion checks

1. Push the repository with its incremental history and recorded Docker evidence
   to the intended GitHub account. This submission step is still pending.
2. For additional regression coverage, run the host-process integration suite in
   a normal terminal. The required Compose demonstration is already verified.
