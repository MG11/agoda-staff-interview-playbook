# Supplier Booking API and Java Code Review

> **Source:** [LeetCode — Agoda Staff Software Engineer Interview Experience](https://leetcode.com/discuss/post/8292630) — browser-verified May 25, 2026 Staff platform/system-design report specifying 10–20 suppliers and roughly 100 peak requests/minute.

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
  supplier_id, sequence, booking_id, version,
  operation, changed_at, payload, source_event_id
)
```

Primary key `(supplier_id, sequence)`; unique source event; current projection keyed `(supplier_id, booking_id)`.

## 6. API

```http
GET /v1/booking-changes?after=<signed-cursor>&limit=500
```

Supplier identity comes from OAuth2 client credentials/mTLS. Cursor binds tenant, filters, upper sequence, last sequence, and expiry. Use bounded filters and documented errors/retry.

## 7. Database and indexes

- Quick migration: monitored read replica.
- Target: CDC-fed supplier-safe read store.
- Index update/check-in access paths with supplier first.
- Keep tombstones/log retention through client replay SLA.

## 8. Architecture

```mermaid
flowchart LR
    Booking --> DB[(Booking DB + Outbox)]
    DB -. CDC .-> Log[(Change Log)]
    Log --> Projection[Projection Workers]
    Projection --> Read[(Supplier Read DB)]
    Supplier --> Gateway[Auth / Quota]
    Gateway --> API[Booking API]
    API --> Read
```

## 9. Components

Gateway handles identity/quota; projection handles schema/redaction/version; API handles cursor contract; reconciliation detects divergence. The read replica is a transitional optimization, not the long-term external boundary.

## 10. Flow

```mermaid
sequenceDiagram
    participant B as Booking Service
    participant D as DB + Outbox
    participant P as Projector
    participant S as Supplier API
    B->>D: Commit booking/version
    D->>P: CDC event
    P->>P: Idempotent version upsert
    S->>P: Read ordered changes
    P-->>S: Page + checkpoint
```

## 11. Scaling and partitioning

Stateless Java API, connection pools, multi-AZ DB, time-partition history. Shard by supplier only after measured storage/IO/recovery/noisy-neighbor trigger.

## 12. Cache and queues

Cache policy/JWK/reference data, not every unique cursor response. CDC is at-least-once; retries use event identity/version. Cache failure bypasses with bounded load.

## 13. Failures

CDC lag, poison event, replica lag, tampered cursor, credential revocation, and oversized ranges all have explicit behavior/alerts. Do not return false empty data on dependency error.

## 14. Consistency/availability

OLTP is authoritative; supplier projection is eventually consistent with measurable lag. Change sequence gives replayable convergence. Multi-AZ serving DB and API provide availability.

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

Refactor shape:

```java
interface SupplierConnector {
    SupplierId id();
    List<BookingChange> fetch(ChangeQuery query, Deadline deadline);
}
```

Inject an immutable `Map<SupplierId, SupplierConnector>`, cache, repository, clock, and policy. Orchestration owns pagination/partial behavior; connector owns protocol/auth/normalization.

## Testing/metrics

Unit cursor/TTL/policy, component DB/CDC, connector contract, cross-tenant security, replay/duplicate, lag/failover, and canary comparison. Track projection lag, supplier/API p99, cache behavior, quota, invalid cursor, DLQ, and reconciliation.

## Follow-ups

**Why DI beyond mocks?** Explicit client lifetime, pooling, policy, and replaceable supplier boundaries.  
**What exception handling?** Typed domain failures; unexpected errors log/alert and do not become empty success.  
**Factory or strategy?** Connector strategy selected from a DI registry; factory only composes instances.

## Spoken close

> I would first fix tenant identity, GET/change-feed semantics, bounded queries, and external isolation. The target is a CDC-fed relational projection, not sharding at 1.7 QPS. In Java, supplier behavior moves behind injected connector strategies with typed failure, deadlines, reusable clients, and deterministic TTL/cursor tests.

