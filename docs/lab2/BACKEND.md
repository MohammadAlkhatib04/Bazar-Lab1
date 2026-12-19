# Lab 2 backend replication — MosabDawood

Branch: `feature/lab2-backend-replication`, based on Lab 1 `main`.
Integrate with `feature/lab2-frontend-cache` before using the five-service profile.
The old three-service `compose.yaml` and REPLICA_MODE=0 remain Lab 1 compatible.

## Ownership and data

One frontend, catalog1 (fixed writer/coordinator), catalog2, order1 and order2.
All backend nodes have their own SQLite database/volume. Neither code nor
databases are shared at runtime; communication is JSON REST over HTTP.
Both catalog nodes serve reads. Writes arriving at catalog2 are forwarded to
catalog1. Purchases arriving at either order node are coordinated by catalog1.
The frontend independently balances read misses and purchase requests.

Lab 2 adds three books only when REPLICA_MODE=1; seed uses INSERT OR IGNORE so
restarts retain quantities/prices. Topics, prices and quantities are demo choices.

| ID | Title | Topic | Initial stock | Price |
| --- | --- | --- | --- | --- |
| 5 | How to finish Project 3 on time | distributed systems | 10 | 45.00 |
| 6 | Why theory classes are so hard. | undergraduate school | 10 | 30.00 |
| 7 | Spring in the Pioneer Valley | undergraduate school | 10 | 28.00 |

## Write and consistency protocol

1. Serialize writes on catalog1. Check all four revisions, pending markers and
   pairwise content digests. Reject divergence; never overwrite a newer replica.
2. Validate stock/price and allocate one operation ID (also the order ID on a sale).
   Ask frontend `/internal/cache/begin` and wait for its ACK before any DB write.
   This clears read cache and drains existing reads. New frontend reads get 503.
3. Persist intent and the exact result in catalog1's coordinator_ops table.
   Prepare the same operation on all four participant journals. No public data
   changes during prepare; pending replicas reject reads.
4. Persist the COMMIT decision on catalog1, then commit all four participants.
   A sale updates both catalog stocks and inserts the identical receipt into both
   order logs. An ordinary stock/price update advances all four revisions (order
   rows stay unchanged), which makes coherence verification straightforward.
5. After all commit ACKs, finalize every replica. Compare revision/data digests
   again. Persist phase applied, release frontend with `/internal/cache/end`, then
   persist complete. Only now return 200 update or 201 purchase.

All internal endpoints require the same bearer token. Operation IDs and canonical
payload hashes make prepare/commit/finalize retries idempotent. Reusing an ID for
different data/request is rejected. Stock check + decrement uses the leader's
serialized snapshot, so concurrent requests cannot oversell. The recorded price
comes from that snapshot, not an earlier cache read.

The protocol deliberately blocks on uncertain outcomes. A durable commit decision
is replayed to completion, never rolled back after some participants may commit.
The frontend barrier is never unconditionally released in a finally block.
Only one application process per backend is supported: the leader's thread lock
is not an interprocess distributed lock. Run one process/container per node.

## REST and configuration

Public Lab 1 paths/schemas are preserved. Optional `Idempotency-Key` on a purchase
or update supplies a stable operation ID; retry the same key after an unknown
outcome. The integrated frontend forwards it. Without a client key, do not
automatically retry a purchase: its generated ID changes on a new request.

| Internal endpoint | Method | Meaning |
| --- | --- | --- |
| /internal/replication/state | GET | Local revision, pending ID, data digest |
| /internal/replication/prepare | POST | Persist validated operation without public mutation |
| /internal/replication/commit | POST | Apply prepared operation once, keep pending |
| /internal/replication/finalize | POST | Make committed data readable |
| /internal/cluster/purchase/ID | POST | Leader sale; body operation_id |
| /internal/cluster/ready | GET | Leader verifies all four replicas equal and no unresolved write |
| /internal/cluster/recover | POST | Leader replays its durable unresolved operation |

`REPLICA_MODE=1`, shared `INTERNAL_TOKEN` (>=16 characters), unique `DB_PATH`,
and `NODE_ID` on every backend. Catalog leader additionally needs
`REPLICA_ROLE=leader`, `CATALOG_PEER_URL`, two `ORDER_REPLICA_URLS`, `FRONTEND_URL`.
Catalog follower uses `REPLICA_ROLE=follower`, `CATALOG_LEADER_URL`.
Both order nodes use `CATALOG_LEADER_URL`. Compose supplies these values.

## Run the integrated Docker profile

From a checkout containing BOTH feature branches, stop the Lab 1 containers first
because host ports overlap. Keep all existing volumes unless deliberately
resetting an isolated disposable test deployment.

```powershell
python tools/lab2_env.py
docker compose --env-file .env.lab2 -f compose.lab2.yaml up --build -d --wait
docker compose --env-file .env.lab2 -f compose.lab2.yaml ps
python tools/lab2_admin.py ready
python client.py info 2
python client.py purchase 2
python client.py info 2
```

lab2_env.py creates a random private .env.lab2 once; Git ignores it. Frontend's
cluster entrypoint exposes callbacks immediately but blocks public requests until
the leader verifies coherence. /health is process liveness; /ready is frontend
startup readiness. The startup thread stops after successful verification; the
write barrier then handles normal updates. Five containers on one PC do not
constitute proof of a separate-machine deployment. For separate hosts, configure
the URLs/ports on a trusted lab network and document the actual topology.

## Recovery and operational limits

If any participant/callback fails, preserve ALL database volumes and restore the
failed service using the same database. Then:

```powershell
python tools/lab2_admin.py recover
python tools/lab2_admin.py ready
```

Alternatively retry the original public request with its SAME Idempotency-Key.
The result is the original receipt and stock is not decremented again. New writes
are refused while a previous journal is unresolved. No automatic failover,
leader election, quorum availability or online empty-replica reseeding is claimed.
Loss of the leader journal requires backup/operator reconciliation. Do not
promote catalog2 independently or delete journals to get around a pending write.

Drain/stop clients and writers before restarting the frontend. Its in-memory gate
has no persistent epoch fencing: an uncoordinated restart in the narrow interval
between begin ACK and leader intent persistence is outside this protocol's
guarantee. Startup readiness improves detection but is not a crash-safe fencing
protocol. Seed/migrate databases only during this quiesced startup procedure.

Direct backend reads are locally snapshot-consistent and block when that local
participant is pending. Global strong consistency is guaranteed for clients
using the single frontend during the supported process lifetime. Internal APIs
use a shared token over a trusted local network; public update endpoints are lab
administration APIs, not an Internet-secured production interface.

## Validation and submission

`python tools/check_backend.py` covers real SQLite databases with in-process REST
delivery and lost-message/restart injection. The barrier is a contract fixture;
it does not substitute for the real frontend or TCP tests. After integration run
`python tools/check_backend.py --http` plus Mohammad's frontend checks. Retained
child logs for HTTP startup failures are in tmp/cluster-http.
See backend_test_output.txt for the original backend-feature checks. The later
combined verification passed 47 checks, and the Docker experiment recorded 600
successful measured requests across both modes. Actual logs, reports and data
are linked from INTEGRATION.md and SUBMISSION.md; these runtime results are
separate from the in-process unit-test evidence.

## Git identity

New backend commits use MosabDawood's GitHub noreply identity, without changing
Mohammad's global Git settings or rewriting existing history. publish_mosab.cmd
uses tools/publish_mosab.py: it verifies authenticated `/user`, repository push
permission, and every new author/committer BEFORE pushing. It then uses that same
verified credential for Git requests. Wrong accounts stop without a push. Tokens
are held in memory and never printed, saved, or passed on a command line.
