# Lab 2: team agreement and Mosab's tasks

This extends Lab 1. Work on feature branches; keep main's Lab 1 runnable.
This document is a proposed integration contract, not evidence that replicas exist.

| Owner | Work | Deliverable |
| --- | --- | --- |
| Mohammad | Single frontend, thread-safe round robin, embedded read cache, authenticated write barrier, frontend tests, benchmark client | feature/lab2-frontend-cache |
| MosabDawood | Two catalog replicas, two order replicas, separate persistent databases, synchronous write replication, backend invalidation callbacks, three added books | feature/lab2-backend-replication |
| Both | Five-service Docker deployment, concurrency/failure integration tests, measured performance, 2–3 page design/report | Review and merge together |

## Message to Mosab (Arabic)

مصعب، الجزء الثاني تكملة للأول. اشتغل على فرع `feature/lab2-backend-replication` من `main`.
أنا بجهز الواجهة والكاش وتوزيع الطلبات؛ المطلوب منك:

1. نسختان من catalog ونسختان من order، وكل نسخة إلها قاعدة بيانات مستقلة ودائمة. ممنوع تشاركوا ملف SQLite بين النسخ.
2. بروتوكول مزامنة لكل كتابة: تعديل المخزون والسعر، الشراء، وسجل الطلبات. لازم القراءات من أي نسخة تعطي نفس البيانات بعد نجاح العملية.
3. قبل أي تعديل على الكاتالوج، اطلب حاجز كتابة من الواجهة حسب العقد أدناه. بعد تثبيت التعديل ومزامنة النسخ، حرر الحاجز. إذا المزامنة فشلت لا تسمح بقراءات قديمة ولا ترجع نجاح.
4. نسق عمليات الكتابة المتزامنة حتى ما يصير بيع زائد أو تضيع تعديلات. اقتراح: قائد واحد للكتابة وتحويل طلبات النسخة الثانية إله، مع بقاء القراءات موزعة.
5. أضف الكتب الثلاثة المذكورة أدناه مع IDs ثابتة؛ اتفقنا مبدئيًا على 5 و6 و7. حدد الموضوع والسعر والمخزون ووثقهم؛ حافظ على الكتب الأربعة القديمة.
6. أضف اختبارات للمزامنة، إعادة التشغيل، انقطاع النسخة الثانية، والمشتريات المتزامنة. قدم مخرجات فعلية، بدون اختلاق أرقام.
7. جهز Docker لخمس خدمات مع قواعد/volumes مستقلة، ومرر إعدادات الواجهة أدناه. ارفع بكوميتات واضحة وافتح PR؛ لا تدمج قبل تجربة الطرفين معًا.

## Books

- `How to finish Project 3 on time`
- `Why theory classes are so hard.`
- `Spring in the Pioneer Valley`

## Frontend settings

`CATALOG_URLS=http://catalog1:5001,http://catalog2:5001`
`ORDER_URLS=http://order1:5002,http://order2:5002`
`CACHE_ENABLED=1`, `INTERNAL_TOKEN=<shared secret at least 16 characters>`.
Use CACHE_ENABLED=0 with the same token for the uncached comparison: the consistency barrier stays active.
Legacy singular CATALOG_URL/ORDER_URL still work, with caching off by default.
Only enable this profile once ALL catalog writes implement the barrier.
Run exactly one frontend process (multiple threads supported); its state is in memory.

## Backend → frontend REST contract

Both endpoints require `Authorization: Bearer <INTERNAL_TOKEN>` and a JSON object
`{"operation_id":"unique-UUID-for-this-write"}`. Use the same ID when retrying a callback.

1. `POST /internal/cache/begin`: **before taking a catalog DB write lock or changing data**.
   A 200 ACK grants exclusive write ownership after current frontend reads drain,
   clears ALL cached search/info entries, and prevents new reads (503 while busy).
   A different concurrent writer gets 409: back off and retry before touching DBs.
   On 503/timeout/unconfirmed begin, do not mutate; retry the SAME ID to resolve
   ownership. A lost ACK can leave the gate closed, which is safe but unavailable.
2. Apply write on the leader and synchronously replicate to the peer. Make writes
   idempotent using operation IDs, including order IDs and purchase requests.
3. `POST /internal/cache/end` with the same ID: only after BOTH catalog replicas
   are durably equal, or after a confirmed rollback that leaves them equal.
   200 reopens reads. Repeated end for the most recently completed ID is accepted.
   Wrong IDs return 409; they cannot release someone else's write.
4. If partial replication or commit outcome is unknown, leave the gate CLOSED,
   return an error, repair/verify replicas, then release. Never unconditionally
   call end in a finally block. Do not auto-expire ownership after a timer.

All cache entries are invalidated conservatively. A frontend read retains its
read admission until the backend response has been copied into its JSON response.
This prevents an old in-flight miss from refilling the cache after a granted begin.
Reads already overlapping a writer may return the old value before begin grants;
reads admitted after end must see the replicated new value.

## Integration rules and limits

- Keep GET /search/<topic>, GET /info/<id>, POST /purchase/<id>, POST /update/<id>
  and existing response schemas. Frontend additionally proxies update for restocks.
- A sale must use the SAME write barrier for its stock update; do not nest begin
  callbacks with different IDs across order and catalog. Let catalog own its write.
  Record the title/price returned by the atomic decrement, not an earlier GET:
  a concurrent price change must not result in charging the wrong snapshot price.
- Preserve HTTP status codes. Frontend does not retry mutations because a lost
  response may mean the sale already committed. Backend must define deduplication
  and crash recovery for sale + order-log consistency; Lab 1 does not provide it.
- Authenticate peer replication endpoints; never expose shared secrets in commits.
- Direct catalog reads bypass the frontend barrier. The strong consistency claim
  here applies to frontend API clients; backend must synchronize direct reads itself.
- Frontend restart loses its gate: stop/drain writers, reconcile replicas, restart
  frontend, and only then resume traffic. Automatic crash-safe recovery needs a
  persisted coordinator/epoch handshake and is NOT implemented in this frontend.
- Do not claim fault-tolerant availability: uncertain writes deliberately block reads.
- Do not merge an enabled cache deployment with the unchanged Lab 1 backend.

## Acceptance checklist (both owners)

- Seven books appear and survive independent replica restarts.
- Catalog/order requests alternate replicas on cache misses / purchases.
- A warm info/search request is HIT; purchase and restock invalidate before writes.
- Reads during an owned write return 503, not stale data; after end the first read
  is MISS with new data, then HIT. Check both replica databases and order logs.
- Race an in-flight cache miss against begin, concurrent purchases against stock,
  and peer failure/unknown outcomes against the read barrier.
- Run the same read + purchase workloads with cache on/off. Report mean latency,
  status counts, invalidation round-trip time, and first-miss-after-write latency.
  Include environment, sample count, raw CSV, plots and real outputs.
- Expand Docker to five services on appropriate separate hosts if required by the
  instructor; five containers on one PC alone do not prove separate-machine runs.
- Submit inline comments, actual outputs, design (2–3 pages), and performance report.
