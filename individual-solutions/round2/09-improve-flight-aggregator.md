# Improve a Flight Aggregator

> **Source:** [LeetCode — Agoda Staff Software Engineer, Bangkok, May 2026](https://leetcode.com/discuss/post/8487700) — browser-verified platform-round report covering an incomplete flight search/booking aggregator and booking-service review.

## What was asked

Improve an incomplete flight search/booking aggregator and its API: freshness, caching, pagination, reducing downstream calls, deduplication, authentication, and preventing double bookings. Review booking-service code for missing exceptions and structure.

**Source boundary:** [Audit of this report](../../14-browser-source-audit.md#9-flight-aggregator-and-10m-dau-payment-gateway); [original-source index](../../sources.md#round-2). The same report's 10M-DAU figure belongs to its Round 3 payment gateway, not this aggregator. Search scale and SLOs below are assumptions.

## Beginner guide: a cleaner list is not yet a safe booking

Ravi searches Bangkok–London. The airline and an aggregator return the same fare;
a codeshare returns a different marketed fare on the same physical aircraft.
Ravi needs a clear comparison, then one ticket and one payment when he chooses.

**Actors:** Ravi/client, search planner/connectors, external suppliers, normalizer,
booking workflow, payment service/provider, and recovery operators.
**Scope:** improve the incomplete aggregator's freshness, call efficiency, pagination,
deduplication, access control, and duplicate-booking prevention.
**Excluded:** importing the report's separate 10M-DAU payment scale into this search system.
The source identifies an incomplete existing design and review topics, not its full diagram or code.
The target HLD, search numbers, TTL choices, and workflow implementation below are practice synthesis.

**Simple goal:** show comparable offers honestly and purchase the selected one exactly as authorized.
Read the explained issues and section 8 walkthrough, then dedup keys and ranking cursors.
Finish with booking failure recovery; search and purchase make different guarantees.

| Term | Meaning for Ravi |
| --- | --- |
| Physical / itinerary / offer key | Same aircraft journey / marketed segments / exact fare terms and context |
| Codeshare / provenance | Another airline markets the flight / supplier origin of an offer |
| Canonical key / coalescing | Complete query identity / share identical search work |
| Ranking version / cursor | Stable ordered result view / bookmark within that view |
| Authorization / capture | Reserve payment capacity / collect payment after ticketing |
| Idempotency / `UNKNOWN` | Reuse one operation identity / external effect not yet established |
| Outbox / compensation | Durable event with state / business reversal after partial failure |
| Bulkhead / revalidation | Isolated supplier resource pool / check selected fare again |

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

## Explained issues: improve the actual bottleneck, not the box count

### Duplicate-looking flights can be different products

**Meaning:** a shared aircraft is not enough to establish equal marketed fares.
**Example:** Ravi sees airline A and codeshare B, with different baggage/refund terms.
**Impact:** dedup by operating flight alone can erase a valid offer or choose incompatible terms.
**Fix:** separate physical, itinerary, and comparable offer identity;
group identical fare terms with supplier alternatives and keep provenance/tokens.
**Trade-off:** more visible groups and richer normalization are needed;
unknown NDC fare-basis fields require normalized brand/terms rather than invented equality.

### Live ranking and offset pages can skip results

**Meaning:** supplier answers arrive after the first page and change order.
**Example:** a late cheaper fare enters ahead of Ravi's page boundary.
**Impact:** offset page 2 repeats or misses offers; a keyset over changing rank can also be unstable.
**Fix:** pin a result/ranking version, use a stable unique ordering tuple and cursor,
and surface newer results as a separate refresh/version.
**Trade-off:** a stable page may temporarily omit late improvements;
incremental streaming needs explicit update semantics rather than pretending all pages are one live snapshot.

### Repeated searches multiply external work

**Meaning:** identical queries can cause duplicate downstream calls across pods.
**Example:** hundreds of users search the same route after a promotion when its cache expires.
**Impact:** supplier throttling and cost dominate even if the Search API scales horizontally.
**Fix:** canonical keys, single-flight, adaptive refresh/feeds where available,
and quota-aware selected parallel calls.
**Trade-off:** reduced fan-out may reduce coverage; preserve freshness/completeness labels and measure incremental value.

### A result token and a price are not sufficient purchase authority

**Meaning:** the client must not choose arbitrary supplier amount/ownership or skip current checks.
**Example:** Ravi submits an expired cheap offer or another customer's eligible fare.
**Impact:** unauthorized pricing or a charge without available inventory.
**Fix:** authenticate booking ownership, load server-owned context, reprice/hold,
and require consent if the price changes.
**Trade-off:** extra latency/calls are justified for high-intent booking; the cache remains advisory.

### Local retries do not undo external success

**Meaning:** losing a supplier/payment response leaves an uncertain outcome.
**Example:** a ticket issues, the response is lost, and a worker starts a second confirmation.
**Impact:** duplicate bookings/charges or conflicting compensation.
**Fix:** durable step identity, local uniqueness, stable downstream keys/status lookup,
and explicit unknown states resolved before another effect.
**Trade-off:** Processing lasts longer and unsupported supplier status lookup may need manual review.

### Ticket success and capture failure need forward recovery

**Meaning:** after ticketing, a failed capture cannot be treated like a harmless failed search.
**Example:** Ravi's ticket exists but the provider returns a definite soft decline.
**Impact:** unpaid issued travel or unnecessary penalties if cancelled immediately.
**Fix:** resolve ambiguous capture under its original key; a definite new attempt uses a new key,
reauthorize expired funds or request a new method within policy before void/cancel/manual review.
**Trade-off:** forward recovery carries financial exposure; cancellation/void windows and
Payments/Product policy determine when to stop trying.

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

### Architecture walkthrough: derived search, durable purchase

This is a conceptual target, not a complete supplied deployment.
Direct client arrows still require authentication/admission at the appropriate API boundary.
The diagram uses solid arrows for both synchronous calls and asynchronous task/result processing.

| Component / arrow | Responsibility |
| --- | --- |
| Client → Search API | Normalize request and return versioned results with age/coverage |
| Search → Cache | Reuse advisory snapshots for an exact context |
| Search → Supplier Planner | Select missing/high-value coverage under quotas and deadline |
| Planner → Tasks → Connector Pools | Queue and execute bounded supplier-specific work |
| Connector → Suppliers | Call vendor protocols/auth with isolated transport budgets |
| Connector → Normalize/Dedup | Preserve physical/itinerary/fare distinctions and source alternatives |
| Normalize → Durable Results / Cache | Save accepted versioned results and publish accelerated reads |
| Client → Booking Workflow | Claim authenticated request identity and load the selected offer |
| Booking → Suppliers | Revalidate, hold, confirm, cancel, and resolve unknown supplier state |
| Booking → Payment Service → Provider | Authorize/capture with separate operation identities and financial policy |
| Booking → Booking DB + Outbox | Save workflow transitions and pending events atomically |

Suppliers own external inventory/ticket truth. Payment provider owns its executed payment
outcome; the payment service owns its tracked attempts. Booking DB owns local workflow/idempotency.
Results/cache are observations, not inventory. Recovery/event consumers are not drawn;
they operate from persisted tasks, attempts, outbox and pending-state indexes.

**Happy path:**

1. Ravi searches; the API checks a canonical age-valid cached result.
2. Planner selects remaining suppliers and queues bounded work; connectors run in parallel.
3. Normalizer groups comparable fares, keeps alternatives, and saves a ranking version.
4. Search returns that version and cursor; later data is handled under explicit refresh semantics.
5. Ravi posts a booking with one request identity; Workflow loads and validates the server offer.
6. Supplier reprice/hold precedes payment authorization in the illustrated hold-capable flow.
7. Supplier confirms/tickets; payment capture follows confirmation, with persisted outcomes.
8. Workflow returns Confirmed or Processing, never equating a timeout with definite absence.

**Refresh/cancellation:** a cache refresh publishes a new search version without changing an
accepted booking. Supplier cancellation and payment reversal are separate idempotent operations;
refund captured funds, void an uncaptured authorization, and retain pending states until resolved.
The cancellation route is not drawn here but follows the booking workflow boundary.

**Failure recovery:** hot-key misses join one refresher; cache loss reloads durable data and
admits budgeted live calls. Task redelivery dedupes accepted result identity/version.
An interrupted booking resumes its durable step, queries ambiguous external outcomes,
and avoids repeating a ticket or capture simply because local state lagged.
A failure after ticketing prefers policy-controlled forward payment recovery before cancellation.

**Trade-offs:** stable ranking improves pagination but delays late-price visibility.
Async tasks/sessions support slow suppliers and reconnect but add durable state and consumer lag.
Bounded synchronous fan-out is a valid simpler option for few fast suppliers.
The purchase path still needs durable identity/reconciliation regardless of search implementation.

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

## Learning resources

Question evidence: [original report](https://leetcode.com/discuss/post/8487700)
and [specific audit](../../14-browser-source-audit.md#9-flight-aggregator-and-10m-dau-payment-gateway).
**Technical learning, not question evidence:**

- [Saga pattern](https://microservices.io/patterns/data/saga.html): understand supplier/payment partial failures and business recovery.
- [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests): learn provider-specific retry replay behavior; a new definite attempt differs from resending an unknown operation.
- [Stripe payment holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): understand authorization expiry versus capture after ticketing.
- [PostgreSQL indexes](https://www.postgresql.org/docs/current/indexes.html): learn indexed stable result tuples and workflow pending-state queries.

## Spoken close

> I reduce fan-out with canonical caching, request coalescing, supplier planning, and parallel bounded connectors. Search remains partial and age-labeled; dedup preserves fare terms and provenance. Booking is a separate durable workflow that reprices, holds, pays, confirms, and reconciles every ambiguous external outcome.

