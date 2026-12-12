# Validated integration - 2026-12-12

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

## HTTP and Docker measurements confirmed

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
five-container deployment could be executed from that restricted environment.
The later normal-terminal measurement workflow completed successfully, superseding
the Docker execution blocker as well.

Run verify_lab2.cmd from this checkout in a normal user terminal. It writes to
ignored tmp/final-integrated-check.txt and runs all 44 checks plus the three real
five-process HTTP tests. To reproduce the Docker evidence, run measure_lab2.cmd.
It uses two fresh independent five-container projects on ports beginning at 5100,
performs the same preparation writes, verifies cache/replica consistency, and
collects cache-on/off timings without deleting volumes or changing Lab 1.
Raw output is saved in docs/lab2/results/run-...; the design/report generator
uses only complete observed runs. See MEASUREMENTS.md for details. The 3-page
design.pdf and 2-page performance_report.pdf are generated from the completed
observed run and visually inspected. The measured source commit is
`71b07dc6c6a66d7d98ebd73d16160302acaff0b6`.
Three helper tests passed for divergence/failure refusal and honest speedup math;
two publisher guard tests passed after removing trace variables to quiet Git output.

Recorded run: `results/run-20261212T184245Z-8dcaa7/`. Both modes had five healthy
containers and independent fresh volumes. All 600 measured requests succeeded.
Before timing, each mode had stock 100, one order and revision 3. After 20 buys,
all four stores had revision 23 with pairwise matching data digests; stock was
80 and both order logs had 21 receipts. Warm info/search were HIT with cache on,
and BYPASS with cache off; all subsequent post-write/invalidation reads were MISS
with cache on. CSV means were recomputed and matched the retained summaries.

| Phase | Cache on (ms) | Cache off (ms) |
| --- | --- | --- |
| Info | 7.682 | 8.871 |
| Search | 7.662 | 9.946 |
| Purchase | 108.988 | 125.892 |
| First info after purchase | 6.098 | 9.876 |
| Begin invalidation | 4.296 | 8.791 |
| End no-op write | 6.213 | 9.045 |
| First info after invalidation | 6.280 | 10.294 |

These are observed single-run latencies. Do not interpret the purchase or no-op
callback difference as a causal benefit from cached writes; both modes execute
the same write protocol. See the performance report for sampling limitations.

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
The initial publisher verified both branches at d60f974 (backend) and eedd783
(integration). After any subsequent local changes, publish_mosab.cmd must again
verify the current authenticated account and remote hash. Its SUCCESS output
is the confirmation of remote synchronization; local commits alone are not.

No merge into main has been performed. Submit the explicit integration branch
URL together with the current docs. See SUBMISSION.md for the checklist and
the one-host topology/access limitations.
