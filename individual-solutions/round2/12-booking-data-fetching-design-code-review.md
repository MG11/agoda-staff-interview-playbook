# Review a Booking/Data-Fetching Design and Code

> **Source:** [LeetCode — Agoda Bangkok Staff Software Engineer, July–August 2025](https://leetcode.com/discuss/interview-experience/7082771) — browser-verified platform-round report covering architecture, REST/authentication, code review, and QA.

## 1. Clarifying questions

- Who consumes the data: suppliers, internal services, or customers?
- Pull current state, incremental changes, or exports?
- Scale, freshness, retention, tenant/PII boundaries?
- Existing API/database and allowed migration?
- Which code language and external dependencies?

## 2. Functional requirements

- Securely retrieve bookings by bounded filters.
- Stable pagination/incremental synchronization.
- Isolate reads from booking writes.
- Handle dependency failures explicitly.
- Refactor code for testability and supplier extensibility.

## 3. Nonfunctional requirements

- No data leakage or false empty success.
- Booking write availability unaffected by reads.
- Backward-compatible API and schema.
- Bounded latency/resource use.
- Replay, reconciliation, observability, and safe rollout.

## 4. Capacity

Use supplied numbers if available. For 100 requests/minute:

```text
1.7 QPS average; 17 QPS at 10× burst
```

Query shape and data retention matter more than API QPS.

## 5. Entities

```text
booking, booking_change, consumer_partner,
cursor/checkpoint, projection_checkpoint, audit_event
```

The transactional booking is authoritative; external/read projections are derived.

## 6. API

```http
GET /v1/bookings?checkin_from=&checkin_to=&status=&cursor=
GET /v1/booking-changes?after=&limit=
```

Tenant derives from OAuth/mTLS. Use keyset/sequence cursor, bounded ranges, explicit freshness, `429 Retry-After`, and `410` cursor expiry/restart.

## 7. Database and indexes

- Stop arbitrary reads on primary.
- Short term: read replica with lag gate.
- Target: CDC-fed consumer-safe projection.
- Index supplier/tenant first, then update/check-in and unique ID.
- Immutable change log primary key `(tenant_id, sequence)`.

## 8. Architecture

```mermaid
flowchart LR
    Writer[Booking Writes] --> DB[(OLTP + Outbox)]
    DB -. CDC .-> Log[(Change Log)]
    Log --> Projector
    Projector --> Read[(Read Projection)]
    Consumer --> Edge[Auth / Quota]
    Edge --> API[Data API]
    API --> Read
```

## 9. Components

- API contract boundary protects internal schema.
- Projector redacts/denormalizes.
- Reconciler catches missing/stale records.
- Gateway authenticates and bounds work.
- Connector/repository interfaces isolate side effects in code.

## 10. Flow

```mermaid
sequenceDiagram
    participant W as Booking Writer
    participant D as DB + Outbox
    participant P as Projection
    participant C as Consumer
    W->>D: Commit state/version
    D->>P: CDC event
    P->>P: Conditional version apply
    C->>P: GET changes
    P-->>C: Ordered page + checkpoint
```

## 11. Scaling and partitioning

Stateless APIs, pooled clients, tenant/time partitions, optional supplier shards at measured thresholds. Keep rebuild bandwidth/headroom and hot-tenant isolation.

## 12. Cache and queues

Cache config/reference and measured hot reads only; include tenant/auth/filter/schema in key. Queue projection/exports. Typed retry with deadlines and idempotent event application. Cache outage should degrade, not return incorrect data.

## 13. Failures

Primary/replica lag, CDC backlog, poison event, cursor tampering, oversized query, cache loss, and process death after DB write are handled with explicit lag, DLQ/repair, signed cursors, admission, and outbox replay.

## 14. Consistency/availability

Projection is eventual with measurable lag and ordered versions. API remains available on existing projection during OLTP outage. Do not silently violate freshness; return declared stale or unavailable.

## 15. Trade-offs

Replica is cheap migration; CDC projection is durable external boundary. Offset pagination is simpler but unsafe/slow under change; cursor/sequence is recommended.

## Code review

Review order:

1. Tenant missing in query/cache.
2. GET used for mutation or invalid REST contract.
3. Broad catch returns empty/success.
4. Missing timeout/idempotency/retry classification.
5. New HTTP/DB client per call.
6. Global mutable cache and TTL unit errors.
7. Supplier `if/else` instead of injected strategy registry.
8. String-built SQL and missing transaction.

Give `observation -> impact -> minimum fix -> test`, not only a rewrite.

## Testing/metrics

Cursor concurrent-update tests, cross-tenant negatives, outbox duplicate/replay, replica lag, cache outage, dependency timeout, schema compatibility, shadow comparison, and canary. Measure API p99/errors, rows scanned, lag, cursor failures, quota, DLQ, and reconciliation age.

## Follow-ups

**Why not return empty on supplier failure?** It is indistinguishable from valid no data and can be cached.  
**Why DI?** Explicit lifetime/pooling/policy and deterministic tests.  
**Migration?** Guardrails -> replica -> shadow CDC -> reconcile -> canary -> retire old path.

## Spoken close

> I first correct tenant/security, HTTP semantics, and false-success failure handling. Then I protect booking writes with a replica and evolve to a CDC projection with a signed sequence cursor. The code keeps orchestration separate from injected repositories/connectors, and production readiness is proven through replay, lag, tenant, failure, and canary tests.

