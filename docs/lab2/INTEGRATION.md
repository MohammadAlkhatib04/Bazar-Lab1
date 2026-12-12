# Integration candidate — 2026-12-12

Branch `integration/lab2-validation` combines Mohammad's frontend branch and
MosabDawood's backend branch. Main is unchanged. The backend feature remains
independent from main for a separate review; this branch is for combined checks.

## Observed results

`python tools/check_integrated.py --http --output tmp/final-integrated-check.txt`

**47 tests passed in 8.827 seconds** in the user's normal terminal.
[Actual output](integrated_test_output.txt), copied from the successful run.
This includes all three real five-process HTTP tests: cache/purchase/restock and
replica equality, same-key retry across order nodes, and peer failure/restart.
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

## HTTP confirmed; Docker measurements remain pending

The real five-process suite was attempted in this execution environment and
failed at startup readiness: frontend stayed initializing; the last HTTP error
was a timeout. No test body ran. Historical output is in cluster_http_sandbox_attempt.txt,
and retained process logs are under tmp/cluster-http. This failure is not counted
as a passing runtime test or attributed to a specific unverified root cause.
The later normal-terminal run passed all 47 checks, superseding that HTTP blocker.
The current HTTP summary is in cluster_http_output.txt.

Docker's Linux engine pipe was unavailable. `docker desktop start` then failed
while accessing Docker Desktop's Windows registry entries (including an access
denied result). Docker Desktop was subsequently opened and showed Engine running,
but this execution environment was still denied access to its named pipe. No
five-container deployment or performance measurement is claimed yet.

Run verify_lab2.cmd from this checkout in a normal user terminal. It writes to
ignored tmp/final-integrated-check.txt and runs all 44 checks plus the three real
five-process HTTP tests. For the remaining Docker evidence, run measure_lab2.cmd.
It uses two fresh independent five-container projects on ports beginning at 5100,
performs the same preparation writes, verifies cache/replica consistency, and
collects cache-on/off timings without deleting volumes or changing Lab 1.
Raw output is saved in docs/lab2/results/run-...; the design/report generator
uses only complete observed runs. See MEASUREMENTS.md for details. The 3-page
design.pdf is generated and visually inspected; its measurement status remains
explicitly pending. No performance_report.pdf exists until a measured run succeeds.
Three helper tests passed for divergence/failure refusal and honest speedup math;
two publisher guard tests passed after removing trace variables to quiet Git output.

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
