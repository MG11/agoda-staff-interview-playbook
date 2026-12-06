# Review a Booking/Data-Fetching Design and Code

> **Source:** [LeetCode — Agoda Bangkok Staff Software Engineer, July–August 2025](https://leetcode.com/discuss/interview-experience/7082771) — browser-verified platform-round report covering architecture, REST/authentication, code review, and QA.

## What was asked

Review an existing booking/data-fetching architecture, REST contracts, authentication/connectivity, supplied code, and QA. Code discussion includes supplier Strategy and error handling. This is the report's platform review, not its separate concert flash-sale architecture question.

**Source boundary:** [Audit of this report's two prompts](../../14-browser-source-audit.md#12-booking-review-and-concert-flash-sale); [original-source index](../../sources.md#round-2). The supplied architecture and code are not reproduced in the audit; the worked design below is representative practice, not the original interview artifact.

## Beginner guide: Atlas needs a page of bookings it can trust

Atlas, tenant T12, downloads bookings for future check-ins. Booking B12 changes dates
while Atlas is paging. A property-details service then times out.
Atlas must not lose B12's change or interpret that timeout as "you have no bookings."

**Actors:** booking writer, Atlas/consumer, edge/API, projection workers,
property/dependency services in the representative code, and QA/operators.
**Scope:** review booking-data retrieval, REST/auth/connectivity, code, and release safety.
**Excluded:** the same report's concert flash-sale question and a claim that the supplied code was Python.
The report's original diagram/code are not reproduced.
The consumer identity, CDC design, numeric examples, and annotated Python handler below are representative practice.
Ask whether the real consumer browses current state or synchronizes changes before choosing pagination.

**Simple goal:** authorized, bounded reads that are honest about data, age, and failure.
Read the issue explanations and section 8 walkthrough; then compare browse versus sync APIs.
Use the representative code table to connect each finding to a minimal fix and a failing test.

| Term | Meaning for Atlas |
| --- | --- |
| Browse / sync | List current matching records / learn every change since a saved position |
| Keyset / feed cursor | Continue after a stable ordered tuple / bookmark immutable published changes |
| OLTP / outbox / CDC | Authoritative transaction DB / pending event saved with state / committed-log capture |
| Projection / checkpoint | Consumer-safe derived view / worker progress saved with its data |
| N+1 | One page query followed by one extra dependency request per row |
| DTO / PII | Explicit external response model / personal guest information |
| Typed failure / DLQ | Error with distinct meaning / quarantine for unprocessable events |
| DI / strategy | Explicit supplied dependency / replaceable supplier-specific behavior |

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

## Explained issues: explain the consequence of each review finding

The following scenarios apply to the representative handler/design, not an invented list
of confirmed defects in the source's undisclosed artifacts.

### Caller tenant and incomplete cache key bypass isolation

**Meaning:** request input cannot establish ownership, and cached pages need the same security context as DB reads.
**Example:** Atlas requests `tenant_id=T13`, or receives T13's page from `bookings:0`.
**Impact:** guest data leaks even if the handler has valid authentication.
**Fix:** derive/authorize tenant from trusted principal and include tenant, filters,
cursor, API/schema/auth context in cache identity.
**Trade-off:** channel managers require explicit authorized tenant sets; correct high-cardinality
sync keys may have so little reuse that no response cache is preferable.

### A moving list cannot automatically support synchronization

**Meaning:** browsing and receiving all changes are separate contracts.
**Example:** B12 moves out of Atlas's check-in window between pages.
**Impact:** a missed amendment leaves Atlas with the old dates.
**Fix:** keyset with unique tie-breaker for documented browse traversal;
commit-ordered immutable feed with version/operation for sync.
**Trade-off:** keyset is efficient but not a strict snapshot of changing filter membership;
strict snapshot browsing needs additional snapshot state.

### Insert-time ID cursors can lose a committed event forever

**Meaning:** sequence allocation happens before transaction completion.
**Example:** ID 101 commits after Atlas has received and checkpointed 102.
**Impact:** the sync endpoint never returns 101.
**Fix:** serial post-commit feed publication with closed watermark and atomically saved
source checkpoint; client advances only after durable page application.
**Trade-off:** retention expiry forces explicit snapshot-plus-feed recovery;
duplicates are acceptable only with identity/version dedupe.

### A page-size limit does not bound query or dependency cost

**Meaning:** fetching 100 rows can still scan years of data and make 100 property calls.
**Example:** Atlas requests a huge range; each row performs an unbounded property API lookup.
**Impact:** occupied DB connections, threads, and sockets threaten booking writes.
**Fix:** range/execution/admission bounds, tenant-leading indexes, pooled resources,
batch property data or denormalize it under a freshness contract.
**Trade-off:** denormalized property facts can lag; batching needs explicit partial/failure semantics.

### Catching everything and returning `[]` changes the business meaning

**Meaning:** failure is being represented as a valid empty booking set.
**Example:** the property service times out, `except Exception` caches no bookings for a minute.
**Impact:** Atlas may delete local reservations or stop syncing while dashboards show success.
**Fix:** typed dependency errors, explicit unavailable/partial status where appropriate,
and never cache transient failure as absence.
**Trade-off:** visible errors require client retry/backoff behavior, but are safer than invisible misinformation.

### Internal entities and convenience abstractions can expose unintended behavior

**Meaning:** `SELECT *` and supplier branches couple external contracts to private implementation.
**Example:** adding an internal fraud field automatically includes it in the response.
**Impact:** data exposure and partner parser breakage during internal changes.
**Fix:** explicit DTO/field mapping and injected repositories/connectors with managed lifetimes;
contract-test permitted fields and error mapping.
**Trade-off:** extra mapping code is a deliberate contract boundary, not pointless duplication.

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

### Architecture walkthrough: background preparation versus a consumer GET

This is a representative conceptual target, not the actual supplied interview architecture.
The sequence diagram abbreviates GET as Consumer → Projection; actual requests go through
Edge and Data API, and stores do not authenticate external HTTP clients on their own.
Solid log/projector arrows represent background processing despite their line style.

| Component / arrow | Responsibility |
| --- | --- |
| Booking Writes → OLTP + Outbox | Commit B12 state/version and pending event together |
| DB → CDC → Change Log | Retain committed source changes in intended publication order |
| Log → Serial projector | Map allowed fields and assign per-tenant published `feed_seq` |
| Projector → Read Projection | Save current/feed data, dedupe, and source/sequence progress atomically |
| Consumer → Auth/Quota | Establish identity, authorization, and admission bounds |
| Edge → Data API | Pass trusted consumer context and requested browse/sync parameters |
| API → Read Projection | Execute bounded authorized queries and return explicit freshness |

OLTP owns booking truth. Projection owns the external serving/feed contract, not independent bookings.
Reconciliation, worker checkpoints, cache/config authority, and exports are not separately drawn;
their responsibilities still follow the entities/failure sections rather than disappearing.
Reconciliation compares source and derived versions at meaningful cutoffs and repairs the copy.

**Happy path:**

1. Writer updates B12 and outbox in one transaction.
2. Committed CDC reaches the log; the customer write does not await Atlas downloading it.
3. Serial projector builds tenant-safe state/feed entries and saves progress with the batch.
4. Atlas GET passes identity/quota checks and API cursor/range/retention validation.
5. API chooses current browse or immutable sync query according to endpoint contract.
6. It serializes explicit external fields with a bookmark and meaningful freshness.
7. Atlas applies sync records by identity/version, then stores its checkpoint.

**Update/cancellation:** a date amendment creates a new feed version even when browse membership changes.
Cancellation remains explicit; physical deletion requires retained tombstone.
An expired feed position gets `410` and coordinated consistent snapshot plus replay.
Browse-keyset expiry/restart is a different recovery from missed change-feed retention.

**Failure recovery:** an interrupted projection batch replays from its stored source checkpoint.
Duplicates do not create another published change; stale competing owners need write-boundary fencing.
Lag is visible and checked against declared freshness tolerance.
A lost API response leaves Atlas at its last durable checkpoint.
Dependency enrichment failure returns a typed error or clearly approved partial contract,
not empty data; deterministic mapper bugs require corrected replay/reconciliation.

**Sync versus async:** Data API reads prepared state synchronously.
CDC/projector/rebuild/reconciliation/export work runs independently.
A replica can be a first migration step with bounded queries and lag gating;
full projection isolates schema/workload better but adds lag, storage, and replay operations.
Production validation should show which promise each test proves, not merely name test categories.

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

## Learning resources

Question evidence: [original report](https://leetcode.com/discuss/interview-experience/7082771)
and [specific audit](../../14-browser-source-audit.md#12-booking-review-and-concert-flash-sale).
**Technical learning, not evidence of supplied code:**

- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): learn safe retrieval, mutations, and explicit response semantics.
- [PostgreSQL indexes](https://www.postgresql.org/docs/current/indexes.html): understand tenant-leading query access and why LIMIT alone does not bound work.
- [Transactional Outbox](https://microservices.io/patterns/data/transactional-outbox.html): learn the state/event atomicity boundary.
- [PostgreSQL transaction information](https://www.postgresql.org/docs/current/functions-info.html): understand transaction snapshots behind reliable publication order.

## Spoken close

> I first correct tenant/security, HTTP semantics, and false-success failure handling. Then I protect booking writes with a replica and evolve to a CDC projection with a signed `feed_seq` cursor over a commit-ordered feed. The code keeps orchestration separate from injected repositories/connectors, and production readiness is proven through replay, lag, tenant, failure, and canary tests.

