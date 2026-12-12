# Integration candidate — 2026-12-12

Branch `integration/lab2-validation` combines Mohammad's frontend branch and
MosabDawood's backend branch. Main is unchanged. The backend feature remains
independent from main for a separate review; this branch is for combined checks.

## Observed results

`python tools/check_integrated.py --output docs/lab2/integrated_test_output.txt`

**44 tests passed.** [Actual output](integrated_test_output.txt).
This includes 5 tests using the REAL frontend/cache and four REAL independent
SQLite-backed participant apps, with only HTTP delivery adapted in-process.
They verify purchase/restock invalidation, identical stock/order replicas,
same-key retries across both order nodes, failed commit blocking cache until
recovery, cache-off coordination, and a real in-flight read racing a purchase.

An integration fix forwards client Idempotency-Key through the frontend, without
adding automatic mutation retries. Startup configuration is captured before the
frontend readiness thread starts. Original feature-branch evidence remains in
test_output.txt (frontend) and backend_test_output.txt (backend); the combined
output above is the current result for this branch.

Python compilation and whitespace checks passed. Compose YAML config validation
passed with a generated private token. No secret is committed or sent in the
Docker build context. Four separate named volumes hold the four backend DBs.

## HTTP and Docker remain unconfirmed

The real five-process suite was attempted in this execution environment and
failed at startup readiness: frontend stayed initializing; the last HTTP error
was a timeout. No test body ran. Actual output is in cluster_http_output.txt,
and retained process logs are under tmp/cluster-http. This failure is not counted
as a passing runtime test or attributed to a specific unverified root cause.

Docker's Linux engine pipe was unavailable. `docker desktop start` then failed
while accessing Docker Desktop's Windows registry entries (including an access
denied result). No five-container deployment or performance measurement is claimed.

Run verify_lab2.cmd from this checkout in a normal user terminal. It writes to
ignored tmp/final-integrated-check.txt and runs all 44 checks plus the three real
five-process HTTP tests. If successful, start Docker Desktop and follow BACKEND.md
to run the five-service profile. Then perform the cache-on/off benchmarks in
FRONTEND.md, retaining raw results and topology/environment details. The final
Lab 2 design/performance report still needs those integrated runtime results.

## Supported consistency and recovery

The fixed catalog leader serializes mutations. It obtains the frontend write
barrier before any DB write, persists intent, prepares four participant journals,
persists COMMIT, applies all four copies, finalizes and verifies coherence, and
only then releases cache reads and acknowledges success. A sale commits stock
and both order receipts under one durable operation ID. Lost ACKs are replayed
idempotently from journals. Peer failure blocks rather than serving known stale
cache data. See BACKEND.md for recovery and the controlled frontend-restart limit.

## Publication identity and review

Mohammad's seven frontend commits were already published at `e7cddc5`, confirmed
by the user's successful remote-hash verification. They are preserved unchanged.
All new backend and integration commits use MosabDawood as author AND committer.
The account's noreply address was observed directly in GitHub email settings.
The Mosab publisher additionally verifies the authenticated GitHub /user response
and push permission and uses that exact verified credential for Git HTTP calls.
It refuses the Mohammad account, wrong authors, unexpected remotes or divergence.
Publication is confirmed only after it reports SUCCESS for both remote branches.

No merge into main has been performed. Review both halves and require actual
HTTP/Docker/benchmark evidence before accepting the integration candidate.
