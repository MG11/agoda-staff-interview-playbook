# Supplier Bookings API Review and Production Testing

> **Source:** [LeetCode — Agoda interview experience, Staff Software Engineer](https://leetcode.com/discuss/post/8577055/agoda-interview-experience-staff-softwar-2rqj/) — browser-verified Staff platform-round report, posted October 18, 2026.

## What was asked

Review an existing API through which external suppliers pull their bookings from Agoda. Supplier reads pass through an external API into the internal booking API/database, which also handles checkout writes. Improve the existing `POST /getBookings` contract, authentication, isolation, rate limits, pagination, read/write separation, and production testing.

**Source boundary:** [Audit of this specific report](../../14-browser-source-audit.md#1-supplier-bookings-api-review); [original-source index](../../sources.md#round-2). The 10–20 suppliers and roughly 100 requests/minute used below come from the separate [supplier API and Java-review report](https://leetcode.com/discuss/post/8292630), not this prompt. Other estimates and the proposed architecture are practice assumptions.

## Beginner guide: Sunrise downloads its bookings

Sunrise Hotels, partner S17, needs booking B101 in its own reservation software.
A customer creates B101 through Agoda checkout; Sunrise later downloads it.
If the customer cancels, Sunrise must learn that too, rather than keep a ghost reservation.
Here the **supplier calls Agoda**. This is not Agoda asking hotels for available rooms.

**Actors:** customer, checkout/Booking Service, Sunrise's software, external API,
background data-copy workers, and the operational team investigating mismatches.
**Scope:** safe supplier reads and reliable change synchronization.
**Excluded:** room search, payment processing, and redesigning the whole checkout workflow.
The reported starting path shares the internal booking API/database and uses `POST /getBookings`.
The report does not reproduce all code, controls, or deployment details.
The projection, event log, and numerical targets below are proposed improvements, not mandatory starting boxes.

**Simple goal:** Sunrise gets all its own changes without seeing another hotel's data or slowing checkout.
Read this story, the explained issues, section 8's walkthrough, then the API/data model.
Finish with production tests; use them to prove the promises rather than just naming technologies.

| Term used here | Meaning for B101 |
| --- | --- |
| Tenant / principal | Sunrise's security boundary / the validated caller identity |
| OLTP / source of truth | The transactional database that authoritatively records B101 |
| Outbox / CDC | Message saved with B101 / forwarding committed changes from the database log |
| Projector / projection | Worker building / supplier-safe copy of bookings |
| `feed_seq` / watermark | Published change number / highest fully published number |
| Cursor / checkpoint | Supplier's bookmark / worker's durable processing progress |
| Tombstone / idempotent | Explicit deletion marker / replay without an additional effect |
| SLO / RPO / RTO | Service target / acceptable data loss / recovery time |
| LSN / DLQ | Source log position / quarantine for events that cannot be processed |

## 1. Clarifying questions

- Is the stated 100 requests/minute total or per supplier, and what is the burst/page size?
- Required change freshness: seconds, minutes, or hours?
- Must suppliers receive cancellations/deletions and historical corrections?
- Does each supplier retrieve only bookings it owns? Which guest fields are permitted?
- Is at-least-once change delivery acceptable? It should be, with version-based deduplication.

Assume 10–20 suppliers, about 100 requests/minute total, seconds-to-minutes freshness, and strict tenant isolation.

## 2. Functional requirements

- Supplier retrieves its bookings using update/check-in/date/status filters.
- Cursor pagination and resumable incremental synchronization.
- Explicit cancellation/deletion tombstones.
- API/version compatibility and audit history.
- Admin onboarding, credentials, quotas, and schema policy.

## 3. Nonfunctional requirements

- No cross-supplier access.
- External reads cannot degrade checkout/booking writes.
- 99.9% availability; ordinary page p95 below 200 ms.
- 99% of booking changes visible within 30 seconds.
- Replayable recovery, bounded queries, and backward-compatible contracts.

## 4. Capacity estimation

```text
100 requests/minute / 60 = 1.7 QPS
10× burst allowance ≈ 17 QPS
```

Request traffic does not justify sharding. Data volume may: at 10 million booking changes/day and 1 KB/change, raw change history is about 10 GB/day before indexes/replication.

## 5. Entities and data model

```text
booking_change(
  supplier_id, feed_seq, booking_id, booking_version,
  operation, changed_at, payload, source_event_id
)

booking_projection(
  supplier_id, booking_id, booking_version, status,
  checkin_date, updated_at, payload, deleted
)

partner(
  supplier_id, scopes, quota_plan, schema_version, status
)
```

Core invariant: `feed_seq` is contiguous and assigned in commit order per supplier. The cursor never passes an uncommitted change. Clients may receive duplicates, deduplicated by `booking_id` and `version`, but never miss a committed change within retention.

Why not an insert-time sequence: it is assigned at insert, not commit. If A gets 101 and B gets 102 but B commits first, a reader returns 102 and the client checkpoints it; 101 then lands behind the cursor and is never delivered. So a single serial projector per supplier partition assigns `feed_seq` from CDC (commit order), with `UNIQUE(supplier_id, feed_seq)` also fencing a zombie projector after a rebalance.

## 6. API design

```http
GET /v1/booking-changes?after=<cursor>&limit=500
Authorization: Bearer <client-credentials token>
```

The authenticated principal determines `supplier_id`; never trust a caller-supplied tenant.

Response:

```json
{
  "data": [{"booking_id":"b1","version":8,"operation":"UPSERT"}],
  "next_cursor": "signed-opaque-token",
  "watermark_feed_seq": 918273,
  "projection_as_of": "2026-11-29T18:00:00Z"
}
```

`watermark_feed_seq` is a closed watermark: nothing at or below it can appear later.

Use `400`, `401`, `403`, `410 Gone` for a cursor older than retention (resync from a snapshot, then replay from its `as_of_feed_seq`), `429` with `Retry-After`, and `503` only when the projection is unavailable or staler than the caller's `max_staleness`.

**`503` versus `200` with `projection_as_of`:** a blanket `503` during lag turns a freshness problem into an outage for clients that tolerate older data. Return `200` with `projection_as_of`, accept an optional `max_staleness` parameter with a documented default (for example 5 minutes), and return `503` with `Retry-After` only beyond it. Feed lag delays changes but never reorders or loses them.

## 7. Database, schema, and indexes

- Booking OLTP remains authoritative.
- Dedicated relational serving store is sufficient at this QPS.
- Primary key change log: `(supplier_id, feed_seq)`.
- Unique deduplication: `(supplier_id, source_event_id)`.
- Current-state index: `(supplier_id, updated_at, booking_id)`.
- Check-in index: `(supplier_id, checkin_date, booking_id)` with an active-row predicate.
- Time-partition retained history; archive according to external replay contract.

## Explained issues: what can go wrong for Sunrise?

These are review findings to verify, not proof that every control was absent in the reported system.

### A valid token does not authorize every booking

**Meaning:** authentication identifies Sunrise; authorization restricts what it can read.
**Example:** an S17 token supplies `supplier_id=S18`, or reuses S18's page cursor.
**Impact:** guest details and another hotel's reservations could leak.
**Fix:** derive the tenant from trusted identity and bind queries, cache keys, and cursors to it.
Allowlist external fields; test both list and single-booking access across tenants.
**Trade-off:** channel managers acting for several hotels need an explicit authorized tenant set,
not a blanket rule that any path tenant is forbidden.

### Small request counts can still harm checkout

**Meaning:** request rate is not query cost; reads and writes compete for connections, CPU, and IO.
**Example:** Sunrise repeatedly requests years of bookings through the shared internal service.
**Impact:** customer booking creation can time out even near the illustrative 1.7 QPS.
**Fix:** bound windows/pages/execution and isolate pools; migrate to a monitored replica,
then a dedicated read model if contract and recovery requirements justify it.
**Trade-off:** offloading reads introduces lag and extra operations; never automatically
redirect unlimited supplier reads to checkout's primary during a replica outage.

### A next-page token is not automatically a safe sync bookmark

**Meaning:** mutable lists and insert-time IDs do not guarantee delivery of every committed change.
**Example:** transaction A reserves 101, B commits 102 first, and Sunrise checkpoints 102.
A's later commit would disappear behind an insert-ID cursor.
**Impact:** missing B101's amendment or cancellation leaves the hotel with wrong reservations.
**Fix:** publish a commit-ordered immutable feed, save projector progress with its batch,
and have Sunrise apply the whole page before saving its cursor.
**Trade-off:** replay produces duplicates and retention is finite; clients need version dedupe
and an explicit snapshot resync when their bookmark is too old.

### Success and empty data must have honest meanings

**Meaning:** a slow copy or failed query must not masquerade as up-to-date absence.
**Example:** the projector is five minutes behind while B101 has just been cancelled.
**Impact:** Sunrise acts on old state, or a broad exception handler convinces it there are no bookings.
**Fix:** expose projection freshness, distinguish unavailable from valid empty results,
and include cancellation/deletion operations with retained identity and version.
**Trade-off:** reject only when the agreed staleness limit is exceeded; otherwise an honest
age-labeled response can be more useful than turning every lag incident into an outage.

### HTTP semantics and release safety are different concerns

**Meaning:** GET describes ordinary safe retrieval; changing the verb alone does not repair data isolation.
**Example:** migrating `POST /getBookings` to GET still returns wrong mapped status values.
**Impact:** partner parsers break despite a cleaner API.
**Fix:** maintain a stable external DTO, contract tests, freshness-aware shadow comparisons,
and supplier canaries with stop/rollback gates.
**Trade-off:** compatibility support costs time; use POST for a genuine asynchronous export job,
and do not enable unsafe shared HTTP caching of guest data merely because a read uses GET.

## 8. High-level architecture

```mermaid
flowchart LR
    Internal[Booking Service] -->|booking + outbox transaction| DB[(Booking OLTP + Outbox)]
    DB -. CDC in commit order .-> Log[("Booking Change Log, by supplier_id")]
    Log --> Projector["Serial projector (assigns feed_seq)"]
    Projector --> ReadDB[(Supplier Read Store)]
    Supplier --> Edge[WAF / Gateway]
    Edge --> Auth[OAuth2 / mTLS / Quota]
    Auth --> API[Supplier Booking API]
    API --> ReadDB
    Recon[Reconciler] --> DB
    Recon --> ReadDB
```

### Architecture walkthrough: preparation and retrieval are separate

This is a **conceptual target**, not a physical deployment plan or the original supplied diagram.
One gateway icon may contain several logical checks; one database icon may be an HA cluster.
Solid arrows generally mean calls/access; the CDC arrow is explicitly asynchronous.
The log-to-projector solid arrow is background consumption too, not work triggered by Sunrise's GET.

| Component, including side branches | Responsibility and arrow meaning |
| --- | --- |
| Booking Service → Booking OLTP + Outbox | Commit authoritative state and its pending message in one local transaction |
| DB → CDC → Booking Change Log | Forward only committed changes; retain supplier-keyed records for replay |
| Log → serial projector | Process its partition in order and assign published `feed_seq` values |
| Projector → Supplier Read Store | Save supplier-safe latest state, feed entries, source position, and sequence progress atomically |
| Supplier → WAF/Gateway | Receive external traffic and enforce configured edge protections |
| Gateway → OAuth2/mTLS/Quota | Establish identity/permissions, optional certificate trust, and admission limits |
| Auth stage → Supplier Booking API | Pass trusted supplier context, not an unchecked client tenant parameter |
| API → Read Store | Read the existing projection/feed; results travel back along the request path |
| Reconciler → both stores | Compare versions and consistent cutoffs; repair derived differences, never overwrite booking truth with the copy |

**Source of truth:** Booking OLTP owns booking state.
The read store owns the API's published feed positions, but cannot decide that a missing source booking never existed.
The projector checkpoint is an internal bookmark; Sunrise's cursor is a separate public bookmark.

**Happy path — B101 is created and downloaded:**

1. Checkout commits B101 version 1 and an outbox record; both succeed or neither does.
2. Checkout can return without waiting for the supplier copy's background update.
3. CDC forwards the committed record; the log buffers it if the projector is temporarily down.
4. The projector applies allowed fields, appends a feed entry, and commits its checkpoint with the data.
5. Sunrise calls the gateway; identity, quota, cursor, and range checks precede the query.
6. The API reads S17's feed after its last bookmark and returns data plus published watermark/freshness.
7. Sunrise applies records durably and only then saves its next bookmark.

**Update/cancellation:** B101 version 2 follows the same outbox pipeline.
A cancellation is a retained cancelled state; a permitted physical deletion uses a tombstone.
A fixed upper watermark can bound one pagination pass; later changes belong to the next pass.
Do not assume current-state keyset browsing is an immutable snapshot.

**Failure recovery:**

1. A crash before the projector transaction commits causes replay from the previous checkpoint.
2. A crash after commit but before acknowledgment also causes replay; event identity/version
   and atomic progress prevent duplicate feed publication.
3. A lost HTTP response causes Sunrise to retry its last durable bookmark, not guess the next one.
4. CDC lag is a freshness problem until the declared limit is exceeded; read-store loss requires
   failover or consistent snapshot plus retained-log replay.
5. A mapper bug requires reconciliation and corrected replay, not endless retries of the same bug.

**Operational cost:** the outbox consumes primary storage and retained logs can fill during outages.
A replica is a simpler first step at this illustrative traffic; the full pipeline buys schema
and workload isolation plus recoverability at the cost of lag and more failure modes to operate.
Production tests should kill workers at transaction boundaries and verify B101's full lifecycle.

## 9. Component rationale

- Gateway authenticates, limits ranges/payloads, and protects capacity.
- CDC removes external reads from checkout's failure/load path.
- Projection owns external schema, redaction, replay, and freshness.
- Reconciler detects source/projection divergence.
- A read replica is a pragmatic migration step, but retains schema/failure coupling.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant B as Booking Service
    participant D as OLTP + Outbox
    participant C as CDC
    participant P as Projector
    participant R as Read Store
    participant S as Supplier
    B->>D: Commit booking and outbox
    D->>C: Publish from log position
    C->>P: Changes in commit order (at-least-once)
    P->>R: Assign next feed_seq, apply only newer version
    S->>R: GET changes via API
    R-->>S: Page by feed_seq + next cursor + watermark
```

Bootstrap by capturing an LSN, taking a consistent snapshot, loading idempotently, then replaying from that LSN before cutover.

## 11. Scaling and partitioning

- Stateless API replicas and pooled database connections.
- Partition history by time; tenant-leading indexes.
- Shard only when storage, IO, recovery time, residency, or noisy-neighbor metrics demand it.
- Natural future shard key: supplier, with dedicated placement for an unusually large supplier.

## 12. Caching and queues

- Cache partner policy/JWKs/reference data.
- High-cardinality change pages usually have poor response-cache value.
- If caching common list pages, include supplier, filters, schema/auth version, and cursor.
- Cache failure degrades to bounded database reads.
- CDC/event transport is at-least-once; projector uses version-conditional upsert and DLQ plus repair.

## 13. Bottlenecks and failures

- CDC lag: expose freshness, alert, scale/recover consumers.
- Poison event: quarantine with identity; repair and replay.
- Replica lag: remove replica, route according to declared freshness policy.
- Cursor tampering: signature/tenant/filter validation.
- Query abuse: bounded ranges/pages, query timeout, quotas.
- Database outage: serve existing projection; new changes pause visibly.

## 14. Replication, consistency, and availability

- Multi-AZ synchronous durability for serving primary.
- Async replicas only when lag is within freshness SLA.
- External view is eventually consistent; commit-ordered `feed_seq` plus booking version make it monotonic and replayable.
- RPO/RTO by data class: booking OLTP RPO ≈ 0 (synchronous/quorum replication), RTO in minutes; the read store is derived, so it is rebuilt from a snapshot plus CDC replay and its RTO is the catch-up time.
- Never promise exactly-once HTTP delivery.
- Regional failover preserves one writer or uses database consensus/fencing.

## 15. Trade-offs and improvements

Recommendation: immediate guardrails plus read replica, then CDC projection as the durable contract. This minimizes near-term risk without a big-bang rewrite. Do not add shards/cache merely because they are common interview terms.

## Production testing

- Unit: cursor, tenant binding, version/tombstone, rate cost.
- Component: real DB indexes, outbox replay, duplicate/out-of-order events, and commit order (A takes the lower insert sequence but commits after B is read and checkpointed; A must still arrive).
- Contract: OpenAPI and supplier fixtures.
- Security: Supplier A attempts Supplier B's cursor/data.
- Load/resilience: burst, lag, cache loss, DB failover, poison event.
- Release: shadow old/new responses, reconcile, canary by supplier, rollback flag.

## Metrics

API latency/errors/throttles, projection lag, oldest event, duplicate/out-of-order count, cursor failures, query rows scanned, replica lag, and reconciliation divergence/age.

## Follow-ups

**Why GET instead of POST?** It is a safe read; filters belong in query parameters. Use POST only to create an asynchronous export/search resource.  
**Replica or CDC?** Replica first for fast isolation; CDC for stable external schema and independent recovery.  
**When shard?** At measured storage/IO/recovery/noisy-neighbor thresholds, not 1.7 QPS.

**Webhooks or polling?** Webhooks are change hints that cut latency (signed, small, retried); polling the `feed_seq` feed stays the source of truth, so a lost webhook only delays a supplier's sync.

**Interviewer checkpoint:** After the API contract, pause: "Is at-least-once delivery with `(booking_id, version)` dedupe acceptable to suppliers, or do any need snapshot exports?"

## Learning resources

Question evidence: the [original report](https://leetcode.com/discuss/post/8577055/agoda-interview-experience-staff-softwar-2rqj/)
and [specific audit](../../14-browser-source-audit.md#1-supplier-bookings-api-review) establish the reported review, not this proposed implementation.
The following are **technical learning, not evidence of the interview question**:

- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): understand safe GET retrieval and HTTP response semantics.
- [Transactional Outbox](https://microservices.io/patterns/data/transactional-outbox.html): learn why booking state and a pending message commit together.
- [PostgreSQL transaction information](https://www.postgresql.org/docs/current/functions-info.html): understand transaction IDs/snapshots behind the insert-order versus commit-order distinction.
- [SRE: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): turn availability/freshness promises into actionable release and operational signals.

## Spoken close

> I protect checkout by moving supplier reads to a tenant-safe CDC projection. The external contract is an immutable, commit-ordered, cursor-based change feed with explicit freshness, tombstones, quotas, and replay. At this scale I use one multi-AZ relational serving cluster, adding sharding only at measured thresholds, and launch through shadowing, reconciliation, and supplier canaries.

