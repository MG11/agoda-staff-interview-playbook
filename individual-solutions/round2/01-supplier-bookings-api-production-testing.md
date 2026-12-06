# Supplier Bookings API Review and Production Testing

> **Source:** [LeetCode — Agoda interview experience, Staff Software Engineer](https://leetcode.com/discuss/post/8577055/agoda-interview-experience-staff-softwar-2rqj/) — browser-verified Staff platform-round report, posted October 18, 2026.

## What was asked

Review an existing API through which external suppliers pull their bookings from Agoda. Supplier reads pass through an external API into the internal booking API/database, which also handles checkout writes. Improve the existing `POST /getBookings` contract, authentication, isolation, rate limits, pagination, read/write separation, and production testing.

**Source boundary:** [Audit of this specific report](../../14-browser-source-audit.md#1-supplier-bookings-api-review); [original-source index](../../sources.md#round-2). The 10–20 suppliers and roughly 100 requests/minute used below come from the separate [supplier API and Java-review report](https://leetcode.com/discuss/post/8292630), not this prompt. Other estimates and the proposed architecture are practice assumptions.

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

## Spoken close

> I protect checkout by moving supplier reads to a tenant-safe CDC projection. The external contract is an immutable, commit-ordered, cursor-based change feed with explicit freshness, tombstones, quotas, and replay. At this scale I use one multi-AZ relational serving cluster, adding sharding only at measured thresholds, and launch through shadowing, reconciliation, and supplier canaries.

