# Supplier Booking API and Java Code Review

> **Source:** [LeetCode — Agoda Staff Software Engineer Interview Experience](https://leetcode.com/discuss/post/8292630) — browser-verified May 25, 2026 Staff platform/system-design report specifying 10–20 suppliers and roughly 100 peak requests/minute.

## What was asked

Design/review a supplier booking API for 10–20 suppliers at roughly 100 peak requests/minute, with recent-booking and future-check-in windows. Discuss isolation from the core booking service, pagination/incremental sync, replicas/CDC, throttling, authentication, and supplier isolation; then review Java code for responsibilities, injection, validation, caching, and errors.

**Source boundary:** [Audit of this specific report](../../14-browser-source-audit.md#8-supplier-booking-api-and-java-review); [original-source index](../../sources.md#round-2). Supplier count and peak request rate are reported. Additional SLOs, retention, schemas, and architecture below are practice assumptions.

## Beginner guide: Palm Hotel syncs a changed reservation

Palm Hotel, supplier S8, downloads booking B88 for next week's check-in.
The guest changes the arrival date; Palm must receive version 2 even if it already downloaded version 1.
Meanwhile the Java API must keep serving other suppliers without leaking their bookings or exhausting checkout resources.

**Actors:** Palm's software, customer checkout, gateway/Java API, projector, database,
and developers reviewing client lifetime, cache behavior, and errors.
**Scope:** supplier retrieval/sync plus Java maintainability and operational correctness.
**Excluded:** flight-search fan-out and rebuilding checkout/payments.
The source reports 10–20 suppliers and roughly 100 peak requests/minute plus review topics.
It does not reproduce every starting component or the full Java code.
The flawed snippet below is a sketch, not copied interview code; retention/SLOs and the target pipeline are assumptions.

**Simple goal:** Palm gets every relevant booking change while Java side effects remain bounded and testable.
Read explained issues and section 8 walkthrough first; then the cursor model and Java review.
Treat DI as ownership/lifetime control, not just a way to mock tests.

| Term | Meaning in B88's lifecycle |
| --- | --- |
| DI / strategy / registry | Inject dependencies / interchangeable supplier behavior / trusted map selecting it |
| OLTP / CDC / projector | Booking transaction store / committed-log capture / worker building supplier data |
| `feed_seq` / cursor / watermark | Published sequence / client bookmark / closed published boundary |
| JWK / mTLS | Public token-verification keys / mutual certificate authentication |
| Tombstone / replay | Explicit deletion change / processing retained events again |
| Bulkhead / deadline | Bounded resource pool / latest useful completion time |
| Epoch / fencing | Ownership generation / reject a stale worker's publication |
| DLQ / PII | Quarantined bad events / guest personal data that needs minimization |

## 1. Clarifying questions

- Confirm 10–20 suppliers and ~100 requests/minute total.
- Required date windows, retention, freshness, and page size?
- Pull change feed or current booking snapshots?
- Existing Java stack/DB and migration constraints?
- Supplier authentication and PII contract?

## 2. Functional requirements

- Supplier/date/check-in filters.
- Incremental synchronization with tombstones.
- Tenant-safe pagination.
- Onboarding, quota, audit, and schema versioning.
- Review/refactor vendor-specific Java code.

## 3. Nonfunctional requirements

- Protect transactional booking system.
- No cross-tenant access.
- Replayable at-least-once changes.
- Production-ready tests, observability, and rollback.
- Add supplier without modifying orchestration.

## 4. Capacity

```text
100/minute = 1.7 QPS; 10× burst ≈ 17 QPS
```

Use a relational serving store; avoid premature sharding. Data history, not API QPS, may require time partitions.

## 5. Data model

```text
supplier_booking_change(
  supplier_id, feed_seq, booking_id, version,
  operation, changed_at, payload, source_event_id
)
```

`UNIQUE(supplier_id, feed_seq)` (the primary key); unique source event; current projection keyed `(supplier_id, booking_id)`. `feed_seq` is a contiguous per-supplier sequence that a single serial projector assigns in CDC commit order. Never page by an insert-time sequence: if transaction A gets 101 and B gets 102, and B commits first, a reader that checkpoints 102 never sees 101. The projector saves its source position (LSN/binlog offset) and last `feed_seq` in the same transaction as each batch; the unique constraint also fences a zombie projector after a rebalance.

## 6. API

```http
GET /v1/booking-changes?after=<signed-cursor>&limit=500
```

Supplier identity comes from OAuth2 client credentials/mTLS. The signed cursor binds tenant, filters, `after_feed_seq`, and expiry; the query is `WHERE supplier_id = :s AND feed_seq > :after_feed_seq ORDER BY feed_seq LIMIT :n`. Each page returns `watermark_feed_seq`, a closed watermark: nothing at or below it can appear later. Delivery is at-least-once; clients dedupe by `(booking_id, version)`. Cursor expiry is separate from data retention: a cursor older than retention returns `410 Gone`, and the client resynchronizes from a snapshot, then replays from its `as_of_feed_seq`. Use bounded filters and documented errors/retry.

## 7. Database and indexes

- Quick migration: monitored read replica.
- Target: CDC-fed supplier-safe read store.
- Index update/check-in access paths with supplier first; the feed reads `(supplier_id, feed_seq)`.
- Keep tombstones/log retention through client replay SLA.
- Migration/rollback: run the replica and CDC projection side by side, compare per-supplier counts and versions, move suppliers behind a flag, and keep the replica path as rollback until reconciliation is clean.

## Explained issues: API correctness and Java design reinforce each other

### A supplier parameter is not a security boundary

**Meaning:** Palm's token establishes its allowed identity; supplied filters/cursors do not expand it.
**Example:** Palm submits another supplier's booking ID or signed cursor.
**Impact:** valid authentication can still expose another hotel's guest data.
**Fix:** tenant checks at API/query/cache/cursor boundaries and explicit allowed fields;
use cross-tenant tests for all access paths.
**Trade-off:** a multi-hotel channel manager needs an authorized supplier set;
do not infer a vulnerability merely from a tenant value appearing in a URL.

### Moving rows are not a reliable change feed

**Meaning:** current future-check-in membership can change during traversal.
**Example:** B88 moves from next week's window to next month after Palm downloaded the first page.
**Impact:** a moving filtered list may miss the amendment and Palm retains an obsolete reservation.
**Fix:** distinguish keyset browsing from commit-ordered immutable sync;
feed identity/version plus cancellation/deletion operations are the repairable contract.
**Trade-off:** replay duplicates need client dedupe, and expired retention requires a consistent resync.

### Insert-order sequencing creates silent loss

**Meaning:** a database identity number is allocated before commit.
**Example:** A gets 101, B commits 102, Palm checkpoints 102, then A finally commits.
**Impact:** A never appears after Palm's bookmark.
**Fix:** serial publication assigns `feed_seq` after source commit; save batch and source
checkpoint together and fence competing owners at the actual transaction boundary.
**Trade-off:** serial work per partition bounds throughput; partition suppliers for parallelism,
not out-of-order publication within one supplier feed.

### Constructing clients inside methods hides lifetime and capacity

**Meaning:** dependencies recreated per request cannot share deliberate pooling/policy ownership.
**Example:** each Palm page creates a fresh HTTP client and connection pool.
**Impact:** sockets/configuration proliferate and failure tests cannot control behavior cleanly.
**Fix:** inject long-lived managed clients/connectors/repository/cache/clock;
close per-call responses with try-with-resources.
**Trade-off:** shared clients must be thread-safe and lifecycle-managed; DI alone does not guarantee that.

### Asynchronous Java calls do not automatically stop on deadline

**Meaning:** future timeout changes the caller's waiting state, not necessarily blocking socket work.
**Example:** `orTimeout` fires but the vendor call still occupies a thread and connection.
**Impact:** repeated timeouts saturate the executor and harm unrelated suppliers.
**Fix:** bounded executor/queue, transport timeouts and cancellation policy,
remaining-deadline propagation, and interrupt handling that stops work/restores the flag.
**Trade-off:** rejecting excess tasks is intentional overload protection; no unbounded common-pool fan-out.

### A convenient cache or catch block can corrupt meaning

**Meaning:** missing key dimensions and broad exception-to-empty handling turn failure into valid data.
**Example:** a shared page key serves another supplier's bookings; a timeout caches `[]`.
**Impact:** leakage or missed reservations despite HTTP success.
**Fix:** immutable/thread-safe values, tenant/filter/version-complete keys, explicit TTL units,
typed failures, and no caching of transient failures as no-booking results.
**Trade-off:** less caching may be correct for unique sync pages; cache policy/JWKs needs expiry and revocation rules.

## 8. Architecture

```mermaid
flowchart LR
    Booking[Booking Service] -->|"one transaction"| DB[("Booking DB + Outbox")]
    DB -.->|"CDC in commit order"| Log[("Change log keyed by supplier_id")]
    Log --> Projector["Serial projector assigns feed_seq"]
    Projector --> Read[("Supplier Read DB")]
    Recon[Reconciliation] -.->|"compare versions"| DB
    Recon -.-> Read
    Supplier[Supplier client] --> Gateway["Gateway (Auth/Quota)"]
    Gateway -.-> Keys[("Policy / JWK cache")]
    Gateway --> API[Booking API]
    API -->|"page by feed_seq"| Read
    API -.->|"page + signed cursor"| Supplier
```

### Architecture walkthrough: a Java request does not run CDC

This diagram is a logical target, not the reproduced supplied HLD.
Dashed arrows have several meanings here: CDC/reconciliation are background work,
the JWK branch is a policy lookup, and API → supplier is an ordinary response.
Line style alone does not establish sync/async semantics.

| Component / arrow | Responsibility |
| --- | --- |
| Booking Service → Booking DB + Outbox | Commit authoritative B88 state and pending change together |
| DB → Change Log by supplier | CDC forwards committed records in intended order |
| Log → Serial projector | Assign supplier feed positions and map permitted external fields |
| Projector → Supplier Read DB | Atomically save feed/current state and source/sequence checkpoint |
| Reconciliation → DB and Read DB | Compare compatible cutoffs/versions and repair the derived view |
| Supplier client → Gateway | External entry, identity, permission, quota, and request bounds |
| Gateway → Policy/JWK cache | Read allowed partner policy and token keys with controlled expiry/revocation |
| Gateway → Booking API | Pass validated supplier context to the Java contract layer |
| API → Read DB | Query an authorized cursor range using pooled resources |
| API → Supplier | Return partner-safe page, signed bookmark, watermark, and freshness |

Booking DB owns truth about B88. Read DB owns published supplier sequence positions.
Policy/JWK cache is an optimization over configured authority/key sources, not booking storage.
The projector checkpoint is separate from Palm's durable applied-page checkpoint.

**Happy path:**

1. Checkout changes B88 and commits version plus outbox in one transaction.
2. CDC/log retains the committed change for background processing.
3. A current partition owner appends the next feed position, applies newer state,
   and saves source checkpoint in the same read-store transaction.
4. Palm sends GET with its last saved cursor; gateway validates identity and quota.
5. Java API validates cursor tenant/filter/retention, limits, and freshness policy.
6. A bounded pooled query reads Palm's feed; the API serializes the external DTO.
7. Palm applies the page using `(booking_id, version)` and then saves its bookmark.

**Update/cancellation:** B88's amended check-in appears as a new version in the feed,
even if it moves outside an earlier browse window. Cancellation stays auditable;
physical deletion gets a retained tombstone. Old client cursors eventually require snapshot resync.

**Failure recovery:** before-batch-commit crash replays; after-commit-before-ack crash also
replays safely under source dedupe/version/progress checks.
Competing stale projectors must not publish another batch; unique sequence/checkpoint guards fence them.
API timeout never advances Palm's bookmark; it retries its last durable one.
A bad mapper requires repair/reconciliation; a broken key cache needs bounded authoritative
refresh or safe rejection, never skipped identity verification.

**Sync versus async:** gateway/policy/API/read-store work is the synchronous request.
CDC/projector/reconciliation prepare data independently and may lag.
Java strategy interfaces organize supplier-specific behavior without changing these consistency promises.
At the reported low peak rate, bounded indexed reads/replica may be the first phase;
the full projection buys recoverability and schema isolation with extra operational cost.

## 9. Components

Gateway handles identity/quota from a cached policy/JWK set; the serial projector assigns `feed_seq` in commit order and handles schema/redaction/version; API handles the cursor contract; reconciliation compares OLTP versions with the read store and repairs divergence. The read replica is a transitional optimization, not the long-term external boundary.

## 10. Flow

```mermaid
sequenceDiagram
    participant B as Booking Service
    participant D as DB + Outbox
    participant P as Serial Projector
    participant R as Supplier Read DB
    participant A as Booking API
    participant G as Gateway
    participant S as Supplier Client
    B->>D: Commit booking version and outbox row in one transaction
    D->>P: CDC event in commit order
    P->>R: One transaction: append at next feed_seq, upsert newer version, save source position
    S->>G: GET booking-changes with signed cursor
    G->>A: Authenticated supplier_id and cursor
    A->>R: Rows after after_feed_seq, ordered by feed_seq
    R-->>A: Rows up to watermark_feed_seq
    A-->>S: Page and next signed cursor, via gateway
```

## 11. Scaling and partitioning

Stateless Java API, connection pools, multi-AZ DB, time-partition history. The projector is serial per supplier partition, which commit-ordered `feed_seq` requires; partition CDC by `supplier_id` so suppliers project in parallel. Shard by supplier only after measured storage/IO/recovery/noisy-neighbor trigger.

## 12. Cache and queues

Cache policy/JWK/reference data, not every unique cursor response. CDC is at-least-once; retries use event identity/version. Cache failure bypasses with bounded load.

## 13. Failures

CDC lag, poison event, replica lag, tampered cursor, credential revocation, and oversized ranges all have explicit behavior/alerts. A cursor older than retention returns `410 Gone` with snapshot resync; a zombie projector after a rebalance is fenced by `UNIQUE(supplier_id, feed_seq)`. Do not return false empty data on dependency error.

## 14. Consistency/availability

OLTP is authoritative; supplier projection is eventually consistent with measurable lag. Commit-ordered `feed_seq` gives replayable convergence. Multi-AZ serving DB and API provide availability. RPO/RTO: the booking DB needs RPO ≈ 0 through synchronous/quorum replication and RTO in minutes; the read store is rebuildable from snapshot plus CDC replay, so its RTO is failover or rebuild time.

## 15. Trade-offs

Read replica is simpler today; CDC costs more but protects schema/failure boundary. At this scale, correctness and maintainability matter more than distributed-database complexity.

## Java code review

Flawed pattern:

```java
if (supplier.equals("A")) {
    return new AClient().fetch(request);
} else if (supplier.equals("B")) {
    return new BClient().fetch(request);
}
```

Required findings:

1. Concrete client per request loses pooling/configuration.
2. `if/else` violates open/closed design.
3. Missing deadline/retry/idempotency/error taxonomy.
4. Cache key may omit supplier/context.
5. Broad exception-to-empty hides outage.
6. TTL milliseconds/seconds errors.
7. Null safety: `supplier.equals("A")` throws `NullPointerException` for a null supplier; validate at the boundary with a `SupplierId` value type or `Objects.requireNonNull`, and return empty collections rather than `null`.
8. Thread safety: a shared `HashMap` cache or registry mutated by request threads can lose updates or corrupt state; build an immutable map at startup, or use `ConcurrentHashMap.computeIfAbsent` for mutable state.
9. Resource lifetime: per-call streams, responses, and connections are `AutoCloseable`, so use try-with-resources; pooled clients are long-lived and closed by the container.
10. Interrupts: never swallow `InterruptedException`; restore the flag with `Thread.currentThread().interrupt()` and stop work.
11. Bounded concurrency: fan out on a bounded executor with a bounded queue and rejection policy, not the common pool, and bound each call with `CompletableFuture.orTimeout` from the remaining deadline. `orTimeout` does not stop the blocking call, so the client also needs socket timeouts.
12. PII: do not log guest names, contact details, payment data, or raw supplier payloads; return only contract fields and mask identifiers in logs and exceptions.

Refactor shape (Java sketch; not compiled):

```java
interface SupplierConnector {
    SupplierId id();
    List<BookingChange> fetch(ChangeQuery query, Deadline deadline);
}
```

Inject an immutable `Map<SupplierId, SupplierConnector>`, cache, repository, clock, and policy. Orchestration owns pagination/partial behavior; connector owns protocol/auth/normalization.

## Testing/metrics

Unit cursor/TTL/policy, component DB/CDC, connector contract, cross-tenant security, replay/duplicate, lag/failover, and canary comparison. Add a commit-order test: two concurrent transactions commit out of insert order, and the feed still delivers both. Track projection lag, supplier/API p99, cache behavior, quota, invalid cursor, DLQ, and reconciliation.

## Follow-ups

**Why DI beyond mocks?** Explicit client lifetime, pooling, policy, and replaceable supplier boundaries.  
**What exception handling?** Typed domain failures; unexpected errors log/alert and do not become empty success.  
**Factory or strategy?** Connector strategy selected from a DI registry; factory only composes instances.

**Why not page by the database sequence?** It is assigned at insert, not commit, so a lower value can commit after a higher one and land behind the client's checkpoint. `feed_seq` is assigned after commit, in commit order.

**Interviewer checkpoint:** After the CDC projection and cursor contract, pause: "Shall I move to the Java review now, or go deeper on replay and resync for suppliers that fall behind retention?"

## Learning resources

Question evidence: [original report](https://leetcode.com/discuss/post/8292630)
and [specific audit](../../14-browser-source-audit.md#8-supplier-booking-api-and-java-review) establish the reported scale and Java topics.
**Technical learning, not question evidence:**

- [Transactional Outbox](https://microservices.io/patterns/data/transactional-outbox.html): understand atomic booking/change recording.
- [PostgreSQL transaction information](https://www.postgresql.org/docs/current/functions-info.html): study transaction IDs/snapshots and why insert sequences are not commit order.
- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): understand stale projector ownership and protected writes.
- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): learn safe retrieval and explicit failure contracts used by supplier clients.

## Spoken close

> I would first fix tenant identity, GET/change-feed semantics, bounded queries, and external isolation. The target is a CDC-fed relational projection paged by commit-ordered `feed_seq`, not sharding at 1.7 QPS. In Java, supplier behavior moves behind injected connector strategies with typed failure, deadlines, reusable clients, and deterministic TTL/cursor tests.

