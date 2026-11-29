# Flight Search and Booking Platform Review

> **Source:** [LeetCode — Agoda Interview Experience, IC5 Backend Lead](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4) — browser-verified Round 2 platform report from the September–October 2026 selected-candidate experience.

## 1. Clarifying questions

- Does the supplied design own inventory or only aggregate supplier offers?
- May search return partial/stale results? What is the latency/freshness target?
- Which suppliers support holds, idempotency, webhooks, and status lookup?
- Payment authorization before or after supplier reservation?
- Existing constraints: language, database, deployment model, migration tolerance?

## 2. Functional requirements

- Search flights across suppliers, normalize, deduplicate, rank, and paginate.
- Retain offer provenance and age.
- Reprice/revalidate selected offer.
- Create booking with idempotency.
- Handle hold, payment, supplier confirmation, cancellation, and reconciliation.

## 3. Nonfunctional requirements

- Search p95 useful results under two seconds.
- Booking correctness over search completeness.
- Supplier failures isolated; partial search allowed.
- No duplicate booking/charge.
- Auditable states and recovery after any process loss.

## 4. Capacity estimation

Assume 5 million searches/day and 500,000 booking attempts/day:

```text
search average ≈ 58 QPS; 10× peak ≈ 580 QPS
booking average ≈ 5.8 TPS; 20× peak ≈ 116 TPS
580 × 40 selected suppliers × 30% cache miss ≈ 6,960 supplier calls/sec
```

Fan-out and supplier quota dominate search; correctness dominates booking.

## 5. Entities and state

```text
search_session, supplier_task, normalized_offer, offer_group
booking, booking_attempt, supplier_reservation, payment_reference
```

Booking states:

```text
CREATED -> REVALIDATING -> HOLD_ACTIVE -> PAYMENT_PENDING
-> CONFIRM_PENDING -> CONFIRMED
repair: PRICE_CHANGED, SOLD_OUT, SUPPLIER_UNKNOWN,
PAYMENT_UNKNOWN, CANCEL_PENDING, REFUND_PENDING
```

## 6. API design

```http
POST /v1/flight-searches
GET  /v1/flight-searches/{id}/results?cursor=...
GET  /v1/flight-searches/{id}/events

POST /v1/bookings
Idempotency-Key: ...
GET  /v1/bookings/{id}
POST /v1/bookings/{id}/cancellations
```

Never use GET to mutate. Never accept the final price from the client; reference a server-owned offer.

## 7. Database and indexes

- Search sessions/offers: TTL-capable KV/document store plus durable event/result log.
- Booking/payment workflow: relational database with unique `(customer_id, idempotency_key)` and optimistic version.
- Offer index by search and stable ranking tuple.
- Booking index by supplier client reference and state/age for reconciliation.

## 8. Architecture

```mermaid
flowchart LR
    Client --> Gateway
    Gateway --> Search[Search Session Service]
    Search --> Cache[(Search Cache)]
    Search --> Planner[Supplier Planner]
    Planner --> Queue[(Tasks)]
    Queue --> Connectors[Supplier Connectors]
    Connectors --> Suppliers[External Suppliers]
    Connectors --> Normalize[Normalize / Deduplicate]
    Normalize --> Results[(Durable Results)]
    Client --> Booking[Booking Workflow]
    Booking --> SupplierBook[Supplier Booking Adapter]
    Booking --> Payment[Payment Gateway]
    Booking --> BDB[(Booking DB + Outbox)]
```

## 9. Components

- Supplier strategy interface isolates protocol/auth/error mapping.
- Planner controls quota, cost, latency, and waves.
- Cache improves time to first result but is advisory.
- Booking workflow is durable; in-memory orchestration is insufficient.
- Reconciler resolves unknown supplier/payment states.

## 10. Critical booking flow

```mermaid
sequenceDiagram
    participant C as Client
    participant B as Booking Workflow
    participant S as Supplier
    participant P as Payment
    C->>B: POST booking + idempotency key
    B->>S: Reprice/revalidate
    S-->>B: Current price/inventory
    B->>S: Create hold with stable reference
    B->>P: Authorize payment
    B->>S: Confirm booking
    B-->>C: Confirmed or Processing
```

If a call times out after send, persist `UNKNOWN`; query status/reconcile before retrying.

## 11. Scaling and partitioning

- Search partitions by session/query result; coalesce hot identical queries.
- Connectors have per-supplier pools/bulkheads.
- Booking partition by booking/customer/order ID with one workflow owner at a time.
- Keep all transitions for one booking on one logical shard.

## 12. Cache and queues

- Canonical cache key includes route, dates, passengers, cabin, currency, market, eligibility, filters, and config version.
- TTL expresses freshness; jitter refresh timing, not business validity.
- Queue supplier calls that outlive HTTP; preserve deadlines and priorities.
- Outbox publishes booking changes; consumers deduplicate.

## 13. Failures and bottlenecks

- Slow supplier: timeout/circuit/partial results.
- Cache loss: rebuild from durable results and throttle live calls.
- Supplier confirmation timeout: `SUPPLIER_UNKNOWN`, status lookup.
- Payment timeout: `PAYMENT_UNKNOWN`; never charge another provider blindly.
- Search result sold out: revalidation returns explicit sold-out/price-change.

## 14. Consistency and availability

- Search is eventually consistent and best-effort.
- Supplier owns authoritative external inventory.
- Local booking state is strongly consistent per booking.
- Availability favors partial search, but booking fails/processes safely rather than inventing success.

## 15. Trade-offs and improvements

Use asynchronous search sessions only when late/incremental results justify complexity. For few fast suppliers, bounded synchronous fan-out is simpler. Booking durability/idempotency is not optional.

## Existing-code review

Find first: GET mutation, missing timeout/idempotency, hard-coded suppliers, broad catch returning empty, global cache key missing tenant/context, concrete clients created per request, and stale cached inventory used to book. Replace branches with injected connectors, not a framework rewrite.

## Testing and metrics

Test connector contracts, dedup arrival order, TTL boundaries, partial/total supplier failure, duplicate booking requests, timeout-after-send, webhooks, process death, and reconciliation. Track time to useful result, supplier latency/error/quota, reprice mismatch, booking success, unknown-state age, duplicate prevention, and refund lag.

## Follow-ups

**Why POST search?** Complex criteria and a durable async session.  
**How prevent double booking?** Stable local/downstream idempotency plus supplier status lookup.  
**Search cache authoritative?** Never; reprice/revalidate.

## Spoken close

> I separate an eventually consistent, partial search path from a durable booking state machine. Supplier connectors are isolated behind strategies and deadlines; booking references a server offer, revalidates, holds, authorizes payment, confirms with stable idempotency, and reconciles every unknown outcome.

