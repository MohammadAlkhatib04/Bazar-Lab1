# Observed validation — 2026-12-12

Historical frontend-feature validation below. The later combined run passed
47 tests and both Docker measurement modes; see INTEGRATION.md/SUBMISSION.md.

## Passing local checks

`python tools/check_lab2.py --output docs/lab2/test_output.txt`

22 tests passed: 5 Lab 1 Flask/SQLite regression tests, 13 frontend/cache/routing
tests, 4 benchmark-accounting tests. [Full output](test_output.txt).
Python compilation of services, tools and tests passed; `git diff --check` passed.

Evidence covers bounded LRU/TTL, copy isolation, cache hits/misses, exact concurrent
round robin distribution, independent order routing, noncached errors and writes,
no mutation retries, authenticated callbacks, writer exclusion/idempotence,
blocked reads, invalidation before mutations, failed writer ownership retained,
stale in-flight fills, restock/price forwarding, disabled-cache coordination,
legacy SQLite purchases/concurrency/persistence, and benchmark failure reporting.

Frontend tests simulate backend transport/callbacks. They do not prove real
replica synchronization or distributed recovery. Benchmark tests use fixtures in
temporary files; those times are not performance results.

## TCP tests did not pass here

`python -m unittest discover -s tests -p test_integration.py -v`

All 5 three-process integration tests failed during startup: catalog health
could not be reached within the startup deadline. [Actual output](network_test_output.txt).
No successful TCP or five-service Lab 2 deployment is claimed. Rerun outside this
execution environment with `python tools/check_lab2.py --network` and investigate
any remaining startup failure before submission. Lab 1's old Docker evidence is
historical evidence for Lab 1, not validation of Lab 2 replicas.

## External state and remaining work

- GitHub main was observed at `121bb2a` in Chrome before Lab 2 publication.
- Invitation to the exact account `MosabDawood` was sent through repository
  settings. GitHub showed **Pending Invite / Awaiting MosabDawood's response**.
- Local work is on `feature/lab2-frontend-cache`, with separate meaningful commits.
- Terminal fetch failed with `Could not resolve host: github.com`. Publication
  is not confirmed until the publisher prints SUCCESS and remote HEAD matches.
  `publish_lab2.cmd` runs `tools/push_lab2.py`, which fetches, checks ancestry,
  pushes each existing commit separately, and verifies the final remote hash.
  It never force-pushes or changes main. Its output is in tmp/lab2-push.txt.
- Mosab still needs to implement the replicated backends and new books, wire up
  callbacks, and expand deployment. Both members must run the integration/failure
  checklist, collect measured cache-on/off results, and finish the Lab 2 report.
- See [FRONTEND.md](FRONTEND.md) and [TEAM_HANDOFF.md](TEAM_HANDOFF.md) for the
  exact protocol and recovery limitations. Do not enable cache with old backends.
