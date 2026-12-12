# Lab 2 frontend: running, measurement and integration status

The frontend half is implemented on `feature/lab2-frontend-cache`.
The backend half is assigned to MosabDawood in [TEAM_HANDOFF.md](TEAM_HANDOFF.md).
For the combined branch, see [INTEGRATION.md](INTEGRATION.md) for current checks.
The combined branch passed 47 checks and the two five-container measured runs.
See SUBMISSION.md and performance_report.pdf for the current observed results.
Lab 1's default deployment still uses a disabled cache and single backends.

## Implementation

- Independent locked round-robin catalog/order pools distribute successive backend
  requests. Cache hits are handled locally and do not advance the catalog pool.
  Unavailable replicas are not automatically skipped. Mutations are never retried.
- Search and info successes (HTTP 200, including empty search lists) are cached.
  Errors, purchases and updates are not cached. Values are copied on insertion/read.
- Bounded LRU cache: default 256 entries, TTL 30 seconds. Adjust CACHE_CAPACITY
  and CACHE_TTL_SECONDS. TTL is a memory/freshness bound, not a consistency protocol.
- A single process, multithreaded read/write coordinator protects in-flight fills.
  Before any database write, backend begin invalidates all entries and waits for
  admitted reads to finish. New reads get 503 until a confirmed end callback.
  Ownership does not expire. No background timer releases an uncertain write.
- Internal begin/end/stats require a constant-time checked bearer token.
  Stats contain counters and blocked state, never tokens or cached data.
- Responses expose X-Cache HIT/MISS/BYPASS/BLOCKED and `Cache-Control: no-store`.
  The health endpoint reports process liveness, not replica consistency/readiness.

## Configure (only after Mosab implements the contract)

In a PowerShell terminal inside the repository, using a venv containing requirements:

```powershell
$env:CATALOG_URLS = 'http://127.0.0.1:5001,http://127.0.0.1:5011'
$env:ORDER_URLS = 'http://127.0.0.1:5002,http://127.0.0.1:5012'
$env:CACHE_ENABLED = '1'
# Set INTERNAL_TOKEN privately to the same random secret on frontend and backends.
# Minimum 16 characters. Do not commit it or include it in report screenshots.
python -m services.frontend
```

This starts only the frontend. Each backend must be started separately with its
own DB_PATH and replication/callback settings. Do not point an enabled cache at
the unmodified Lab 1 services: they do not send callbacks.
Do not run multiple frontend worker processes or multiple frontend instances.
Do not restart the coordinator while writes are in flight: see the recovery
limitations in TEAM_HANDOFF.md.

## Tests

```powershell
python -m unittest discover -s tests -p test_lab2_frontend.py -v
python -m unittest discover -s tests -p test_services.py -v
python -m unittest discover -s tests -p test_integration.py -v
```

The first suite checks frontend HTTP routes with simulated backend transport and
thread concurrency. The second exercises real Lab 1 SQLite using an in-process
transport. Neither is evidence of real two-replica synchronization. The third
uses TCP and subprocesses for the three-service Lab 1 regression.
See [VALIDATION.md](VALIDATION.md) for observed results and remaining checks.

## Performance collection (isolated integrated test deployment)

Start with identical databases, stock and replica configuration for both runs.
Use the same machine, Python/image versions, sample counts and client network.
Run without other clients. Choose enough stock for the buy count (at least 20).
Record host/OS/CPU/memory, container/host topology and the exact commit hashes.

```powershell
# Restart ONLY after draining writers and reconciling replicas.
# Frontend CACHE_ENABLED=1, shared INTERNAL_TOKEN set in benchmark shell:
python tools/benchmark_lab2.py --label cache-on --samples 100 --buy-count 20 --barrier-samples 20 --output tmp/lab2-performance
# Restore equivalent baseline data safely and restart frontend with CACHE_ENABLED=0.
# Keep INTERNAL_TOKEN and all consistency callbacks enabled for a fair comparison:
python tools/benchmark_lab2.py --label cache-off --samples 100 --buy-count 20 --barrier-samples 20 --output tmp/lab2-performance
```

The script checks the declared cache mode, warms both query types, then measures
info, search, purchases and the first info request after each purchase. It also
optionally measures begin invalidation, end and the first miss after a no-op write.
No-op callback timing isolates frontend/network invalidation overhead; it does
not measure replication or database write cost. Purchase timing includes the
integrated backend's real write/replication work. Collect backend timestamps too
to separate those costs. The script does not restock or reset data automatically.

Each run writes raw CSV, summary JSON and an SVG chart. Means include successful
requests only, alongside all status/cache counts. Do not hide failures or count
out-of-stock 409s as successful buys. An uncertain purchase stops the run without
retrying. An unconfirmed callback reports its operation ID for recovery. Outputs
go to tmp until reviewed; copy final observed evidence into docs/lab2/results.
There are deliberately no invented benchmark numbers in this branch.

## Remaining submission work

After merging both branches, execute the acceptance checklist in TEAM_HANDOFF.md,
attach actual five-service/independent-host logs and failure/concurrency outputs,
compare on/off data in a table and plots, and produce the lab's 2–3 page design.
The old docs/design.pdf is Lab 1 and must not be submitted as the Lab 2 report.
