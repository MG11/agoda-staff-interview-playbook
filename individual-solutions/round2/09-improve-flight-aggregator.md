# Improve a Flight Aggregator

> **Source:** [LeetCode — Agoda Staff Software Engineer, Bangkok, May 2026](https://leetcode.com/discuss/post/8487700) — browser-verified platform-round report covering an incomplete flight search/booking aggregator and booking-service review.

## 1. Clarifying questions

- Supplier count, quotas, costs, feeds, and latency?
- Search SLA and maximum data age?
- Partial/incremental result acceptable?
- Who owns inventory and does each supplier support hold/idempotency?
- Expected search/booking traffic and geographic scope?

## 2. Functional requirements

- Fetch/refresh supplier flight offers.
- Normalize, deduplicate, rank, filter, and paginate.
- Reduce downstream calls through cache/coalescing/planning.
- Secure public/partner APIs.
- Reprice and book without duplicate booking.

## 3. Nonfunctional requirements

- Useful result p95 under two seconds.
- Supplier-specific fault isolation.
- Search freshness visible.
- Zero duplicate local booking/charge.
- Durable recovery/reconciliation for external uncertainty.

## 4. Capacity

Assume 5 million searches/day, 50 suppliers, 10× peak:

```text
peak search ≈ 580 QPS
naive fan-out ≈ 29,000 supplier calls/sec
70% cache/coalescing hit and 15 selected suppliers
≈ 2,610 calls/sec
```

## 5. Entities

```text
search_session, supplier_task, raw_result,
normalized_itinerary, comparable_offer_group,
booking, supplier_hold, payment_attempt
```

## 6. API

```http
POST /v1/flight-searches
GET  /v1/flight-searches/{id}/results?cursor=...
GET  /v1/flight-searches/{id}/events
POST /v1/bookings  # Idempotency-Key required
GET  /v1/bookings/{id}
```

Cursor pins a result/ranking version. Search response includes age and supplier completeness.

## 7. Database and indexes

- Redis/search index for hot snapshots.
- Durable normalized result/session store with one-hour TTL if required.
- Relational booking workflow DB with unique idempotency and supplier reference.
- Index offers by `(search_id, rank_score, offer_id)`.
- Reconciliation index by `(state, updated_at)`.

## 8. Architecture

```mermaid
flowchart LR
    Client --> Search[Search API]
    Search --> Cache[(Cache)]
    Search --> Planner[Supplier Planner]
    Planner --> Queue[(Tasks)]
    Queue --> Connector[Connector Pools]
    Connector --> Suppliers
    Connector --> Normalize[Normalize / Dedup]
    Normalize --> Results[(Durable Results)]
    Normalize --> Cache
    Client --> Booking[Booking Workflow]
    Booking --> Suppliers
    Booking --> Payment
    Booking --> BDB[(Booking DB + Outbox)]
```

## 9. Components

- Canonicalizer/coalescer avoids duplicate searches.
- Planner selects suppliers by coverage/latency/cost/quota.
- Connector strategy owns supplier protocol and failure policy.
- Normalizer preserves provenance and comparable fare terms.
- Booking workflow owns durable state/idempotency.

## 10. Critical flows

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Aggregator
    participant S as Suppliers
    participant B as Booking
    C->>A: Search
    A->>S: Parallel selected calls
    S-->>A: Partial offers
    A-->>C: Ranked snapshot + cursor
    C->>B: Book selected offer
    B->>S: Reprice / hold / confirm
    B-->>C: Confirmed or Processing
```

## 11. Scaling and partitioning

- Partition session/result by search ID/query hash.
- Coalesce hot route/date keys.
- Per-supplier bulkheads/quotas.
- Booking partition by booking/order ID with one workflow owner.
- Use stable ranking tie-breaker for pagination.

## 12. Caching and queues

- Key includes route, dates, passengers, cabin, currency, market, eligibility, filters, and supplier policy version.
- Fresh/stale windows explicit.
- Queue supplier work exceeding request lifetime.
- Request coalescing and refresh-ahead reduce calls.
- Search cache is never authoritative for booking.

## 13. Failures/bottlenecks

- Slow supplier: deadline/circuit/partial response.
- Hot cache miss: single-flight.
- Cache loss: durable result rebuild and controlled live fan-out.
- Duplicate result events: event identity/version.
- Booking timeout: unknown state and supplier status lookup.
- Payment success/supplier failure: void/refund compensation.

## 14. Consistency/availability

- Search favors availability/partial results with eventual consistency.
- Supplier owns authoritative external inventory.
- Booking state/idempotency is strongly consistent locally.
- Outbox and reconciliation converge external effects.

## 15. Trade-offs

Synchronous parallel fan-out is simpler for few suppliers; durable async sessions support late responses/reconnect at extra complexity. Use measured supplier selection instead of querying everyone.

## Security/testing/metrics

OAuth/mTLS for partners, scopes, bot/rate protection, secret rotation, PII minimization. Test connector contracts, dedup, pagination version, stampede, supplier outage, booking retries, timeout-after-send, and reconciliation. Track time to first/useful result, cache hit, calls/search, supplier p99/error, booking reprice mismatch, success, duplicates, and unknown-state age.

## Follow-ups

**How deduplicate?** Ordered segments plus comparable cabin/fare/baggage/change/refund/passenger/currency terms.  
**How reduce calls?** Cache, coalescing, feeds, planner waves, adaptive refresh.  
**How prevent duplicate booking?** Local and supplier idempotency plus status lookup after ambiguity.

## Spoken close

> I reduce fan-out with canonical caching, request coalescing, supplier planning, and parallel bounded connectors. Search remains partial and age-labeled; dedup preserves fare terms and provenance. Booking is a separate durable workflow that reprices, holds, pays, confirms, and reconciles every ambiguous external outcome.

