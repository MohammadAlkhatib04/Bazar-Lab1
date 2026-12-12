# Bazar.com - Lab 2: Replication, Caching and Consistency

One cached frontend, two persistent catalog replicas and two persistent order
replicas communicate through JSON REST APIs. The original Lab 1 profile remains
available for compatibility.

## Validated Lab 2 implementation

Frontend cache and replica routing: [docs/lab2/FRONTEND.md](docs/lab2/FRONTEND.md).
Team responsibilities and the backend integration contract:
[docs/lab2/TEAM_HANDOFF.md](docs/lab2/TEAM_HANDOFF.md).
MosabDawood's replicated backend, Docker configuration and recovery protocol:
[docs/lab2/BACKEND.md](docs/lab2/BACKEND.md).
Both feature branches are combined here. Use `compose.lab2.yaml` for the five
services. All 47 checks including five-process HTTP passed. Two five-container
deployments completed the cache-on/off comparison with 600 measured requests and
no failed samples. Both replicas in each pair were verified equal. Current
combined evidence and remaining steps: [docs/lab2/INTEGRATION.md](docs/lab2/INTEGRATION.md).
Submission files and the measured run: [docs/lab2/SUBMISSION.md](docs/lab2/SUBMISSION.md).
The design is [3 pages](docs/lab2/design.pdf); [performance report](docs/lab2/performance_report.pdf)
contains the real table, plots, interpretation and experiment limitations.

### Run Lab 2

```sh
git switch integration/lab2-validation
python tools/lab2_env.py
docker compose --env-file .env.lab2 -f compose.lab2.yaml up --build -d --wait
python tools/lab2_admin.py ready
python client.py info 2
python client.py purchase 2
```

Use Python with `requirements.txt` installed and Docker Desktop's Linux engine.
Stop conflicting Lab 1 services first, or use `measure_lab2.cmd` to create fresh
experiment deployments on port 5100. That workflow retains independent volumes,
raw CSV, component logs and environment metadata and reopens the cache-on store.
The recorded demonstration is five containers on ONE host, not separate physical
machines. Read BACKEND.md for recovery and the controlled frontend restart rule.

### Historical Lab 1 profile

The remaining instructions, limits and old publication notes below describe Lab 1.
Use the Lab 2 links and commands above for the current assignment.

## Run the required Docker deployment

Install and start Docker Desktop using its Linux/WSL 2 backend. From this folder:

```sh
docker compose up --build -d --wait
docker compose ps
python client.py search "distributed systems"
python client.py search "undergraduate school"
python client.py info 2
python client.py purchase 2
python client.py info 2
docker compose logs --no-color > docs/docker_output.txt
```

The CLI runs on the host OS. It needs Python 3.10+ and no external packages.
The image uses Debian Linux (Python 3.12 slim), with one service process per
container. Compose uses service names for HTTP connections and two independent
named volumes for SQLite. `docker compose down` stops the application and keeps
the volumes. Existing databases are not reset when the application restarts.

## Local development

```sh
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_local.py
```

Linux/macOS:

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_local.py
```

This convenience mode runs three processes on the host; it is not the required
three-container demonstration. Stop it with Ctrl+C before running Compose.

## REST API

All responses, including API errors, use JSON.

| Service/port | Method | Path | Meaning |
| --- | --- | --- | --- |
| Frontend/5000 | GET | `/search/<topic>` | Return matching IDs and titles |
| Frontend/5000 | GET | `/info/<id>` | Return title, topic, quantity and price |
| Frontend/5000 | POST | `/purchase/<id>` | Buy one copy |
| Catalog/5001 | GET | `/search/<topic>` | Query by topic |
| Catalog/5001 | GET | `/info/<id>` | Query by item |
| Catalog/5001 | POST | `/update/<id>` | Adjust quantity and/or price |
| Order/5002 | POST | `/purchase/<id>` | Check stock, decrement, record order |
| Order/5002 | GET | `/orders` | Inspect the persistent order log |
| All | GET | `/health` | Check that the process responds |

Stock update example in Windows PowerShell:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5001/update/2 -ContentType application/json -Body '{"quantity_delta":5,"price":42.75}'
```

`quantity_delta` may be positive or negative, but final stock cannot be negative.
Price is nonnegative with at most two decimal places. Omitted fields keep their
existing values. Initial quantities/prices are demo choices because the lab does
not specify them. Topics match case-insensitively. Unknown topics return `[]`.
Missing items return 404, out-of-stock returns 409, bad inputs return 400,
wrong methods return 405, and unavailable dependencies return 503.

## Tests and evidence

After installing the requirements, run both suites:

```sh
python -m unittest tests.test_services -v
python -m unittest tests.test_integration -v
```

The first suite uses real Flask routes and SQLite databases, with HTTP delivery
replaced by an in-process test adapter. The second suite launches three real
HTTP processes and exercises network communication. Each test uses temporary
databases; it does not change the running store.

Current evidence is in `docs/VALIDATION.md`. The required three-container Docker
demonstration succeeded; real host-client output and component logs are in
`docs/docker_client_output.txt`, `docs/docker_output.txt` and `docs/docker_status.txt`.
The separate route-test output uses an in-process adapter. GitHub upload remains
pending before the assignment is considered fully submitted.

## Separate machines

Start each service with `python -m services.catalog`, `python -m services.order`
or `python -m services.frontend`. Set `HOST`, `PORT`, `DB_PATH`, `CATALOG_URL`
and `ORDER_URL` as appropriate. Each backend must have its own database file.
The Compose file binds ports to localhost for this lab. For different physical
machines, deliberately bind the needed service ports on a trusted lab network.

## Known limits

Stock changes are atomic inside the catalog, so simultaneous buyers cannot
oversell. The catalog decrement and order insert are separate transactions in
separate services. A crash or network timeout between them can reduce stock
without producing a confirmed order. Purchases must not be automatically retried;
this version has no idempotency key or distributed recovery protocol. The design
document discusses improvements. There is no payment, login, TLS, replication,
or administrative authentication; use this as a local educational application.

## Git history and GitHub

The working folder has genuine incremental commits. A `bazar-history.bundle`
in the delivery archive preserves them. To recover a complete repository:

```sh
git clone bazar-history.bundle bazar-repository
cd bazar-repository
```

The private repository is prepared at
https://github.com/MohammadAlkhatib04/Bazar-Lab1 and the local `origin` points to it.
Run `push_github.cmd` on this Windows computer to push the existing commit history.
Complete the normal GitHub browser sign-in if requested. The script records a
successful push in `docs/github_push.txt`. Repository creation is confirmed;
the content upload is not yet confirmed. Do not upload only the ZIP if commit
history is graded.
