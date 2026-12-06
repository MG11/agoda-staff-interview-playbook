# Improve a Flight Aggregator

> **Source:** [LeetCode — Agoda Staff Software Engineer, Bangkok, May 2026](https://leetcode.com/discuss/post/8487700) — browser-verified platform-round report covering an incomplete flight search/booking aggregator and booking-service review.

## What was asked

Improve an incomplete flight search/booking aggregator and its API: freshness, caching, pagination, reducing downstream calls, deduplication, authentication, and preventing double bookings. Review booking-service code for missing exceptions and structure.

**Source boundary:** [Audit of this report](../../14-browser-source-audit.md#9-flight-aggregator-and-10m-dau-payment-gateway); [original-source index](../../sources.md#round-2). The same report's 10M-DAU figure belongs to its Round 3 payment gateway, not this aggregator. Search scale and SLOs below are assumptions.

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
    Booking --> Payment["Payment Service (authorize/capture)"]
    Payment --> PSP[Payment Provider]
    Booking --> BDB[(Booking DB + Outbox)]
```

## 9. Components

- Canonicalizer/coalescer avoids duplicate searches.
- Planner selects suppliers by coverage/latency/cost/quota.
- Connector strategy owns supplier protocol and failure policy.
- Normalizer preserves provenance and comparable fare terms.
- Booking workflow owns durable state/idempotency.
- Payment service authorizes before supplier confirmation and captures only after confirmation/ticketing, with one provider idempotency key per operation; Payments with Product own the capture policy.

Dedup keys:

```text
physical_key  = per segment: operating carrier + flight, airports, scheduled UTC departure
itinerary_key = per segment: marketing carrier + flight, operating carrier, airports, scheduled UTC times
offer_key     = itinerary_key + booking class/fare basis + baggage/change/refund
                + passenger mix + currency/POS
```

The same `offer_key` from two suppliers (e.g., GDS and airline NDC) is a duplicate: keep one group with supplier alternatives and provenance. Codeshares share a `physical_key` but differ in marketing carrier/flight, so they stay distinct offers grouped under one physical flight and labeled “operated by …”. Different fare basis means different rules, so not a duplicate; NDC offers may lack a fare basis, so compare normalized brand/terms instead.

## 10. Critical flows

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Aggregator
    participant S as Suppliers
    participant B as Booking
    participant P as Payment
    C->>A: Search
    A->>S: Parallel selected calls
    S-->>A: Partial offers
    A-->>C: Ranked snapshot + cursor
    C->>B: Book selected offer
    B->>S: Reprice / hold
    B->>P: Authorize
    B->>S: Confirm / ticket
    B->>P: Capture after confirmation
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
- Capture fails after ticketing: retry soft declines as a new capture attempt with a new idempotency key (reconcile unknowns under the original key), reauthorize if expired, else request a new payment method before a deadline; only then cancel/void the ticket (penalty possible), release, and notify; high value → manual review.

## 14. Consistency/availability

- Search favors availability/partial results with eventual consistency.
- Supplier owns authoritative external inventory.
- Booking state/idempotency is strongly consistent locally.
- Outbox and reconciliation converge external effects.
- RPO/RTO: bookings and payments need RPO ≈ 0 (synchronous/quorum replication) and RTO in minutes; search caches and results are rebuildable (no RPO; RTO = warm-up).

## 15. Trade-offs

Synchronous parallel fan-out is simpler for few suppliers; durable async sessions support late responses/reconnect at extra complexity. Use measured supplier selection instead of querying everyone.

## Security/testing/metrics

OAuth/mTLS for partners, scopes, bot/rate protection, secret rotation, PII minimization. Test connector contracts, dedup (codeshares, one fare via two suppliers), pagination version, stampede, supplier outage, booking retries, timeout-after-send, and reconciliation. Track time to first/useful result, cache hit, calls/search, supplier p99/error, booking reprice mismatch, success, duplicates, and unknown-state age.

**Migration/rollback:** improve the existing aggregator incrementally: new dedup keys, planner, and connectors ship behind flags; replay recorded supplier responses offline and compare result sets (no extra paid calls or bookings); canary by market; expand/contract booking-schema changes; roll back by flag.

## Follow-ups

**How deduplicate?** Match on `offer_key`: marketing and operating carrier/flight per segment, fare basis/terms, passengers, currency. Codeshares share a `physical_key` but stay distinct offers.\
**How reduce calls?** Cache, coalescing, feeds, planner waves, adaptive refresh.  
**How prevent duplicate booking?** Local and supplier idempotency plus status lookup after ambiguity.

**Interviewer checkpoint:** After reviewing the existing aggregator, pause: "Is the bigger pain today supplier-call cost and search latency, or booking correctness such as duplicates and unknown outcomes? I will go deep on that path first."

## Spoken close

> I reduce fan-out with canonical caching, request coalescing, supplier planning, and parallel bounded connectors. Search remains partial and age-labeled; dedup preserves fare terms and provenance. Booking is a separate durable workflow that reprices, holds, pays, confirms, and reconciles every ambiguous external outcome.

