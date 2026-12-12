# Reproducible Docker experiment

The successful normal-terminal run completed **47 tests in 8.827s**, including
real five-process HTTP checks. Docker measurement subsequently completed as
`results/run-20261212T184245Z-8dcaa7/`, with 600 successful measured requests.
design.pdf and performance_report.pdf contain the current observed evidence.
The instructions below reproduce the workflow.

Run `measure_lab2.cmd` from the integration checkout while Docker Desktop's Linux
engine is running. The wrapper builds the shared image once and uses unique
Compose project names and fresh independent volumes for cache-on and cache-off.
It never removes volumes and stops only projects created by this run. Host ports
5100/5101/5111/5102/5112 avoid the original Lab 1 ports. No other client should
send writes to these experiment ports while the workflow is running.

Each mode verifies seven books, all four revision-0 databases and empty order
logs. It restocks item 2 to at least 100 copies, warms info and search, buys one
copy, checks the first MISS, retries that purchase key and checks the same receipt,
restocks one copy and checks another MISS. Immediately before timing, both modes
have stock 100, one existing order, and revision 3 on all four replicas.

The sequential workload records 100 info requests, 100 searches, 20 purchases,
20 first reads after purchases, and 20 no-op invalidation/release cycles with
subsequent reads. CACHE_ENABLED is the intended difference; the write barrier
and replication remain enabled in BOTH runs. Failed samples or stale post-write
reads prevent a successful workflow/comparison. No-op begin/end timing measures
cache/network cost, not replicated SQL work. First-read timing includes misses.

Each results directory contains:

- environment.json, image/build/Compose metadata and exact source commit;
- fresh and final replica state/digests, seven books and consistency demonstrations;
- raw CSV, per-mode status/cache counts and mean successful latencies;
- comparison.csv/json, per-mode SVGs and actual component/container logs;
- workflow-status.json with complete or failed, and retained command outputs.

The cache-on project is reopened at http://127.0.0.1:5100 after both runs finish.
The cache-off project stays stopped; all experiment volumes remain preserved.
The private shared token is generated in process memory, never committed or
printed. Do not include full `docker inspect` environment output in a submission.

The wrapper uses bundled ReportLab when available to regenerate the 3-page
docs/lab2/design.pdf and create performance_report.pdf from the completed run.
The generator makes a standard ReportLab vector comparison chart. If a runtime
update changed the bundled Python path, run tools/build_lab2_reports.py with a
Python containing ReportLab. The runtime dependencies remain Flask/Waitress only.

The design can exist before performance data; its measurement status is explicit.
A performance PDF is never generated without a complete measured workflow.
Retain all statuses and report slower cache-on phases as measured. These are
single sequential runs, not confidence intervals, throughput measurements or a
separate-physical-machine evaluation. Repeat in randomized order for stronger
statistical evidence, and run separate hosts if required by the instructor.
