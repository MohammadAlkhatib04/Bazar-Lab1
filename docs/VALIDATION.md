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
- Four incremental local Git commits existed before documentation packaging;
  the final archive also includes the later documentation commit and a Git bundle.

## Blocked / not verified

- Real three-process HTTP integration was attempted. All five tests stopped at
  service startup because the managed execution environment forbids the socket
  connection used by Waitress: `PermissionError: [WinError 10013]`.
  See `test_output.txt`. These are not passing integration tests.
- Docker Desktop's official installer was downloaded and its Authenticode
  signature validated as Docker Inc. Automatic launch did not complete;
  the desktop app approval request timed out. Docker is not confirmed installed.
- WSL inspection through the managed terminal returned `WSL/E_ACCESSDENIED`.
- The Compose configuration is supplied but no container build or runtime
  demonstration has been verified. Run `verify_windows.cmd` after Docker works.
- No GitHub repository was created or pushed. GitHub account access is not
  connected to this task. Local Git history is preserved in the bundle.

## Required completion checks

1. Install/start Docker Desktop with Linux containers and finish any Windows
   administrator or Docker license prompts personally.
2. Run `verify_windows.cmd` in a regular Windows session. Check that all three
   services are healthy and review the real client/component logs in `docs`.
3. Run the real integration suite from a terminal with normal localhost access.
4. Commit the new Docker evidence and push the repository with its history to
   the intended GitHub account. Only then is the deployment/submission complete.
