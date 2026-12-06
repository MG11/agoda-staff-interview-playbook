# Review a Booking/Data-Fetching Design and Code

> **Source:** [LeetCode — Agoda Bangkok Staff Software Engineer, July–August 2025](https://leetcode.com/discuss/interview-experience/7082771) — browser-verified platform-round report covering architecture, REST/authentication, code review, and QA.

## What was asked

Review an existing booking/data-fetching architecture, REST contracts, authentication/connectivity, supplied code, and QA. Code discussion includes supplier Strategy and error handling. This is the report's platform review, not its separate concert flash-sale architecture question.

**Source boundary:** [Audit of this report's two prompts](../../14-browser-source-audit.md#12-booking-review-and-concert-flash-sale); [original-source index](../../sources.md#round-2). The supplied architecture and code are not reproduced in the audit; the worked design below is representative practice, not the original interview artifact.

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

Tenant derives from OAuth/mTLS. Use a keyset cursor for browse and a signed `feed_seq` cursor for sync, bounded ranges, explicit freshness, `429 Retry-After`, and `410 Gone` when a cursor is older than retention (resync from a snapshot, then replay from its `as_of_feed_seq`).

## 7. Database and indexes

- Stop arbitrary reads on primary.
- Short term: read replica with lag gate.
- Target: CDC-fed consumer-safe projection.
- Index supplier/tenant first, then update/check-in and unique ID.
- Immutable change log primary key `(tenant_id, feed_seq)`.
- Page by `feed_seq`, a contiguous per-tenant sequence that a single serial projector assigns in CDC commit order — never by an insert-time sequence, because a lower value can commit after a higher one and land behind the client's checkpoint. `watermark_feed_seq` is a closed watermark (nothing at or below it can appear later). Delivery is at-least-once; clients dedupe by `(booking_id, version)`.

## 8. Architecture

```mermaid
flowchart LR
    Writer[Booking Writes] --> DB[(OLTP + Outbox)]
    DB -. CDC in commit order .-> Log[(Change Log)]
    Log --> Projector["Serial projector (assigns feed_seq)"]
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
    D->>P: CDC event in commit order
    P->>P: Assign next feed_seq, conditional version apply
    C->>P: GET changes
    P-->>C: Page by feed_seq + cursor + watermark
```

## 11. Scaling and partitioning

Stateless APIs, pooled clients, tenant/time partitions, optional supplier shards at measured thresholds. Keep rebuild bandwidth/headroom and hot-tenant isolation.

## 12. Cache and queues

Cache config/reference and measured hot reads only; include tenant/auth/filter/schema in key. Queue projection/exports. Typed retry with deadlines and idempotent event application. Cache outage should degrade, not return incorrect data.

## 13. Failures

Primary/replica lag, CDC backlog, poison event, cursor tampering, oversized query, cache loss, and process death after DB write are handled with explicit lag, DLQ/repair, signed cursors, admission, and outbox replay.

## 14. Consistency/availability

Projection is eventual with measurable lag and ordered versions. API remains available on existing projection during OLTP outage. Do not silently violate freshness; return declared stale or unavailable. RPO/RTO: booking OLTP RPO ≈ 0 (synchronous/quorum replication), RTO in minutes; the projection is rebuilt from a snapshot plus CDC replay, so its RTO is the catch-up time.

## 15. Trade-offs

Replica is cheap migration; CDC projection is durable external boundary. Offset pagination is simpler but unsafe/slow under change; use keyset for browse and a commit-ordered `feed_seq` cursor for sync.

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

## Representative code review (not the actual interview code)

A plausible Python 3 handler with the flaws this round typically probes:

```python
@app.get("/v1/bookings")
def list_bookings():
    tenant_id = request.args["tenant_id"]                         # F1
    start, end = request.args["from"], request.args["to"]         # F2
    offset = int(request.args.get("page", 0)) * 100
    key = f"bookings:{offset}"                                    # F3
    if (hit := cache.get(key)) is not None:
        return hit
    try:
        rows = db.query(
            "SELECT * FROM bookings WHERE tenant_id = %s AND checkin_date "  # F8
            "BETWEEN %s AND %s ORDER BY checkin_date LIMIT 100 OFFSET %s",   # F4
            (tenant_id, start, end, offset))
        result = [r | {"property": property_api.get(r["property_id"])} for r in rows]  # F5
    except Exception:                                             # F6
        result = []
    cache.set(key, result, ttl=60)
    return result
```

| # | Flaw | Impact | Minimal fix | Test |
| --- | --- | --- | --- | --- |
| F1 | Tenant from a query parameter | Any client reads another tenant's bookings | Derive tenant from the OAuth/mTLS principal | Tenant A's token with `tenant_id=B` returns only A's data |
| F2 | Unbounded `from`/`to` | Full scans and timeouts | Validate the range (for example ≤ 90 days) and `limit`; otherwise `400` | 91-day range → `400` |
| F3 | Cache key `bookings:{offset}` | Cross-tenant leak; wrong filters served | Key on API version, tenant, normalized filters, cursor, and schema version | Two tenants, same page → separate entries |
| F4 | `OFFSET` over a mutable table, no unique tiebreaker | Inserts/deletes shift rows, causing skips and duplicates; cost grows with offset | Keyset cursor on `(checkin_date, booking_id)` | Delete a page-1 row before page 2: OFFSET skips a row, keyset does not |
| F5 | Per-row property call | N+1 calls with no deadline | One batched call under a deadline, or denormalize in the projection | 100 rows → 1 call; timeout → typed error |
| F6 | `except Exception` → `[]`, then cached | Outage looks like "no bookings" for 60 seconds | Typed errors → `503` (or partial with completeness metadata); never cache failures | Dependency timeout → `503`, nothing cached |
| F7 | Sync endpoint (not shown) pages `WHERE id > :after_id` on an identity column | If a lower id commits after a higher id was checkpointed, it is silently lost | Commit-ordered `feed_seq` cursor from a serial projector | A = 101 commits after B = 102 is checkpointed → A still delivered |
| F8 | `SELECT *` | Leaks guest PII; couples clients to the internal schema | Explicit supplier-safe columns or projection | Contract test asserts redacted fields |

## Testing/metrics

Cursor concurrent-update and commit-order tests, cross-tenant negatives, outbox duplicate/replay, replica lag, cache outage, dependency timeout, schema compatibility, shadow comparison, and canary. Measure API p99/errors, rows scanned, lag, cursor failures, quota, DLQ, and reconciliation age.

## Follow-ups

**Why not return empty on supplier failure?** It is indistinguishable from valid no data and can be cached.  
**Why DI?** Explicit lifetime/pooling/policy and deterministic tests.  
**Migration?** Guardrails -> replica -> shadow CDC -> reconcile -> canary -> retire old path.

**Interviewer checkpoint:** Before reviewing the code, pause: "Is this endpoint a current-state browse or an incremental sync?" That decides keyset versus commit-ordered `feed_seq` pagination.

## Spoken close

> I first correct tenant/security, HTTP semantics, and false-success failure handling. Then I protect booking writes with a replica and evolve to a CDC projection with a signed `feed_seq` cursor over a commit-ordered feed. The code keeps orchestration separate from injected repositories/connectors, and production readiness is proven through replay, lag, tenant, failure, and canary tests.

