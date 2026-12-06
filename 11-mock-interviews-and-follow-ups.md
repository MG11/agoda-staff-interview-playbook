# Mock Interviews and Follow-Up Answers

Use a timer and speak while drawing. Do not read the model answer during the mock.

## Beginner entry: rehearse reasoning, not a vocabulary list

On your first pass choose Mock A only: Palm Hotel downloads its booking changes.
On the next pass choose Mock C: Agoda searches external flight suppliers. These
are different directions of integration, not successive stages of one design.
The prompts here combine reported themes with practice constraints; use
[the question map](01-research-and-question-map.md) and [dated audit](14-browser-source-audit.md)
to check which details are reported. Model answers are recommendations, not official grading.

Run a mock, score the rubric, and redo the weakest five minutes. A score of 2 means
you explained the decision and its consequence, not that you mentioned the term.
Use this follow-up pattern: **direct answer → underlying concept → concrete failure
example → trade-off/test**. If you cannot explain the example, reread the linked chapter.

Quick translations: a **projection** is a serving copy; **SSE** is one-way server
events over HTTP; **fencing** rejects a stale owner's work; a **saga** is a durable
multi-step workflow with recovery/compensation; a **ledger** records money movements.
“Unknown” means a remote effect may exist, not that the operation definitely failed.
Do not use DSA/LLD templates for these HLD mocks unless the interviewer changes the task.

Resources by mock: [supplier platform](03-round2-supplier-platform.md) for A/B,
[flight aggregation](06-round3-flight-aggregation.md) for C,
[booking and flash sales](07-round3-booking-and-flash-sales.md) for D, and
[payment/orchestration](08-round3-payments-and-orchestration.md) for E.
The [audited technical index](sources.md#technical-and-regulatory-references--december-3-2026-review)
links Kafka, saga, fencing, and provider documentation behind these mechanisms;
none is evidence that a particular technology is mandatory in the interview.

---

# 1. Self-evaluation rubric

Score 0–2 per item:

| Area | 0 | 1 | 2 |
| --- | --- | --- | --- |
| Clarification | Assumed everything | Asked generic questions | Identified the few requirements that change design |
| Invariant/source of truth | Missing | Mentioned | Drove architecture and failure behavior |
| Capacity | None | Arithmetic without impact | Estimates eliminated bad choices |
| API/data model | Vague | Main endpoints/entities | Precise idempotency, pagination, state, indexes |
| Architecture | Technology list | Reasonable boxes | Clear ownership, boundaries, evolution |
| Correctness | Hand-waved | Happy path | Races, duplicates, unknowns, reconciliation |
| Failure/recovery | “Retry” | Some failures | Deadlines, backpressure, replay, cache/region recovery |
| Scale | “Horizontal” | Partition mentioned | Key, skew, hot partition, rebalancing threshold |
| Security | Auth only | Auth and encryption | Tenant isolation, trust boundaries, abuse, audit |
| Testing/operations | Unit/load | Several layers | Invariant-based tests, rollout, SLOs, runbooks |
| Trade-offs | None | Alternatives listed | Recommendation, cost, rejected option, migration |
| Communication | Meandering | Understandable | Prioritized, time-boxed, interviewer-aligned |

Target: 20+ out of 24 with no zero in invariant, correctness, or failure/recovery.

---

# 2. Mock A — Round 2 supplier bookings API

## Prompt

> External suppliers retrieve their bookings. The current design is Supplier -> External API -> Internal Booking API -> transactional database, using `POST /getBookings`. There are 10–20 suppliers and about 100 requests/minute. Improve the API and architecture. Discuss filters, incremental sync, auth, rate limiting, caching, replicas, sharding, and production tests. Then review supplier-specific code.

## Expected first five minutes

Ask:

- Is 100 requests/minute total or per supplier, and what are burst/page sizes?
- Required change freshness and retention?
- Does each supplier see only its bookings and which PII?
- Are cancellations/deletions required?
- May clients receive duplicate changes?

State:

- The booking OLTP database is authoritative.
- External reads must not affect checkout.
- At-least-once, replayable incremental sync is acceptable; no lost changes.
- Request scale alone does not justify sharding.

## Strong answer outline

1. Replace `POST /getBookings` with tenant-derived `GET /v1/bookings` or `GET /v1/booking-changes`.
2. OAuth client credentials plus mTLS, scopes, supplier derived from token.
3. Keyset cursor for snapshot reads; the change feed pages by commit-ordered `feed_seq` with a closed `watermark_feed_seq`; bounded ranges, explicit tombstones and freshness.
4. Immediate mitigation: external stateless API reads monitored replica.
5. Target: outbox/CDC -> change log -> supplier-safe projection/read store.
6. Index `(supplier_id, updated_at, booking_id)` and check-in variant for snapshot reads; `UNIQUE(supplier_id, feed_seq)` for the change feed.
7. Per-supplier and global token buckets only for per-second smoothing, a per-supplier concurrency cap, and query cost/range limits. A contractual daily quota is an atomic counter per `(supplier_id, billing_day)` (contract timezone, reserve → commit/release, leased chunks), not a token bucket, which can admit `B + r·T` calls per window.
8. Cache only measured common reads/config; tenant-safe keys; TTL/jitter/single-flight.
9. Multi-AZ, replica-lag policy, no sharding until data/skew/recovery thresholds.
10. Unit/component/contract/E2E/load/resilience/security plus shadow/canary/reconciliation.
11. Code review in severity order: tenant key, exception-as-empty, timeout, TTL units, DI, strategy registry.

**Interviewer checkpoint:** After the API contract, pause: "Is at-least-once delivery with `(booking_id, version)` dedupe acceptable to suppliers, or do any need snapshot exports?"

## Follow-ups

### Why not query the primary?

It couples external availability/load to checkout writes. Even low QPS can issue expensive ranges or retry during incidents. Use a replica as a quick isolation step and a dedicated CDC projection for a stable external schema/failure boundary.

**Concept/example:** workload isolation means separating resources, not merely URL paths.
Palm's month-long export may consume DB I/O needed for checkout. A replica helps,
but lag and primary failover remain coupled; test a large export during checkout load.

### Why not cache everything for one hour?

Bookings are stateful and external clients need incremental freshness. High-cardinality cursor queries have low reuse, and an hour may violate cancellation/change requirements. Cache only where measured and expose age.

**Concept/example:** TTL is cache retention policy, not permission to hide a cancellation.
B88 cancelled five minutes ago must meet the agreed freshness contract even if a page
was cached earlier. Shorter TTL reduces staleness but raises source load; measure reuse and age.

### Why cursor instead of offset?

Offset scans become expensive and insert/delete/update causes skip/duplication. A signed keyset cursor on a unique order seeks through an index and binds the snapshot/filter/tenant.

**Concept/example:** offset says “skip N rows”; keyset says “continue after this ordered key.”
Deleting a row before page two shifts offsets. Keyset avoids that shift, but a mutable
list still is not an immutable change feed; test interleaved updates and bind cursor identity.

### How do you avoid missing an update while paging?

Page by `feed_seq`, a contiguous per-supplier sequence that a single serial projector assigns in CDC commit order—never by an insert-time sequence: if A gets 101 and B gets 102 but B commits first, a reader that checkpoints 102 never sees 101. `watermark_feed_seq` is a closed watermark (nothing at or below it can appear later). Delivery is at-least-once; clients dedupe by `(booking_id, version)`. Tombstones are explicit.

**Concept/example:** a closed watermark is a promise about completeness, not just the
largest number currently visible. Palm durably applies a page before advancing its
checkpoint; a crash then may replay duplicates, which is safer than missing B88's cancellation.

### Read replica or CDC?

Replica is a pragmatic short-term protection at this scale. CDC projection is the long-term external contract because it removes schema and failure coupling and supports replay/redaction. The trade-off is eventual consistency and operational complexity.

**Concept/example:** a replica copies the booking schema; a projection intentionally
publishes only partner-safe fields. A checkout column rename need not change the
partner contract. Validate snapshot-to-log handoff and rebuilds before replacing the simpler replica.

### When would you shard?

When measured storage/IO/recovery/noisy-neighbor or residency limits exceed one cluster—not because 100 requests/minute sounds “distributed.” Partition history first; shard by supplier if the access pattern and skew support it.

**Concept/example:** partitioning organizes data; sharding distributes it across owners.
One very large hotel can still overload a supplier-key shard. Measure hottest-tenant
load and restore time; cross-shard operations and rebalancing are real added costs.

---

# 3. Mock B — Round 2 vendor search valid for one hour

## Prompt

> A search service calls multiple vendors, aggregates and stores results, and returns them. Results are valid for one hour. Improve it and review Java code with `if vendor == A ... else if B`.

## Strong answer outline

1. Clarify hard TTL versus stale policy, partial results, vendor quotas/cost, and booking revalidation.
2. Canonical key includes route/property, dates, occupancy/passengers, currency, market, eligibility, filters, and config version.
3. Redis hot cache plus durable snapshots with `fetched_at/fresh_until/stale_until`.
4. TTL jitter and single-flight; stale-while-revalidate; do not cache transient error as empty.
5. Fan out in parallel with a total deadline, per-vendor timeout/quota/bulkhead/circuit.
6. Return completeness and data age.
7. Connector strategy interface owns auth/protocol/normalization; orchestrator owns planning/aggregation/cache.
8. Preserve raw provenance and normalized comparable products.
9. Booking always revalidates.
10. Test expiry boundaries, stampede, partial failure, cache loss, and connector contracts.

**Interviewer checkpoint:** After the cache key and freshness policy, pause: "When vendors fail, may we serve labeled stale results within the hour, or is strict freshness required?"

## Follow-ups

### What happens when every vendor is down?

Return the last snapshot only within a product-approved stale window and label age/completeness; otherwise return explicit unavailability. Never present it as confirmed inventory.

**Concept/example:** fallback is a business policy, not an automatic cache feature.
A 70-minute-old offer violates a strict one-hour validity limit even during outage.
Test that boundary; availability cannot silently override freshness or booking correctness.

### How do you stop a cache stampede?

TTL jitter, per-key single-flight lease, stale-while-revalidate, proactive refresh of hot keys, and global/per-supplier refresh limits.

**Concept/example:** a stampede is many misses triggering the same expensive work.
If 1,000 users request one expired route, single-flight shares a bounded refresh;
jitter spreads different keys' expiries. A lease alone needs stale-owner protection;
stale-while-revalidate is optional when strict freshness forbids stale serving.

### Why persist results if Redis has a one-hour TTL?

Recovery, late/reconnect reads, auditing/debugging, analytics, and stale fallback. Redis is an acceleration layer, not necessarily the only source for an active search.

**Concept/example:** cache expiry evicts a fast copy; durable retention preserves needed
session history. Persist only what requirements justify, with retention/privacy limits.
Do not use “durable” to mean offers stay bookable forever; validity still expires.

---

# 4. Mock C — Round 3 flight aggregation

## Prompt

> Design flight search across 20–200 external suppliers with different SLAs. Deduplicate, stream incremental results quickly, retain late responses, and recover from connector/coordinator failure and client reconnect. Results are useful for one hour.

## Required whiteboard

```text
Gateway -> Search Session API -> cache/session
                         -> planner/quota -> durable task queue
                                             -> connector pools -> suppliers
supplier responses -> normalize -> result log -> aggregator -> session/event log
                                                        -> SSE gateway -> client
```

### Read this whiteboard as scheduling plus result delivery

The gateway authenticates; the session API gives the search a stable identity.
Cache/session is the fast read path, not the only durable state. The planner chooses
supplier work and reserves quotas; the durable queue retains unfinished tasks.
Connector pools isolate protocols and concurrency while suppliers remain external dependencies.
Normalization makes products comparable; the result log retains accepted responses;
the aggregator merges them into resumable session events. SSE delivers updates to the client.

**Happy path:** create session → enqueue tasks → persist normalized supplier result
→ aggregate/persist sequenced update → stream it. **Failure path:** connector or
aggregator crashes → redeliver durable work → dedupe by identity/version → replay
session events after reconnect. A client deadline does not delete useful background work.
The ASCII arrows describe logical movement, not atomic transactions or a promise
that every arrow is synchronous; explain persist/ack and outbox boundaries explicitly.

## Deep dives to volunteer

1. Naive 200-way fan-out and how planner/cache/coalescing reduce it.
2. Canonical itinerary plus fare-terms deduplication.
3. Durable per-search sequence and `Last-Event-ID`.
4. User deadline versus one-hour background task lifetime.
5. Persist-before-ack and idempotent replay after pod failure.
6. Cache rebuild from durable result/session events.

**Interviewer checkpoint:** After the whiteboard, pause: "Should I deep-dive durable late results and SSE resume, or supplier planning and cost first?"

## Follow-ups

### Why SSE?

Server-to-client updates fit one-way HTTP streaming, reconnect semantics, and browser/proxy support. WebSocket is unnecessary unless bidirectional low-latency interaction is needed.

**Concept/example:** SSE pushes offer updates while booking commands use ordinary HTTP.
It carries sequenced event IDs, but does not itself durably store them. Test reconnect
and proxy buffering; WebSocket may be justified for actual bidirectional interaction.

### What if an SSE pod dies?

It owns only the connection. The client reconnects with `Last-Event-ID`; another pod reads sequenced events or sends a fresh snapshot.

**Concept/example:** separate connection lifetime from session lifetime. The pod can die
after event 42 without erasing search state. Snapshot and replay need a consistent
high watermark to avoid a gap; expired retention requires a documented resnapshot path.

### What if the aggregator dies after updating state but before acknowledging?

The input redelivers. Event ID/version makes state application idempotent. State plus output event must be atomic locally or use an outbox.

**Concept/example:** acknowledging before durable commit can lose results; acknowledging
after commit can redeliver. Choose persist-before-ack and tolerate duplicates.
Test crashes on both sides of commit, including state updated but output not yet published.

### What if Redis loses every active search?

Rehydrate hot sessions from the durable event/result store and throttle new work while hit rate recovers. If Redis was the only state, the requirement is not met; redesign rather than hand-wave “warm cache.”

**Concept/example:** recovery load is itself a workload. Rebuilding every search at once
can overwhelm the durable store and suppliers. Prioritize active sessions, limit
rebuild concurrency, and measure warm-up time rather than repeating all supplier calls blindly.

### How do you deduplicate code shares?

Separate physical itinerary identity from marketed product. Comparable offers require itinerary, cabin/fare terms, baggage/refund/change, passenger mix, taxes, and currency—not flight number alone.

**Concept/example:** two marketing flight numbers can refer to one aircraft journey,
while refundable and nonrefundable fares are different products. Group itinerary
identity separately from fare equivalence; test that cheaper but unlike terms are not discarded.

### Do you call all 200 suppliers?

Only if the requirement insists. Otherwise a planner selects by coverage, latency, quality, quota, cost, and cache age, possibly in waves. If all must run, return partial by the user deadline and continue valuable work in the background.

**Concept/example:** fan-out multiplies downstream load and exposes slow-tail latency.
200 × 580 incoming QPS can mean 116,000 downstream calls/s before caching.
Selecting fewer suppliers reduces cost but may lose coverage; measure useful results and disclose completeness.

---

# 5. Mock D — Round 3 concert/flash-sale booking

## Prompt

> Design ticket booking for a high-traffic event with assigned seats and general admission. Millions arrive at sale opening. Prevent overselling and handle payment.

## Strong answer outline

1. Invariant: no confirmed seat/capacity above inventory.
2. CDN/cache reads and waiting room before booking path.
3. Signed event/account admission token.
4. Assigned seats: transaction/conditional update `AVAILABLE -> HELD`.
5. General admission: atomic count; allocation buckets only when one row is hot.
6. Expiring hold; never lock DB during payment.
7. Durable order/payment saga and idempotency.
8. Confirm only after capture succeeds (or use an immediate sale). Capture unknown -> seat stays `PAYMENT_UNKNOWN`, hold extended, webhook/status/reconciliation; capture failed -> void the authorization and release the seat.
9. Event home region plus fencing; partition by event/section.
10. Tests prove exactly one winner and capacity invariant under race/failover.

**Interviewer checkpoint:** After the hold flow, pause: "Should I deep-dive the assigned-seat race or the hot general-admission counter next?"

## Follow-ups

### Why not use Redis locks?

Lease expiry/network pauses can create competing owners. Redis can optimize contention, but authoritative conditional inventory transition must enforce correctness.

**Concept/example:** a lock lease may expire while its first owner is paused.
Both owners can then act; a database conditional transition or fencing at the actual
write boundary must reject stale ownership. Test two competing claimants, not just lock acquisition.

### How do two users see the same seat available?

That is acceptable because read availability is advisory. Their hold transactions race; one commits, the other gets conflict.

**Concept/example:** viewing is not reserving. Two users can see seat A1 green, but only
one `AVAILABLE → HELD` conditional write succeeds. The losing user gets a clear conflict;
slightly stale reads improve scale without weakening authoritative ownership.

### How do you scale one general-admission counter?

First meter demand so the counter sees bounded attempts. If still hot, allocate non-overlapping hard-cap buckets to partition owners; the allocator never issues more total capacity.

**Concept/example:** buckets distribute exclusive inventory rights, not approximate
analytics counters. For 100 tickets, allocate 40 + 60, never 100 to each owner.
Reassigning unused capacity requires fencing; more throughput costs allocation/recovery complexity.

### What if payment succeeds after hold expiry?

Use a `PAYMENT_PENDING` transition before the call, with a `payment_deadline_at` and a scanner. If still ambiguous, reconcile: confirm if inventory remains owned, otherwise void/refund and surface processing status.

**Concept/example:** payment and hold expiry race across different systems. Protect
ownership while payment is unresolved; do not sell the seat twice or silently lose
money. Test late success after timeout and verify confirmation or tracked compensation.

---

# 6. Mock E — Round 3 payment gateway/orchestration

## Prompt

> Design a payment gateway for 10M DAU. Integrate external PSPs, handle partial failures, split money among parties, and reconcile.

## Strong answer outline

1. Clarify authorize/capture policy and its owner, merchant-of-record, methods, PCI, currencies.
2. Payment state: monotonic money states (`INITIATED → AUTHORIZED → CAPTURED → PARTIALLY_REFUNDED → REFUNDED`), separate operation attempts whose `UNKNOWN` goes to reconciliation, and an orthogonal review hold.
3. `POST /payments` with an `Idempotency-Key` bound to a canonical request hash: `400 IDEMPOTENCY_KEY_MISSING`, `422 IDEMPOTENCY_KEY_REUSED`, `409 REQUEST_IN_PROGRESS` (+ `Retry-After`); a completed retry replays the stored response; per-operation provider keys.
4. Durable attempt before provider call; stable downstream key.
5. PSP adapter/router with explicit failover constraints.
6. Payment DB plus immutable double-entry ledger plus outbox.
7. Signed/deduplicated provider webhooks.
8. Operational, transaction, and settlement reconciliation.
9. One customer charge plus internal ledger splits and async payouts where possible.
10. Security/tokenization, multi-AZ/home partition, dashboards for unknown/reconciliation.

**Interviewer checkpoint:** After the state machine, pause: "Are we merchant of record, and is capture immediate or delayed until fulfillment?"

## Follow-ups

### Can Kafka make payment exactly once?

No. Transport may redeliver. Exactly-one business effect comes from stable operation identity, unique constraints/inbox, and conditional state/ledger posting.

**Concept/example:** Kafka's transaction scope does not include an external card charge.
A duplicated `CAPTURE` message must reuse the same unresolved attempt identity and
avoid duplicate ledger posting. Test message replay and provider-response loss separately.

### PSP times out. Do you route to another?

Not if the first authorization may have succeeded. Mark unknown, query/status/reconcile using the same reference. Routing to another can double charge.

**Concept/example:** timeout describes what the caller observed, not what the PSP did.
PSP A may have authorized before its response was lost. Failover is safe only after
definite rejection or an established safe protocol; delayed resolution trades speed for money safety.

### How do you make splits atomic?

Post all internal split ledger entries in one local transaction after the customer charge. External payouts are idempotent, asynchronous, and reconciled. There is no global rollback across banks/vendors.

**Concept/example:** a 100-unit charge can allocate 80 to a seller and 20 to fees in
one balanced local posting. A bank payout can still fail later; retry/compensate its
own operation and track settlement. Local accounting atomicity is not simultaneous external settlement.

### Payment succeeds but order confirmation fails?

Workflow remains durable. Retry confirmation if idempotent; otherwise determine authoritative outcome. Void/refund through a compensation and track it to terminal state.

**Concept/example:** a saga records completed steps so a crash does not erase recovery
intent. A refund is a new money movement, not deleting the original charge.
Test failed compensation and escalation; “send refund request” is not proof the refund settled.

---

# 7. Prompt-by-prompt answer index

This section gives the distinctive answer for every supplied question.

## Round 2

### Supplier bookings API review and production testing

Use tenant-derived GET/change-feed, signed cursor, CDC projection, modest-scale no-premature-sharding judgment, hierarchical quotas, and the full test/release plan in `03-round2-supplier-platform.md` and `10-production-testing-observability.md`.

### Flight search and booking platform review

Separate cached search from authoritative booking. Fix HTTP contracts, isolate suppliers with strategies, reprice/create hold, use booking idempotency, represent unknown supplier/payment state, and reconcile.

### Improve a vendor search service

Canonical one-hour cache key, persistent snapshot, TTL jitter/single-flight/stale policy, parallel bounded fan-out, vendor connectors, completeness metadata, and booking revalidation.

### Flight pricing for external vendors

Create immutable versioned quotes. Deterministic policy, decimal money, taxes/fees, partner scopes, explicit fairness attributes, audit/explanation, guardrails, and revalidation.

### Flight search with metered vendor APIs

Do not fan out blindly. Use cache/coalescing, supplier value/cost planner, quota reservations, waves, adaptive refresh, and cost-per-booking metrics.

### Pricing rules system

Separate control/data planes. Constrained typed DSL, immutable versioned rulesets, explicit priority/stacking, static conflict checks, simulation, canary, in-memory compiled evaluation, and rollback.

### Price tracking and comparison

Adaptive vendor ingestion, raw plus normalized observations, entity/variant matching, time-series aggregates, threshold-crossing alerts, stale/outage semantics, and idempotent notifications.

### Supplier booking API and Java code review

At ~100 requests/minute use relational serving store/replica or CDC projection, cursor sync, supplier-leading indexes, isolation/auth, then review cache key, exception swallowing, TTL units, timeouts, DI, and strategy.

### Improve a flight aggregator

Parallel supplier deadlines, cache and pagination, canonical dedup, partial results, connector isolation, and authoritative revalidation/hold/idempotency to prevent double booking.

### E-commerce product collector

For 100+ vendors prefer scheduled/feed/demand-aware ingestion instead of user-time fan-out. Preserve raw payload, version normalization/entity resolution, adaptive refresh, and per-vendor freshness.

### Review booking/data-fetching design and code

Prioritize invalid REST semantics, auth/tenant leakage, transactional coupling, unbounded calls, and false-success exception handling. Give a staged migration, not a rewrite.

### Vendor bookings API

Identity comes from OAuth/mTLS, not caller path. Serve only supplier-safe projection, change feed/checkpoint, bounded filters, and audit every access.

### Hotel inventory aggregation

Keep source provenance, normalize room/rate terms, do not sum overlapping provider pools, cache search only, and atomically reserve every stay night for owned inventory.

## Cross-round / placement varies

### Design a flight booking system

The supplied bank places this in Round 2, while the problem also fits a full architecture round. Always identify supplier inventory ownership, repricing, hold capability, payment ordering trade-off, stable references, and unknown-outcome reconciliation. The complete solution is in `07-round3-booking-and-flash-sales.md`.

## Round 3

### Flight search across 20–200 suppliers

Durable search session, planner/quotas, queues/connectors, normalize/dedup, event-sourced upserts, SSE reconnect, late result retention, and cache recovery.

### Ticket booking system

Waiting room, signed admission, assigned-seat conditional holds, GA capacity counters/buckets, payment saga, home region, and zero-oversell tests.

### Order orchestration service

Explicit durable saga; domain-owned inventory/payment/vendor states; idempotent commands and inbox/outbox; compensations; notifications via choreography.

### Payment orchestration layer

Reject global-transaction fiction. One customer charge plus atomic internal ledger splits, idempotent payout steps, reservations, compensations, and reconciliation.

### Payment gateway for 10M DAU

Payment/attempt state, idempotent API/downstream keys, adapter/router, unknown outcomes, webhook inbox, double-entry ledger, provider/settlement reconciliation, PCI controls.

### Payment system with daily batches at 10k TPS

Partitioned real-time approval/hold, explicit unknowns, cutoff high watermarks on a commit-ordered source (CDC position or `read_committed` Kafka offsets, never an insert-time sequence), deterministic immutable batch chunks/manifests/checksums, idempotent submission, acknowledgments, and line-level reconciliation.

### Compare architectures

Restate invariant/SLO, trace normal/failure/recovery, compare correctness/latency/availability/partitioning/security/operations/cost, recommend one, and provide a safe migration.

### Concert booking / flash sale

Same ticket design, with extra emphasis on waiting-room fairness, hot-event partitioning, bot resistance, and graceful overload. Telemetry emphasis is useful supplemental practice but comes from lower-confidence secondary reporting.

### Distributed key-value store

Clarify consistency. For AP: consistent hash/vnodes, RF=3, tunable quorum (not automatically linearizable), causal context/vector clocks/siblings, WAL/LSM, hints/read repair/Merkle, tombstones, hot keys, and CAP. For strict CAS: Raft groups.

### Movie-seat booking

Cached map is advisory; one conditional `AVAILABLE -> HELD` transaction wins. Hold expires, payment is outside the lock, duplicate/unknown outcomes reconcile.

## Additional

### Coupon system — low-to-medium confidence

Immutable campaign version, deterministic eligibility/discount, atomic count/money reservation, per-user/idempotency constraints, reserve/redeem/release states, hot-budget allocation shards, abuse controls, and budget reconciliation.

### Hotel inventory availability — medium confidence; overlaps aggregation

Availability is the minimum capacity across stay nights. Search may be cached; booking locks/conditionally updates every night all-or-none. External provider inventory is revalidated.

### Books REST API — reported OA, outside Round 2/3 scope

Practice ordinary CRUD semantics, cursor pagination, validation, error contracts, authentication, and rate limiting using `02-staff-level-answer-framework.md`. This is retained for completeness but is not treated as a target design-round prompt.

---

# 8. High-frequency rapid follow-ups

### Why Kafka?

For durable asynchronous fan-out, replay, decoupling, and ordered partition processing. It does not replace database transactions, idempotency, backpressure, or reconciliation.

### Queue versus synchronous call?

Keep work synchronous only when the user needs its immediate result and it fits the deadline. Queue work whose lifetime exceeds the request, needs smoothing/retry, or fans out independently. Persist intent before returning.

### SQL or NoSQL?

Choose from invariants/access patterns. SQL is excellent for bookings/payments/holds, constraints, and local transactions. KV/wide-column/search stores fit massive point/time-series/search projections. Derived stores do not replace the authoritative transaction boundary.

### Cache-aside or write-through?

Cache-aside is simple for read projections but allows misses/stampede. Write-through can improve coherence but couples writes and still needs failure semantics. For event-derived data, update/invalidate from the authoritative change stream and keep versioned keys.

### How do you invalidate cache?

Prefer short bounded TTL plus versioned key/event invalidation where necessary. Never assume invalidation is instantaneous; booking/financial correctness reaches the source of truth.

### What does “eventual consistency” mean here?

Name the bounded lag, user-visible behavior, monotonic/version semantics, and repair owner. “Eventually” without a target and recovery path is not a contract.

### Retry policy?

Typed transient errors only, retry-safe operation, same idempotency key, exponential backoff/jitter, bounded attempts and total deadline, per-dependency budget, and metrics. No retry storm.

Reuse the key only to resend an operation whose outcome is unknown. After a definite failure, a deliberate new attempt gets a new key, because the server can replay the stored failure for the old one.

### Circuit breaker?

Stops calls when success is unlikely, preserving resources. It complements—not replaces—timeouts, bulkheads, quotas, and fallback. Half-open probes are bounded.

### How do you avoid hot partitions?

Choose key from access pattern, estimate skew, isolate known hot tenants/events, coalesce hot reads, split inventory into non-overlapping buckets where semantics allow, and retain capacity/recovery headroom.

### Active-active?

Use it for stateless/read workloads readily. For exclusive inventory/money, either route each key to one home writer or pay for consensus. Do not hide write conflicts behind “eventual.”

### What would you build first?

The simplest correct, observable version with stable contracts and an evolution path. Add distribution when capacity, availability, recovery, or team ownership requires it.

---

# 9. Questions to ask the interviewer at the end

Choose one or two:

- Which trade-off or failure mode would you like me to deepen?
- Is the actual platform round more focused on an existing codebase, external connectivity, or production quality?
- For this team, which domains—inventory, pricing, booking, payments, or partner platform—create the hardest scaling/correctness challenges?
- How do Staff engineers influence designs across squads while remaining hands-on?

Do not ask for the exact question bank.

