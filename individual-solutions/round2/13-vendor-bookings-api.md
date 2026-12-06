# Vendor Bookings API

> **Source:** [Jointaro — Agoda Senior Software Engineer interview, Bangkok](https://www.jointaro.com/interviews/companies/agoda/experiences/senior-software-engineer-bangkok-july-16-2025-no-offer-negative-01bd1ff6/) — browser-verified July 16, 2025 Technical 2 HLD report.

## What was asked

Expose vendor-specific Agoda functionality through an API so each vendor can retrieve its own bookings. The essential boundary is that a vendor must not retrieve another vendor's records.

**Source boundary:** [Audit of this specific report](../../14-browser-source-audit.md#13-vendor-bookings-api); [original-source index](../../sources.md#round-2). This is a Senior Technical 2 HLD report. It gives no supplier count, traffic, date filters, TTL, or detailed follow-ups; those additions below are practice assumptions.

## 1. Clarifying questions

- How many vendors, request rate, booking volume, and retention?
- Current-state list or incremental change feed?
- Date/status/check-in filters and freshness?
- Vendor-specific fields/PII?
- Credential lifecycle and contractual quotas?

## 2. Functional requirements

- Each vendor retrieves only its bookings.
- Filter, paginate, and resume synchronization.
- Deliver cancellations/corrections.
- Version API/schema and audit access.
- Onboard/revoke vendor credentials and quotas.

## 3. Nonfunctional requirements

- Strict tenant isolation.
- Stable, replayable contract.
- External load isolated from checkout.
- 99.9% availability and bounded p99.
- Measurable freshness and reconciliation.

## 4. Capacity

At 20 vendors × 5 requests/minute:

```text
100/minute = 1.7 QPS
```

Use one multi-AZ relational serving cluster initially. Size storage from change volume/retention.

## 5. Entities

```text
vendor, vendor_scope, booking_projection,
booking_change, sync_checkpoint, access_audit
```

## 6. API

Prefer:

```http
GET /v1/bookings?checkin_from=&checkin_to=&cursor=
GET /v1/booking-changes?after=&limit=
```

The token determines vendor; a path `vendor_id` is redundant and potentially dangerous. Cursor is signed and vendor/filter-bound. A cursor older than retention gets `410 Gone`: resync from a snapshot, then replay from its `as_of_feed_seq`.

## 7. Database/indexes

- Dedicated vendor-safe projection from outbox/CDC.
- `booking_projection` primary `(vendor_id, booking_id)`.
- Updated index `(vendor_id, updated_at, booking_id)`.
- Check-in index `(vendor_id, checkin_date, booking_id)`.
- Change log `(vendor_id, feed_seq)`. Page by `feed_seq`, a contiguous per-vendor sequence that a single serial projector assigns in CDC commit order — never by an insert-time sequence, because a lower value can commit after a higher one and land behind the client's checkpoint. `watermark_feed_seq` is a closed watermark (nothing at or below it can appear later). Delivery is at-least-once; clients dedupe by `(booking_id, version)`.

## 8. Architecture

```mermaid
flowchart LR
    Booking --> Source[(OLTP + Outbox)]
    Source -. CDC in commit order .-> Projector["Serial projector (assigns feed_seq)"]
    Projector --> VendorDB[(Vendor Read Store)]
    Vendor --> Gateway[OAuth2 / mTLS / Rate Limit]
    Gateway --> API
    API --> VendorDB
    Recon --> Source
    Recon --> VendorDB
```

## 9. Components

Gateway establishes identity and quota; API validates filters/cursor; projection redacts/transforms; reconciler ensures source parity; audit records every vendor access without leaking PII.

## 10. Flow

```mermaid
sequenceDiagram
    participant V as Vendor
    participant G as Gateway
    participant A as API
    participant D as Read Store
    V->>G: GET changes + token
    G->>A: Authenticated vendor identity
    A->>D: vendor_id + after_feed_seq page
    D-->>V: Page + next signed cursor
```

## 11. Scaling/partitioning

Stateless API, pooled DB, time partitions for history. Future shard by vendor hash/dedicated large vendor only when measured limits require it.

## 12. Cache/queues

Cache JWK/policy/reference; response cache only measured common list pages with vendor key. CDC queue at-least-once; version dedup. Cache outage uses bounded store reads.

## 13. Failures

Credential revoked, cross-tenant cursor, lag, replica failure, CDC poison event, retry/page duplicate, and range abuse all have explicit rejection, freshness, replay, or throttling behavior.

## 14. Consistency/availability

Vendor view is eventually consistent; commit-ordered `feed_seq` plus change version provide convergence. Multi-AZ serving DB and stateless API maintain availability. Never read arbitrary external queries from checkout primary. RPO/RTO: booking OLTP RPO ≈ 0, RTO in minutes; the vendor read store is derived and rebuilt from a snapshot plus CDC replay.

## 15. Trade-offs

Current-state browse is convenient; change feed is robust for synchronization. Offer both with separate consistency contracts. A temporary replica is simpler than projection but retains coupling.

## Testing/security/metrics

Cross-vendor access, token/cert rotation, cursor tamper/expiry, late commits (commit order), duplicate/out-of-order changes, PII redaction, lag/failover, burst quota, and shadow migration. Track p99, throttle, auth failure, freshness, rows scanned, cursor errors, DLQ, and reconciliation.

## Follow-ups

**Why no vendor ID in URL?** Identity is already authenticated; avoid confused-deputy bugs.  
**How handle deletes?** Explicit tombstone change.  
**Exactly once?** At-least-once delivery and vendor dedup by booking/version.

**Interviewer checkpoint:** After deriving identity from the token, pause: "Does any credential act for several vendors, such as a channel manager?" If so, keep a path `vendor_id` and authorize it against the token's vendor set.

## Spoken close

> The API derives vendor identity from OAuth/mTLS and serves a vendor-safe CDC projection, not the booking primary. A signed `feed_seq` cursor over a commit-ordered feed gives replayable incremental synchronization with tombstones and explicit freshness. The initial relational design is enough for the stated scale, with quota, audit, and reconciliation as first-class features.

