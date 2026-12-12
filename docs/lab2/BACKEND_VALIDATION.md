# Backend observed validation — 2026-12-12

This records backend-feature checks. The later combined HTTP/Docker evidence
and measured performance are in INTEGRATION.md and SUBMISSION.md.

`python tools/check_backend.py --output docs/lab2/backend_test_output.txt`

**21 tests passed:** 5 legacy Flask/SQLite regressions, 14 four-replica
consistency/failure/recovery tests, and 2 publisher identity guard tests.
See [actual output](backend_test_output.txt). These tests use real independent
SQLite files and Flask routes with an in-process HTTP adapter. The frontend
barrier is a contract fixture, not the integrated frontend.

Checked cases include seven seeded books, independent databases, synchronous
restock/price replication, concurrent sales with no overselling, identical order
logs, cross-order-node idempotency, leader/full-store restart persistence, lost
begin/commit/finalize/end ACKs, pending-read rejection, durable recovery, frontend
unavailability, peer divergence refusal, authenticated replication, conflicting
operation replay rejection, and controlled frontend restart recovery.

Publisher tests verify that an authenticated Mohammad account cannot push via
the Mosab publisher and that wrong author/committer metadata is rejected, even
with Mosab credentials. Fixture tokens do not appear in logs. The tests do not
prove an actual GitHub login or successful publication.

Python compilation and `git diff --check` passed. Docker Compose configuration
validation passed with a generated ignored `.env.lab2`; missing token is rejected.
This is syntax/configuration validation, not a five-container runtime result.

`tests/test_cluster_http.py` contains a real five-process HTTP suite. It requires
both feature branches; run it on the integration checkout. It is not counted
among the 21 tests above. The five-service runtime, actual on/off latency data,
independent-host demonstration and final submission report require integrated
verification. Do not reuse Lab 1's old design.pdf as a Lab 2 report.

Backend commits use author AND committer `MosabDawood`, with the account's noreply
email confirmed in GitHub settings. No existing Mohammad commits were rewritten,
and global Git identity was not changed. Publication remains unconfirmed until
tools/publish_mosab.py verifies the authenticated account and matching remote hash.
