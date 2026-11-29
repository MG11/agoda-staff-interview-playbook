# Round 2 — Supplier Platform, APIs, and Existing-System Review

This is the highest-value Round 2 preparation. It covers the reported supplier-bookings API, flight search/booking review, vendor search with one-hour validity, product collector, vendor-specific bookings, and internal/external hotel inventory.

---

# Part A — Master answer: external supplier bookings API

## 1. Clarify and establish invariants

Assume:

- 10–20 external suppliers.
- Approximately 100 API requests/minute, with bursts.
- A supplier can retrieve only its own bookings.
- Filters include bookings changed in a time range and check-ins in a date range.
- Suppliers perform incremental synchronization.
- Booking writes are performed by internal checkout/booking systems.
- Seconds-to-minutes freshness is acceptable unless the interviewer says otherwise.

Core invariants:

1. No supplier can read another supplier's data.
2. The external API must not endanger checkout or the transactional booking store.
3. Incremental synchronization must not silently lose an update.
4. Duplicate delivery is acceptable; inconsistent or missing delivery is not.
5. The contract must remain backward compatible for external clients.

Say explicitly:

> At roughly 1.7 requests/second, raw request scale is modest. The important problems are isolation, a stable synchronization contract, protecting the transactional path, and operating safely when CDC or replicas lag. I would not start with database sharding solely because it was mentioned in the prompt.

## 2. Identify problems in the intentionally weak design

Suppose the supplied design is:

```text
Supplier -> External API -> Internal Booking API -> Primary Booking DB
```

Prioritize findings:

### Critical

- A caller-provided `supplier_id` may enable cross-tenant data access.
- `POST /getBookings` misrepresents a safe read and impairs normal HTTP caching/observability semantics.
- External traffic shares the same API/database path as checkout writes, so an external spike can affect revenue-critical booking creation.
- No stable pagination/synchronization contract can skip or duplicate changing rows.
- Missing authentication, authorization, field filtering, audit, and rate limits.

### High

- Unbounded queries over large date ranges.
- Offset pagination degrades at depth and changes under concurrent writes.
- Direct schema coupling exposes internal booking changes to external partners.
- No lag/freshness signal, tombstone handling, retry contract, or reconciliation.
- A single API instance/database is a failure and scaling bottleneck.

### Medium

- No cache policy, request quotas, SLOs, dashboards, versioning, or rollout strategy.
- No data lifecycle, partitioning, or archive policy.

## 3. External API contract

Prefer deriving the supplier from the authenticated principal:

```http
GET /v1/bookings?updated_after=2026-11-29T10:00:00Z
                 &updated_before=2026-11-29T11:00:00Z
                 &checkin_from=2026-12-01
                 &checkin_to=2026-12-31
                 &status=CONFIRMED
                 &limit=200
                 &cursor=eyJ...
Authorization: Bearer <OAuth2 client-credentials token>
X-Correlation-Id: ...
```

Do not trust `supplier_id` in the URL or query. If business requirements retain `/suppliers/{supplier_id}/bookings`, authorize that path value against the token and include it in every storage predicate.

Example response:

```json
{
  "data": [
    {
      "booking_id": "bkg_123",
      "version": 17,
      "status": "CONFIRMED",
      "checkin_date": "2026-12-03",
      "updated_at": "2026-11-29T10:13:42.381Z",
      "property": {
        "supplier_property_id": "P-908"
      }
    }
  ],
  "page": {
    "next_cursor": "opaque-signed-token",
    "sync_upper_sequence": 918273,
    "has_more": true
  },
  "freshness": {
    "projection_as_of": "2026-11-29T10:59:57.125Z"
  }
}
```

Errors:

| Status | Meaning |
| --- | --- |
| `400` | Invalid range/filter/limit |
| `401` | Missing or invalid client identity |
| `403` | Valid identity lacks booking scope |
| `410` | Cursor or sync token expired; restart from documented checkpoint |
| `429` | Quota exceeded, with `Retry-After` |
| `503` | Serving projection unavailable or too stale for contract |

Use bounded ranges, for example:

- `limit`: 1–500.
- `updated` range: maximum 24 hours.
- `checkin` range: maximum 90 days.
- Cursor lifetime: long enough to finish a sync, for example 24 hours.

## 4. Cursor pagination and incremental synchronization

Offset pagination is incorrect for a changing data set and becomes increasingly expensive.

For **incremental synchronization**, page an immutable per-supplier change log, not a mutable current-state table. Capture the current upper sequence on the first request and keep it in every cursor:

```text
(sequence ASC)
```

The opaque, authenticated cursor contains:

```json
{
  "tenant": "supplier-17",
  "filter_hash": "...",
  "upper_sequence": 918273,
  "last_sequence": 918000,
  "expires_at": "2026-11-30T11:00:00Z"
}
```

Sign or encrypt the cursor. Validate tenant and filter hash on every page.

Query:

```sql
SELECT ...
FROM supplier_booking_change
WHERE supplier_id = :supplier_id
  AND sequence > :last_sequence
  AND sequence <= :upper_sequence
ORDER BY sequence
LIMIT :limit_plus_one;
```

This gives stable page boundaries because log rows do not move after insertion. Each record includes `booking_id`, `version`, operation (`UPSERT`/`DELETE`), and current supplier-safe payload. Cancellations/deletions are explicit tombstones. The client stores the returned checkpoint only after applying the whole page.

For a **current-state browse** such as future check-ins, keyset pagination on a unique indexed tuple such as `(checkin_date, booking_id)` is efficient, but do not call it a snapshot while rows can change. If strict snapshot semantics are required, persist a server-side/materialized snapshot or use a database snapshot token that remains valid across pages. Otherwise document weak traversal semantics and direct synchronization clients to the change feed.

Preferred external synchronization model:

```http
GET /v1/booking-changes?after=<opaque-sequence>&limit=500
```

Do not promise exactly-once delivery over HTTP. Promise ordered, replayable, at-least-once delivery and give clients stable deduplication identifiers.

## 5. Target architecture

```mermaid
flowchart LR
    subgraph BookingDB[Booking OLTP transactional boundary]
        Primary[(Booking tables)]
        Outbox[(Outbox table)]
    end
    Checkout[Checkout / Internal Booking API] -->|same local transaction| Primary
    Checkout -->|same local transaction| Outbox
    Outbox -. CDC .-> Kafka[(Booking Change Log)]
    Kafka -. booking events .-> Projector[Supplier Projection Workers]
    Projector --> Serving[(Supplier Booking Read Store)]
    Projector --> Checkpoints[(Projection Checkpoints)]

    Supplier[External Supplier] --> Edge[WAF / API Gateway]
    Edge --> Auth[OAuth2 + mTLS / Policy]
    Auth --> API[Supplier Booking API]
    API --> Limiter[Per-supplier Quota]
    API --> Serving
    API --> Config[(Partner Config Cache)]

    Reconciler[Reconciliation Job] --> Primary
    Reconciler --> Serving
```

### Why a CDC-fed read model

- Protects booking writes from external reads.
- Gives the external contract an independent schema and retention policy.
- Precomputes supplier-safe fields and redaction.
- Enables replay, backfill, and reconciliation.
- Scales reads independently.
- Makes lag observable as a product contract.

The cost is eventual consistency and extra operational components. That is acceptable if the freshness SLA allows it.

### CDC bootstrap and cutover

Do not start CDC after an uncoordinated backfill; that creates a missing or duplicated handoff window.

1. Capture a source log position/LSN and start retaining changes from it.
2. Take a database-consistent snapshot at that position.
3. Load the projection idempotently, preserving booking versions and tombstones.
4. Replay CDC from the captured position and catch up to the live head.
5. Reconcile counts, versions, and checksums before shadow/canary reads.
6. Retain source logs and deletion tombstones until every backfill partition is complete and verified.

Repeatable backfill checkpoints and version-conditional upserts make restart safe.

## 6. Read replica versus dedicated read model

### Read replica

Good first phase when:

- Traffic and query complexity are low.
- External schema closely matches internal data.
- Seconds of lag are acceptable.
- The team needs a fast, low-risk migration away from the primary.

Risks:

- Still shares schema, database cluster, and operational failure domain.
- External query/index needs can burden replication.
- Replica lag can become unbounded during incidents.
- Internal schema changes leak into an external contract.
- Redaction and denormalization become awkward.

### CDC-fed projection

Prefer for the durable target when:

- External clients require stable contracts.
- Retention/query shape differs from OLTP.
- Tenant-safe denormalization is needed.
- External availability should not follow checkout database availability.
- Replay and reconciliation matter.

Staff-level recommendation:

> I would migrate traffic from the primary to a read replica first if time-to-safety is urgent, then build the CDC projection as the stable boundary. The migration trigger is not API QPS alone; it is query impact, schema coupling, lag incidents, or external-SLA requirements.

## 7. Data model and indexes

Current-state projection:

```sql
CREATE TABLE supplier_booking_projection (
    supplier_id         BIGINT      NOT NULL,
    booking_id          UUID        NOT NULL,
    booking_version     BIGINT      NOT NULL,
    status              TEXT        NOT NULL,
    checkin_date        DATE        NOT NULL,
    checkout_date       DATE        NOT NULL,
    updated_at          TIMESTAMPTZ NOT NULL,
    source_event_id     UUID        NOT NULL,
    deleted             BOOLEAN     NOT NULL DEFAULT FALSE,
    payload             JSONB       NOT NULL,
    PRIMARY KEY (supplier_id, booking_id)
);

CREATE INDEX supplier_booking_updated_idx
    ON supplier_booking_projection
       (supplier_id, updated_at, booking_id);

CREATE INDEX supplier_booking_checkin_idx
    ON supplier_booking_projection
       (supplier_id, checkin_date, booking_id)
    WHERE deleted = FALSE;
```

Idempotent projection update:

```sql
INSERT INTO supplier_booking_projection (...)
VALUES (...)
ON CONFLICT (supplier_id, booking_id) DO UPDATE
SET ...
WHERE EXCLUDED.booking_version >
      supplier_booking_projection.booking_version;
```

For immutable changes:

```text
supplier_booking_change(
  supplier_id,
  sequence,
  booking_id,
  booking_version,
  operation,
  changed_at,
  payload
)
```

Partition large change history by time, optionally subpartition/hash by `supplier_id`. Archive old immutable changes to object storage according to contract.

Use database row-level security only as defense in depth. Correct tenant predicates and service authorization remain mandatory.

## 8. Replication, partitioning, and sharding

At 100 requests/minute:

- One multi-AZ relational primary plus replicas is enough for the serving store in most cases.
- Use connection pooling and stateless API replicas.
- Partition history by month if retention and maintenance justify it.
- A supplier-leading index provides tenant locality.

Define sharding triggers:

- Working set no longer fits the chosen database/IO budget.
- Write or compaction throughput saturates despite vertical tuning.
- A single tenant causes unacceptable noisy-neighbor impact.
- Recovery/maintenance windows exceed SLO.
- Geographic/data-residency requirements demand placement.

If needed, shard by `hash(supplier_id)` for isolation and routing. A supplier with disproportionately large volume may require dedicated placement or a composite shard key. Do not shard by booking ID if the primary query always starts with supplier.

Replication policy:

- Synchronous multi-AZ replication for the serving primary where supported.
- Asynchronous read replicas for scale.
- Route reads only to replicas whose lag is within the API freshness budget.
- On excessive lag, either route to the serving primary, return a declared stale response, or fail with `503`; never silently violate the contract.

## 9. Authentication and tenant isolation

Recommended:

- OAuth 2.0 client credentials for scoped API authorization.
- mTLS for partner identity and transport-level trust where operationally feasible.
- Short-lived access tokens, rotated client credentials/certificates, and a revocation process.
- Scopes such as `bookings.read`, field-level policy, and supplier identity bound to the token.
- WAF, request-size/range limits, audit logs, and per-client anomaly alerts.
- Encrypt data in transit and at rest; tokenize or omit unnecessary guest PII.

Every cache key, query, metric label policy, audit record, and cursor must preserve the tenant boundary. Avoid high-cardinality raw supplier/booking IDs in general metrics; use controlled labels and trace attributes.

## 10. Rate limiting and overload

Use hierarchical token buckets:

1. Global API capacity.
2. Per-supplier contract quota.
3. Per-endpoint cost quota.
4. Concurrency limit for expensive exports/ranges.

Return:

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 10
X-RateLimit-Limit: 120
X-RateLimit-Remaining: 0
```

Protect the database with:

- Maximum page/range size.
- Query timeout.
- Bounded API worker/connections.
- Admission control before the database.
- Load shedding for noncritical export operations.

## 11. Caching

For incremental booking queries, a response cache often has low value because cursors and time windows are high-cardinality and freshness-sensitive.

Cache:

- Partner configuration and policy.
- Token introspection/JWKs with safe expiry.
- Schema/reference data.
- Possibly common first-page future check-in queries for 15–60 seconds if measured hit rate justifies it.

Cache key must include:

```text
API version
supplier identity
normalized filters
authorization/data-shape version
cursor or snapshot watermark
```

Never omit supplier identity. Add TTL jitter to avoid synchronized expiry. Use single-flight/request coalescing for expensive misses. Treat Redis loss as a performance event, not a correctness event.

## 12. Critical flows

### Booking update to external availability

1. Internal booking transaction commits booking and outbox row atomically.
2. CDC publishes an event with booking ID, version, supplier, and operation.
3. Projector validates schema and applies only a newer version.
4. Projector advances a durable partition checkpoint after applying data.
5. API reports `projection_as_of` so freshness is observable.
6. Reconciliation compares authoritative and projected counts/versions and repairs gaps.

### Supplier incremental sync

1. Gateway authenticates client and derives supplier.
2. Rate limiter admits request.
3. API verifies cursor signature, tenant, filter hash, and expiry.
4. API queries by `(supplier_id, sequence)` or keyset tuple.
5. API returns records, next cursor/checkpoint, and freshness.
6. Supplier applies records idempotently and persists checkpoint.

## 13. Failure scenarios

| Failure | Behavior |
| --- | --- |
| Booking DB unavailable | Existing projected reads continue; new changes pause. Freshness alerts fire. |
| CDC/Kafka lag | API exposes lag; alert before SLA breach; scale/recover consumers; do not fabricate freshness. |
| Poison event | Quarantine to DLQ with event identity, alert, continue partition only if ordering/correctness policy permits; repair/replay after fix. |
| Projector crashes after DB write before acknowledgment | Event redelivers; version check makes it idempotent. |
| Serving replica lags | Remove it from eligible reads; route or fail according to freshness policy. |
| Cache unavailable | Bypass with bounded load; rate-limit to protect store. |
| Supplier retries page | The immutable change-log cursor returns the same bounded sequence range; duplicate application is safe. Current-state browse follows its separately documented consistency contract. |
| Cursor tampered or reused by another tenant | Signature/tenant validation rejects it. |
| Deployment changes event schema | Compatibility check in CI; dual-read/write or tolerant consumer; canary and rollback. |

## 14. Production-readiness tests

Give a layered answer, not just “unit and integration tests.”

### Unit

- Filter/range validation.
- Cursor encode/decode, expiry, tenant and filter binding.
- Authorization policy.
- Version comparison and tombstones.
- Rate-limit cost calculation.

### Component/integration

- API plus real database/container.
- Keyset pagination under concurrent inserts/updates.
- Outbox/CDC/projector replay and duplicate events.
- Replica-lag routing.
- OAuth/mTLS and cross-tenant negative tests.

### Contract

- OpenAPI compatibility checks.
- Consumer-driven contracts with representative suppliers.
- Event schema compatibility and fixtures from production-like payloads.

### End-to-end

- Create/update/cancel a booking, observe it through the external API, and verify PII redaction.
- Restart components at each step and prove recovery.
- Backfill/rebuild a projection and compare checksums.

### Performance and resilience

- Burst beyond 100 requests/minute and verify `429`, latency, and database protection.
- Large but valid ranges/pages.
- CDC backlog catch-up.
- Database failover, replica lag, cache loss, Kafka partition movement, and poison events.
- Soak tests for connection and memory leaks.

### Security

- Supplier A attempts Supplier B's ID/cursor.
- Expired/revoked token and certificate.
- Cursor tampering, injection, excessive ranges, PII/log leakage.
- Dependency and secret-rotation tests.

### Release

- Shadow reads from old and new paths.
- Compare payloads/checksums and lag.
- Canary by internal partner, then low-risk suppliers.
- Feature flag with immediate rollback.
- SLO/error-budget gates and a reconciliation report before full cutover.

## 15. Metrics and SLOs

Example:

- Availability: 99.9% monthly.
- p95/p99 API latency: <200/<500 ms for ordinary pages.
- Projection freshness: 99% of changes visible within 30 seconds.
- Zero cross-tenant access.
- Reconciliation divergence below an explicit threshold and repaired within an hour.

Metrics:

- Requests, latency, status and throttles by endpoint/client tier.
- Projection end-to-end lag and oldest unprocessed event.
- Event duplicate, out-of-order, DLQ, and replay counts.
- Replica lag, connection pool, query latency, and rows scanned.
- Cursor expiry/invalidity.
- Reconciliation mismatch age/count.

---

# Part B — Variant: vendor search service with one-hour validity

## 1. Requirements and semantics

A service calls several vendors, normalizes and aggregates results, stores them, and returns them. Results remain valid for one hour.

Clarify:

- Does “valid for one hour” mean a hard business guarantee or maximum cache age?
- May stale results be shown with a warning if suppliers fail?
- Are partial results acceptable?
- Is price/availability revalidated before booking? It should be.

Invariant:

> Cached search data is advisory. Booking must revalidate price and inventory against the authoritative owner.

## 2. Cache key

Canonicalize all result-affecting dimensions:

```text
search:v3:
  market
  origin/destination or property/destination
  check-in/check-out or departure/return dates
  occupancy/passenger mix and ages
  cabin/room criteria
  currency
  locale if content differs
  membership/eligibility segment
  normalized filters
  supplier-set/config version
```

Sort unordered filters, normalize case/time zones/airport aliases, and hash the canonical representation. A missing dimension creates data leakage or incorrect reuse.

## 3. Cache and persistent fallback

Use:

- Redis for hot aggregated results.
- Durable result/snapshot store for recovery, analytics, and stale fallback.
- Explicit `fetched_at`, `fresh_until`, and `stale_until`.

Policy example:

- Fresh: 0–60 minutes.
- Stale-while-revalidate: 60–90 minutes if business permits.
- Beyond 90 minutes: do not present as live availability.
- Booking always reprices/revalidates.

Keep the logical freshness boundary fixed: for a hard one-hour contract, `fresh_until = fetched_at + 60 minutes`. Spread refresh work with jittered **refresh-ahead scheduling**, and keep physical cache retention separately through `stale_until`; never extend “fresh” validity to 65 minutes by randomizing the business TTL.

Persistent fallback is not automatically safe. Return stale data only with:

- Data age in the response.
- A product-approved stale limit.
- Supplier/status indication where relevant.
- No claim that inventory is bookable.

## 4. Prevent cache stampedes

- In-process or distributed single-flight per canonical key.
- Short lease around refresh; lease expiration prevents deadlock.
- Serve stale while one owner refreshes.
- Add TTL jitter.
- Proactively refresh high-demand keys before expiry.
- Bound refresh concurrency globally and per supplier.
- Negative-cache valid “no results” responses briefly, but not transient failures.

## 5. Vendor connector boundary

```text
SearchOrchestrator
  -> SupplierRegistry
      -> SupplierConnector interface
          -> VendorAConnector
          -> VendorBConnector
```

Each connector owns:

- Authentication/signing.
- Protocol and payload translation.
- Supplier-specific timeout/retry/quota policy.
- Normalization and error classification.
- Supplier observability.

The orchestrator owns:

- Search plan and deadline.
- Parallel execution.
- Partial-results policy.
- Aggregation/deduplication.
- Cache/persistence.

Do not let connectors write directly to the shared cache or booking database.

## 6. Call pattern

- Fan out in parallel, not sequentially.
- Set a total client deadline and smaller per-supplier budgets.
- Use per-supplier bulkheads, quotas, and circuit breakers.
- Return useful partial results by the client deadline.
- Let selected background tasks finish if late results have value and store them for later reads.
- Cancel work that no longer has business value.

## 7. Indexing durable results

Possible normalized model:

```text
search_snapshot(search_key, version, created_at, fresh_until, completeness)
offer(snapshot_id, canonical_item_id, supplier_id, total_price, currency,
      availability, attributes, supplier_offer_token, observed_at)
```

Indexes:

- `(search_key, created_at DESC)`.
- `(snapshot_id, canonical_item_id, total_price)`.
- Supplier-offer identity for idempotent upsert.

For high-volume search, object storage or a document/wide-column store may hold complete snapshots while Redis/search indexes serve hot reads.

## 8. Vendor outage

- Open circuit after a measured threshold.
- Use the last valid snapshot within the stale policy.
- Return completeness metadata, for example `17/20 suppliers responded`.
- Avoid retry storms.
- Continue probing with limited half-open requests.
- Alert on business coverage, not only HTTP errors.

---

# Part C — Variant: review a flight search and booking platform

## Search path

- Normalize request and form a canonical key.
- Read recent aggregated cache/search index.
- Query selected suppliers in parallel for missing/stale coverage.
- Normalize, deduplicate, and rank comparable offers.
- Return partial/incremental results if allowed.
- Retain supplier offer tokens and timestamps for revalidation.

## Booking path

Never book directly from cached search state:

1. Client selects an offer and sends `POST /bookings` with an idempotency key.
2. Booking service loads the offer snapshot and validates ownership/expiry.
3. Supplier connector reprices/revalidates inventory.
4. Create supplier hold/reservation if supported.
5. Authorize payment.
6. Confirm with supplier and persist the local booking state.
7. Publish through an outbox.
8. Reconcile `UNKNOWN` supplier/payment outcomes asynchronously.

Exact ordering depends on supplier capabilities and financial policy. State the trade-off:

- Payment first risks refund/void if supplier confirmation fails.
- Supplier first risks an unpaid reservation or hold expiry.
- A supplier hold plus payment authorization before final confirmation is ideal when supported.

Prevent duplicate booking through:

- Client idempotency key scoped to customer/operation.
- Stable downstream idempotency key reused on retry.
- Unique local constraint on `(customer_id, idempotency_key)`.
- Durable booking state machine; no blind retry after an unknown downstream outcome.

## HTTP corrections

```http
POST /v1/searches                 # complex/asynchronous search
GET  /v1/searches/{id}            # snapshot/final result
GET  /v1/searches/{id}/events     # SSE incremental result stream
POST /v1/bookings                 # create booking, Idempotency-Key required
GET  /v1/bookings/{id}
POST /v1/bookings/{id}/cancellations
```

## Existing-HLD review checklist

- Is the search cache incorrectly treated as authoritative inventory?
- Can two booking workers confirm the same local inventory?
- Does every downstream call have a timeout and idempotency policy?
- Is supplier-specific logic isolated?
- Are payment and supplier unknown states represented?
- Are events emitted atomically with state through an outbox?
- Is PII/payment data minimized?
- Can workflows resume after process loss?
- Is there reconciliation against supplier confirmations?

---

# Part D — Variant: e-commerce product collector for 100+ vendors

The architecture is the same supplier platform with a different key and freshness policy.

## Key differences

- Fan-out of 100+ on every user read is too expensive and slow.
- Prefer scheduled/bulk ingestion, supplier feeds/webhooks, and demand-aware refresh.
- Product identity matching is a hard problem: UPC/GTIN/ISBN when available; otherwise normalized brand/model/variant with confidence scoring.
- Separate immutable raw supplier payload from normalized product/offer projection.
- One-hour expiry should be expressed as `observed_at`/`fresh_until`, not hidden inside a cache.

## Architecture

```text
Scheduler / demand signal
  -> supplier task queue
  -> connector workers with per-vendor quotas
  -> raw payload store
  -> normalization/entity-resolution
  -> product + offer projection
  -> Redis/search index
  -> Product API
```

Use adaptive refresh:

- Hot products and volatile prices: frequent.
- Cold products: near expiry or on demand.
- Failed vendors: backoff; do not synchronize retry storms at the hourly boundary.

## Correctness

- Idempotency key: `(vendor_id, product_id, source_version/observed_at)`.
- Preserve provenance and raw payload for audit/reprocessing.
- Version normalization logic so historical data can be reprocessed.
- Report per-vendor freshness and coverage.

---

# Part E — Variant: hotel inventory aggregation

Clarify whether this is **search availability** or **authoritative inventory management**.

For aggregation:

- Internal inventory and external provider inventory remain separate sources with provenance.
- Normalize property, room type, meal plan, cancellation, occupancy, taxes, and currency.
- Deduplicate only comparable products; do not collapse materially different conditions.
- Cache/search projection may be eventually consistent.
- Before booking, revalidate the selected provider's room/rate plan for every stay night.

For owned inventory:

- Model inventory by `(property_id, room_type_id, stay_date)`.
- Availability for a multi-night stay is the minimum available quantity over all nights.
- Atomic reservation must decrement every night or none. In a relational database, lock/update all required rows in stable date order within one transaction.
- Colocate a property's required stay-date rows on the same property/property-group shard; use date only as a local partitioning dimension so one stay does not require a distributed transaction.
- Use an expiring hold and release job.
- Partition by property or property group; a hot property can receive dedicated placement.

See `07-round3-booking-and-flash-sales.md` for the full availability/booking deep dive.

---

# Part F — Evolution and migration answer

An interviewer may reward a safe sequence more than a perfect final diagram.

1. **Immediate guardrails:** authentication/authorization, correct GET contract, bounded filters, quotas, timeouts, audit, and indexes.
2. **Protect checkout:** route external reads to a monitored read replica.
3. **Introduce contract boundary:** build supplier-safe schema and CDC projection in shadow mode.
4. **Verify:** compare old/new responses, freshness, and reconciliation counts.
5. **Canary:** migrate one internal/test supplier, then low-risk suppliers.
6. **Scale:** add cache only for measured hot queries; partition history; add shards only at defined thresholds.
7. **Retire coupling:** remove external access to the internal API/schema after all clients migrate.

This demonstrates Staff-level judgment: fix the largest risk now, avoid a big bang, and preserve rollback.

