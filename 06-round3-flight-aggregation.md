# Round 3 — Flight Search Across 20–200 Suppliers

Prompt family:

- Aggregate fares from 20–200 heterogeneous suppliers.
- Suppliers have different protocols, quotas, costs, and SLAs.
- Deduplicate comparable flights and offers.
- Return useful results quickly and stream improvements incrementally.
- Retain responses that arrive after the client-facing deadline.
- Recover from coordinator/connector failure, client reconnect, and cache loss.
- Search data may remain useful for up to one hour.

This is the best single prompt for demonstrating Staff-level backend breadth.

---

# 1. Clarify requirements

## Functional

- Search one-way/round-trip/multi-city itineraries for passenger/cabin criteria.
- Aggregate multiple supplier types: GDS, airline direct, consolidator, cached feed.
- Normalize heterogeneous schemas.
- Deduplicate the same itinerary and comparable fare.
- Return an initial snapshot and incremental updates.
- Paginate/rank the final result.
- Retain late responses for subsequent reads/reconnect.
- Expose supplier/search progress.
- Revalidate a selected offer before booking.

## Nonfunctional

Suggested assumptions:

- 5 million searches/day, 10× peak.
- 20–200 configured suppliers; only a useful subset may be called synchronously.
- Initial cached response p95 under 500 ms.
- Useful live results p95 under 2 seconds.
- Search session/result retention: 1 hour.
- Search API availability: 99.95%.
- Partial results are acceptable; correctness metadata is required.
- No booking from stale search state without revalidation.

Ask whether the interviewer requires all 200 suppliers to be called. If yes, separate user deadline from background completion and explain quota/cost implications.

## Invariants

1. Search cache is not authoritative inventory.
2. A supplier result is applied idempotently and never silently attributed to another search/query.
3. The client can reconnect and rebuild the same ordered result from a durable session.
4. Deduplication merges only truly comparable products.
5. Supplier failure cannot exhaust global resources or block all results.

---

# 2. Capacity

```text
5,000,000 searches/day / 86,400 ≈ 58 average QPS
10× peak ≈ 580 QPS
580 × 200 suppliers = 116,000 downstream requests/sec
```

The downstream fan-out is the dominant cost.

Assume:

- Average 40 suppliers selected per cache miss.
- Aggregated cache hit/coalescing avoids live execution for 70%.

```text
580 × 30% × 40 ≈ 6,960 supplier calls/sec
```

Still material, but manageable only with per-supplier quotas and horizontally scaled connectors.

If one normalized offer is 500 bytes and a search retains 2,000 offers:

```text
~1 MB/search
5M searches/day would be ~5 TB/day if every full search were retained
```

Therefore:

- Coalesce identical searches.
- Store compact normalized offers.
- Retain hot sessions one hour.
- Deduplicate and compress.
- Sample/archive raw payloads according to audit/debug need, not blindly forever.

State which estimate drives which choice:

- Fan-out drives planning, caching, queues, and quotas.
- Session size drives TTL storage and compact event design.
- Hot-route skew drives partition salting or search-key coalescing.

---

# 3. External API

## Create a search session

```http
POST /v1/flight-searches
Idempotency-Key: 9f66...
```

```json
{
  "legs": [
    {
      "origin": "BKK",
      "destination": "NRT",
      "departure_date": "2027-01-20"
    }
  ],
  "passengers": {"adults": 1, "children": 0, "infants": 0},
  "cabin": "ECONOMY",
  "currency": "USD",
  "market": "TH",
  "filters": {"max_stops": 1}
}
```

Response:

```json
{
  "search_id": "fs_123",
  "status": "RUNNING",
  "snapshot_url": "/v1/flight-searches/fs_123/results",
  "events_url": "/v1/flight-searches/fs_123/events",
  "expires_at": "2026-11-29T19:30:00Z",
  "initial_results": [],
  "progress": {
    "cache": "MISS",
    "scheduled_suppliers": 36,
    "completed_suppliers": 0
  }
}
```

An idempotency key is optional for a pure disposable search, but useful to avoid duplicate expensive fan-out when clients retry creation. Bind it to user/partner and request hash.

## Snapshot/final results

```http
GET /v1/flight-searches/{search_id}/results?sort=BEST&limit=100&cursor=...
```

Return:

- Search version.
- Result snapshot version.
- Offers plus provenance/freshness.
- Cursor.
- Supplier completion counts and known failures.
- Whether more late results may arrive.

## Incremental stream

```http
GET /v1/flight-searches/{search_id}/events
Accept: text/event-stream
Last-Event-ID: 417
```

Event types:

```text
snapshot     initial/current result page
upsert       add or improve an offer
remove       invalidate an offer
progress     supplier completion/failure
complete     planned work reached terminal state
expired      session no longer retained
```

Each event has a monotonically increasing per-search sequence. An `upsert` contains a stable offer ID and version, so duplicate transport delivery is harmless.

SSE is a good fit for server-to-client updates over HTTP. WebSocket is reasonable if bidirectional interaction is needed. Long polling is the compatibility fallback.

---

# 4. High-level architecture

```mermaid
flowchart LR
    Client --> Edge[Gateway / Auth / Rate Limit]
    Edge --> SearchAPI[Search Session API]
    SearchAPI --> QueryCache[(Aggregated Search Cache)]
    SearchAPI --> Session[(Durable Session Store)]
    SearchAPI --> Planner[Supplier Planner]

    Planner --> Quota[Supplier Quota + Cost Budgets]
    Planner --> Tasks[(Supplier Task Log / Queue)]
    Tasks --> A[Connector Pool A]
    Tasks --> B[Connector Pool B]
    Tasks --> N[Connector Pools ... N]
    A --> Suppliers[External Suppliers]
    B --> Suppliers
    N --> Suppliers

    A --> Raw[(Raw Response Store)]
    B --> Raw
    N --> Raw
    Raw --> Normalize[Normalize / Validate]
    Normalize --> Results[(Normalized Result Events)]
    Results --> Aggregate[Streaming Aggregator / Deduplicator]
    Aggregate --> Session
    Aggregate --> QueryCache
    Aggregate --> Events[(Per-search Event Log)]

    Events --> Stream[SSE Gateways]
    Stream --> Client
    Session --> SearchAPI
```

Keep the first whiteboard diagram simpler by grouping connector pools. Expand only when asked about failure isolation.

---

# 5. Component responsibilities

## Gateway

- User/partner authentication and authorization.
- Abuse and request-rate limits.
- Request size/shape validation.
- Correlation ID and regional routing.

## Search Session API

- Canonicalizes query and checks policy.
- Coalesces identical in-flight searches where authorization allows.
- Creates durable `search_id`.
- Returns cached snapshot immediately when fresh enough.
- Does not hold an HTTP request open while all suppliers finish.

## Supplier Planner

- Chooses suppliers and waves based on coverage, latency, price quality, quota, cost, and cache age.
- Assigns deadlines and priorities.
- Reserves quota.
- Distinguishes user-deadline tasks from background-refresh tasks.

## Task log/queue

- Durable at-least-once work dispatch.
- Partition key should preserve needed ordering without sending a hot search to one overloaded partition. Supplier tasks are independent, so a composite such as hash of `(supplier_id, search_id)` is reasonable.
- Priority classes prevent low-value background refresh from starving interactive searches.

## Connector pools

Isolate by supplier or supplier class when behavior differs materially:

- Protocol/auth/signing.
- Connection pooling.
- Request translation.
- Per-supplier timeout, retry, quota, circuit breaker, and bulkhead.
- Response validation and error classification.
- Stable supplier request/idempotency ID where supported.

## Raw response store

Useful for:

- Audit/disputes.
- Parser debugging.
- Reprocessing after normalization bugs.

Apply strict retention, encryption, and PII controls. It need not be on the search read path.

## Normalizer

- Converts currencies/time zones/airport codes.
- Validates schema and impossible values.
- Produces canonical itinerary and fare attributes.
- Preserves supplier provenance and raw reference.
- Versions normalization logic.

## Aggregator/deduplicator

- Consumes normalized result events idempotently.
- Maintains per-search offer state.
- Emits deterministic `upsert/remove` events.
- Produces ranked snapshots.

## Session/event stores

- Durable enough for process loss and reconnect.
- Search TTL one hour.
- Event sequence supports `Last-Event-ID`.
- Could use Redis for hot state plus a durable log/database for recovery. Redis alone is insufficient if cache loss must be recoverable.

## SSE gateway

- Stateless except for client connections and offsets.
- Reads durable session events.
- Can reconnect to another pod without losing result state.
- Applies backpressure/disconnect policy for slow clients.

---

# 6. Canonicalization and cache key

Include every result-affecting dimension:

```text
schema/config version
market and sales channel
ordered legs: origin, destination, local travel date
passenger types and ages
cabin
currency
membership/eligibility
normalized filters
supplier-set/planner policy version, where required
```

Canonicalization examples:

- Uppercase IATA codes.
- Sort unordered filters.
- Preserve leg order.
- Interpret travel date in airport-local semantics.
- Do not use user ID unless prices are genuinely personalized; use a stable eligibility segment/token instead.

Coalescing/security:

- Two authorized requests may share supplier work and a base result.
- Apply user/partner-specific pricing/visibility after the shared layer where possible.
- Never share negotiated/private fares across an unauthorized boundary.

---

# 7. Deduplication

This is more subtle than “same flight number.”

## Canonical itinerary identity

Use the ordered segment sequence:

```text
marketing carrier
marketing flight number
operating carrier when product differs
origin and destination
scheduled departure/arrival UTC
service date
equipment/connection details only if they change the product contract
```

Code shares require care: two suppliers may expose the same physical flight under different marketing flight numbers. Depending on product requirements, show them as distinct branded products while linking a common physical itinerary.

## Comparable offer identity

An offer is comparable only when these match:

- Canonical itinerary.
- Cabin and booking/fare class semantics.
- Baggage.
- Refund/change conditions.
- Included ancillaries.
- Passenger mix.
- Point of sale/currency/tax inclusion.

Key:

```text
itinerary_key + fare_terms_key + passenger_mix + normalized_currency
```

Keep a list of supplier alternatives under the comparable group. The “winner” may be lowest comparable total, but ranking may also include reliability, terms, and commission. Do not discard provenance.

## Idempotent update

Supplier event identity:

```text
(search_id, supplier_id, supplier_request_id, response_version/item_key)
```

Apply only a newer supplier version/observation. Aggregated offer IDs are stable hashes/IDs independent of arrival order. If a cheaper equivalent offer arrives, emit an `upsert` to the same group with a higher version.

## Currency

- Preserve source amount/currency.
- Normalize using a versioned FX rate and rounding policy.
- Pin the rate/version in the result.
- Avoid comparing values normalized with incompatible tax/fee semantics.

---

# 8. Critical flows

## Search sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Search API
    participant S as Session Store
    participant P as Supplier Planner
    participant Q as Task Queue
    participant X as Connector
    participant V as Supplier
    participant R as Durable Result Log
    participant G as Aggregator
    participant E as SSE Gateway

    C->>A: POST /flight-searches
    A->>S: Create durable session
    A->>P: Plan suppliers under quota/deadline
    P->>Q: Publish supplier tasks
    A-->>C: search_id + cached snapshot
    C->>E: GET /events
    Q->>X: Deliver task
    X->>V: Search with supplier timeout
    V-->>X: Result
    X->>R: Durable result append with task identity
    X-->>Q: Ack task only after append
    R->>G: Normalized result event
    G->>S: Idempotent state update + sequence
    G-->>E: Upsert/progress event
    E-->>C: SSE event
```

## Initial search

1. Gateway authenticates and rate-limits.
2. Search API validates and canonicalizes.
3. It looks up a fresh aggregated snapshot.
4. On hit, it creates/reuses a session and immediately returns results.
5. If refresh is useful, planner schedules background/live supplier tasks.
6. On miss, session is durably created before task publication.
7. Planner reserves supplier quota and publishes tasks.
8. Connector workers call suppliers in parallel.
9. Responses are durably recorded, normalized, and emitted.
10. Aggregator idempotently updates session and appends sequenced events.
11. SSE gateway streams events; snapshot API serves current state.

## Late supplier response

1. Client-facing deadline passes, but the task's business lifetime may remain up to one hour.
2. Supplier response arrives and is checked against session expiry/query identity.
3. Normalized result is persisted.
4. Aggregator updates the durable session and shared cache.
5. Connected clients receive an update; disconnected clients see it on reconnect/read.
6. If the result arrives after session expiry, discard or use only for a broader reusable cache according to policy.

This distinction between **HTTP deadline** and **task lifetime** is a key Staff signal.

## Client reconnect

1. Client reconnects with `Last-Event-ID`.
2. Any SSE gateway authenticates access to `search_id`.
3. Gateway reads events after that sequence.
4. If the event retention window no longer contains the offset but the session exists, atomically read `(current_snapshot, high_watermark)` from session state.
5. Send a `reset/snapshot` event whose event ID is that high watermark, then replay/tail the durable event log from `high_watermark + 1`. An event arriving during snapshot delivery is therefore replayed rather than lost.
6. If the session expired, return `410 Gone` and require a new search.

---

# 9. Supplier deadlines, retries, and partial results

Set:

- Total useful-result deadline, for example 2 seconds.
- Per-supplier connect/read timeout based on observed SLA.
- Longer background deadline only where late data is useful.

Retry only:

- Transient connection failures, `429`, or selected `5xx`.
- Within remaining task deadline/quota.
- With backoff and jitter.
- With the same supplier request/idempotency ID if supported.

Do not retry:

- Invalid request/auth/schema.
- Deadline-expired work.
- Expensive calls whose result no longer has value.
- Ambiguous mutating calls without idempotency/status lookup. Search calls are normally safe.

Return explicit completeness:

```json
{
  "status": "PARTIAL",
  "completed_suppliers": 31,
  "scheduled_suppliers": 36,
  "failed_suppliers": 2,
  "pending_suppliers": 3,
  "results_as_of": "..."
}
```

Do not make users wait several minutes for the slowest supplier. Optimize time to useful result; retain late improvements.

---

# 10. Failure and recovery deep dives

## Connector pod fails mid-call

- Supplier task remains unacknowledged.
- Queue redelivers after visibility/consumer timeout.
- Connector reuses stable request identity where possible.
- Search responses are idempotently keyed; duplicate result is harmless.
- If the first call still completes remotely, duplicate search reads are normally acceptable but quota cost should be observed.

If the connector receives a response and crashes:

- Persist raw/normalized result before acknowledging the task.
- On redelivery, deduplication prevents duplicate user events.

## Search coordinator/API pod fails

- Session was written before task publication.
- Use outbox/transactional publication or a task-repair scanner so a committed session cannot be left with no tasks.
- Another API pod serves reads from durable state.
- No in-memory list is the sole owner of the search.

## Aggregator pod fails

- Result event remains unacknowledged and redelivers.
- Per-search state is in a durable/state-store checkpoint.
- Event identity/version makes application idempotent.
- Event output is persisted atomically with state or through an outbox.

## SSE gateway fails

- Client reconnects elsewhere using `Last-Event-ID`.
- Gateway does not own supplier work.
- Durable event log/session enables replay.

## Redis/cache loss

Do not say “we warm the cache” without a source:

- Durable search event/session store is the recovery source for active sessions.
- Rebuild the current snapshot by replaying compact per-search events or reading stored normalized offers.
- Apply admission control while hit rate is low.
- Prioritize interactive/hot keys.
- Supplier calls are not automatically reissued for every lost key; use existing durable responses when fresh.
- If only Redis held state, acknowledge that active sessions are lost and redesign if the requirement demands recovery.

## Queue unavailable

- Existing cached/session results remain readable.
- Search creation can return cached-only results or fail explicitly based on product policy.
- Outbox/task scanner publishes after recovery.
- Do not accept a search as live unless durable scheduling is guaranteed.

## Supplier sends corrupt schema

- Connector validates and quarantines response.
- Open supplier-specific circuit/kill switch if widespread.
- Preserve a secured raw sample.
- Alert the supplier owner.
- Other suppliers continue.

## Hot route/date

- In-flight request coalescing turns thousands of identical searches into one supplier plan.
- Cache popular result.
- Protect the single-flight coordinator from a hot key with partitioned ownership/lease and bounded waiters.
- Fan out the resulting events to sessions rather than duplicate supplier calls.

---

# 11. Partitioning and storage

## Session store

Key by `search_id`; index by canonical query hash only for coalescing/cache lookup.

Avoid putting every popular query's updates on one physical partition. Options:

- Session IDs distribute naturally.
- Shared supplier work writes to a reusable query result, then fan-outs lightweight references/versions to sessions.
- If one query result itself is huge/hot, bucket offer groups by hash and maintain a small search manifest.

## Result event topic

Ordering is needed per search/offer, not globally. Partition by `search_id` is simplest, but a single massive search can be hot. At this prompt's normal result size it is acceptable. If not, partition by `(search_id, offer_bucket)` and make final ranking mergeable.

## Datastores

One reasonable implementation:

- Redis: hot snapshots, leases, request coalescing, one-hour TTL.
- Kafka/Pulsar: supplier tasks and normalized result events.
- Relational/distributed KV: durable session metadata/idempotency.
- Object store: raw supplier payload with short controlled retention.
- Search/document/wide-column store: durable normalized offers if session volume warrants.

Technology choice follows access patterns; the interview answer need not insist on specific vendors.

---

# 12. Ranking

Separate deduplication from ranking.

Ranking inputs may include:

- Comparable total price.
- Duration/stops.
- Fare flexibility/baggage.
- Supplier/booking reliability.
- User preferences.
- Business value.

Requirements:

- Deterministic tie-breaker for stable pagination.
- Versioned ranking model/policy.
- Do not let a late result reorder every page invisibly; snapshot/cursor pins a result version.
- Explain sponsored/business ranking where required.

For incremental UI, send upserts and let the client display a controlled reordering policy; avoid a constantly jumping list.

---

# 13. Security and privacy

- Authenticate user/partner and authorize session ownership.
- Use unguessable search IDs plus authorization; opacity alone is not access control.
- Minimize passenger information in search; ages may be required, names usually are not.
- Supplier credentials in a secret manager with rotation.
- Egress allowlists and signed requests where needed.
- Validate supplier payloads as untrusted input.
- Protect negotiated fare visibility by partner/market.
- Rate-limit scraping and bot traffic.
- Encrypt raw payloads and apply retention.

---

# 14. Observability and SLOs

## User experience

- Search-create availability/error rate.
- Time to first result.
- Time to N useful results.
- Time to stable/top result.
- Initial and one-hour completeness.
- Stale/partial search rate.
- Stream disconnect and resume success.

## Supplier

- Request rate, quota, cost.
- Connect/read p50/p95/p99.
- Success, timeout, throttle, schema error.
- Circuit state and concurrency.
- Result yield, uniqueness, competitiveness, conversion contribution.

## Pipeline

- Queue age and task deadline misses.
- Normalization/DLQ rate.
- Aggregator lag and duplicate/out-of-order events.
- Active sessions and bytes/session.
- Cache hit/coalescing rate and rebuild progress.

## Correctness

- Dedup group merge/split anomaly.
- Currency/tax validation failures.
- Search offer versus booking revalidation mismatch.
- Late-result application after expiry.

Example SLOs:

- 99.95% search-session creation availability.
- 95% of requests receive a result snapshot in 500 ms.
- 99% receive at least N useful results in 2 seconds where coverage exists.
- 99.9% reconnect from a retained offset succeeds.

---

# 15. Testing and rollout

- Connector contract suite run against every supplier adapter.
- Recorded payload fixtures, malformed payloads, and schema drift.
- Dedup property tests independent of arrival order.
- Event duplicate/reorder/replay tests.
- SSE resume and snapshot fallback tests.
- Deadline tests with fast, slow, hung, throttled, and failing suppliers.
- Cache-loss recovery at realistic active-session volume.
- Queue/aggregator/SSE pod termination during load.
- Hot-key/coalescing load test.
- Shadow planner before changing supplier selection.
- Canary suppliers/markets and compare coverage, latency, call cost, and booking conversion.

---

# 16. Trade-offs and evolution

## Simple version

- Synchronous parallel calls to 20 suppliers.
- Redis cache.
- Return one response by a 2-second deadline.

Good for low scale, but late responses and process loss are discarded.

## Target version

- Durable asynchronous search session.
- Supplier planner and connector isolation.
- Event-driven normalization/aggregation.
- SSE plus snapshot API.
- Durable replay and one-hour retention.

Costs:

- More state, queues, and operational complexity.
- Eventual result consistency.
- Need for session lifecycle and backpressure.

Recommendation:

> Start with a session resource and durable task/result identity even if the first implementation has fewer services. Those contracts preserve an evolution path. Split connectors and aggregation as supplier count, failure isolation, and throughput require it.

---

# 17. Two-minute final summary

> I would model search as a one-hour durable session rather than one synchronous request. The API returns cached results immediately, while a planner selects suppliers under quota, cost, and deadline constraints. Connector pools isolate supplier protocols and failures; responses are durably normalized and applied idempotently to per-search state. Clients receive sequenced SSE upserts and can reconnect with `Last-Event-ID`; late supplier results update the session and shared cache. Deduplication uses the full itinerary plus fare terms, not flight number alone, and booking always revalidates authoritative price and inventory. The key operational controls are request coalescing, per-supplier bulkheads, durable replay, cache recovery, and metrics for time-to-useful-result, completeness, cost, and booking mismatch.

