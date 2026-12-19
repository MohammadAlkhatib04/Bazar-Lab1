# Lab 2 submission guide

University: An-Najah National University.
Department: Computer Engineering.
Course: Distributed Operating Systems.
Instructor: Dr. Samer Al-Arandi.
Students: Mohammad Khatib (12241358, GitHub: MohammadAlkhatib04) and
Mosab Dawood (12217479, GitHub: MosabDawood).
Complete implementation branch: `integration/lab2-validation`.

**Use this exact code link while main remains the historical Lab 1 version:**
https://github.com/MohammadAlkhatib04/Bazar-Lab1/tree/integration/lab2-validation

## Files requested by the assignment

| Requirement | Location |
| --- | --- |
| Commented source and Docker configuration | services/, client.py, compose.lab2.yaml, Dockerfile |
| 2–3 page program design, run instructions, tradeoffs and extensions | docs/lab2/design.pdf (3 pages) |
| Actual program/test output | docs/lab2/integrated_test_output.txt (47 passed), cluster_http_output.txt |
| Measurements, table, plots and explanation | docs/lab2/performance_report.pdf |
| Raw data and real container/component output | docs/lab2/results/run-20261212T184245Z-8dcaa7/ |
| Reproduce checks/measurements | verify_lab2.cmd, measure_lab2.cmd, MEASUREMENTS.md |

The measured run contains cache-on/off CSV and summaries, comparison.csv/json,
response-time-comparison.svg, environment/image/source identifiers, five-container
health/status output, consistency/final-state JSON, real component logs and the
complete workflow status. It executed 300 measured requests per mode: 100 info,
100 search, 20 purchases, 20 post-purchase reads, 20 begin calls, 20 end calls,
and 20 post-invalidation reads. No measured request failed.

## Observed results

| Phase | Cache on mean (ms) | Cache off mean (ms) | Samples per mode |
| --- | --- | --- | --- |
| Info | 7.682 | 8.871 | 100 |
| Search | 7.662 | 9.946 | 100 |
| Purchase | 108.988 | 125.892 | 20 |
| First info after purchase | 6.098 | 9.876 | 20 |
| Begin invalidation | 4.296 | 8.791 | 20 |
| End no-op write | 6.213 | 9.045 | 20 |
| First info after invalidation | 6.280 | 10.294 | 20 |

Info and search were 13.4% and 23.0% faster in the cache-on run. Purchases are
never cached; their between-run difference is not evidence of cached writes.
This is one sequential run per mode, with cache-on first, and no confidence
intervals or throughput claims. The report explains these limitations.

## What to put on Moodle

The supplied Lab2-v2.pdf specifies submission to GitHub and documents/output/data
inside docs. It does not specify Moodle's accepted input fields or file types.
If Moodle asks for the solution link, use the exact integration-branch link above.
If it also requests document uploads, attach design.pdf and performance_report.pdf.
Follow any additional instructions shown on the actual assignment page. The
repository was made PUBLIC for submission. Check the exact integration-branch
link without signing in before submitting it; no instructor invitation is needed
while the source remains public.

## Scope and topology

The run used five Linux containers on one Windows Docker Desktop host with four
independent volumes. Separate physical/VM hosts have not been demonstrated; if
the instructor requires independent machines, deploy the documented URLs on those
hosts and retain that additional evidence. Docker itself is optional in the lab's
introduction; replication/cache/consistency and the experiments are mandatory.

Main has not been merged. The explicit branch URL avoids serving the old Lab 1
implementation. Historical failed sandbox attempts remain clearly labelled and
are superseded by the successful normal-terminal HTTP/Docker evidence.
