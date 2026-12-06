# Flight Search and Booking Platform Review

> **Source:** [LeetCode — Agoda Interview Experience, IC5 Backend Lead](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4) — browser-verified Round 2 platform report from the September–October 2026 selected-candidate experience.

## What was asked

Improve a supplied flight search and booking architecture, its API contracts, and its behavior when external suppliers fail. Explain QA and nonfunctional validation, then review supplier-specific code and booking HTTP methods. This is an existing-system review, not the same report's separate Round 3 greenfield aggregation question.

**Source boundary:** [Audit of this report's Round 2 and Round 3 prompts](../../14-browser-source-audit.md#2-ic5-flight-platform-and-20200-supplier-architecture); [original-source index](../../sources.md#round-2). The 20–200 supplier count and one-hour validity belong to its Round 3 prompt; do not treat them as mandatory Round 2 constraints.

## 1. Clarifying questions

- Does the supplied design own inventory or only aggregate supplier offers?
- May search return partial/stale results? What is the latency/freshness target?
- Which suppliers support holds (PNR with a ticketing time limit), void windows, idempotency, webhooks, and status lookup?
- Payment authorization before or after supplier reservation?
- Existing constraints: language, database, deployment model, migration tolerance?

## 2. Functional requirements

- Search flights across suppliers, normalize, deduplicate, rank, and paginate.
- Retain offer provenance and age.
- Reprice/revalidate selected offer.
- Create booking with idempotency.
- Handle hold (PNR), payment, ticketing, void/cancellation, and reconciliation.

## 3. Nonfunctional requirements

- Search p95 useful results under two seconds.
- Booking correctness over search completeness.
- Supplier failures isolated; partial search allowed.
- No duplicate booking/charge.
- Auditable states and recovery after any process loss.

## 4. Capacity estimation

Assume 5 million searches/day and a ~500:1 look-to-book ratio. Reported ratios are roughly 100–300:1 on airline sites and 1,000+:1 for OTAs (2019 IATA-commissioned study, as reported by secondary sources).

```text
search average ≈ 58 QPS; 10× peak ≈ 580 QPS
booking attempts ≈ 5M / 500 ≈ 10,000/day ≈ 0.12 TPS average; 20× peak ≈ 2.3 TPS
580 × 40 selected suppliers × 30% cache miss ≈ 6,960 supplier calls/sec
```

Sensitivity: if the interviewer fixes 500,000 bookings/day, the same ratio implies ~250M searches/day ≈ 2.9k QPS average and ~29k QPS at a 10× peak (~350k supplier calls/sec at the same 40 suppliers and 30% miss); supplier quotas and call cost then dominate the design.

Fan-out and supplier quota dominate search; correctness dominates booking. At ~2.3 TPS a single relational primary with a synchronous standby is ample, so partition booking for ownership and isolation, not throughput.

## 5. Entities and state

```text
search_session, supplier_task, normalized_offer, offer_group
booking, booking_attempt, supplier_reservation(pnr, ticket_by), payment_reference
```

Booking states:

```text
CREATED -> REVALIDATING -> HOLD_ACTIVE -> PAYMENT_PENDING
-> CONFIRM_PENDING -> CONFIRMED
void window: CONFIRMED -> VOID_PENDING -> VOIDED
repair: PRICE_CHANGED, SOLD_OUT, SUPPLIER_UNKNOWN,
PAYMENT_UNKNOWN, CANCEL_PENDING, REFUND_PENDING
```

- PNR: `HOLD_ACTIVE` means the supplier created a PNR (record locator) that is not yet ticketed; `CONFIRMED` means ticketed. Store the PNR and its ticketing time limit `ticket_by`.
- A scanner over `(state, ticket_by)` tickets or cancels each hold before `ticket_by` minus a safety margin; otherwise the airline auto-cancels the PNR.
- Cancellation inside the void window (carrier/BSP/ARC-dependent, often same-day) goes `VOID_PENDING -> VOIDED`: the ticket is voided and the payment fully reversed. After the window it goes `CANCEL_PENDING -> REFUND_PENDING` under fare rules.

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

Search results return HTTP `200` with `status` (`PARTIAL`/`COMPLETE`), `suppliers_total`, `suppliers_responded`, and `missing[]` of `{supplier_id, reason}` (`TIMEOUT | ERROR | CIRCUIT_OPEN | QUOTA_EXHAUSTED | SKIPPED`). While partial, label prices “from” or “cheapest found”, never “lowest”.

## 7. Database and indexes

- Search sessions/offers: TTL-capable KV/document store plus durable event/result log.
- Booking/payment workflow: relational database with unique `(customer_id, idempotency_key)` and optimistic version.
- Offer index by search and stable ranking tuple.
- Booking index by supplier client reference and state/age for reconciliation.
- `UNIQUE(supplier_id, pnr)`; index `(state, ticket_by)` for the ticketing-deadline scanner.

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
    S-->>B: PNR + ticket_by
    B->>P: Authorize payment
    B->>S: Issue ticket (confirm)
    B->>P: Capture after ticketing
    B-->>C: Confirmed or Processing
```

If a call times out after send, persist `UNKNOWN`; query status/reconcile before retrying. Capture only after ticketing succeeds; if ticketing fails, void the authorization. A capture or void timeout becomes `PAYMENT_UNKNOWN` and goes to reconciliation; if ticketing is deferred toward `ticket_by`, ticket and capture before `auth_expires_at` or reauthorize.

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
- Search result sold out or repriced: revalidation returns `SOLD_OUT` or `PRICE_CHANGED`. Never auto-accept a price change; return a new quote (`quote_id`, total, `expires_at`) and require explicit customer consent.
- Ticketing time limit near: ticket or cancel before `ticket_by`; never let the airline silently auto-cancel an authorized booking.

## 14. Consistency and availability

- Search is eventually consistent and best-effort.
- Supplier owns authoritative external inventory.
- Local booking state is strongly consistent per booking.
- Availability favors partial search, but booking fails/processes safely rather than inventing success.
- RPO/RTO: bookings and payments need RPO ≈ 0 via synchronous/quorum replication and RTO in minutes; search caches are rebuildable (no RPO; RTO = warm-up).

## 15. Trade-offs and improvements

Use asynchronous search sessions only when late/incremental results justify complexity. For few fast suppliers, bounded synchronous fan-out is simpler. Booking durability/idempotency is not optional.

## Existing-code review

Find first: GET mutation, missing timeout/idempotency, hard-coded suppliers, broad catch returning empty, global cache key missing tenant/context, concrete clients created per request, and stale cached inventory used to book. Replace branches with injected connectors, not a framework rewrite.

Migration/rollback: move one supplier at a time behind a flag, shadow-compare old and new results, canary by market, and roll back by flipping the flag. Make state and schema changes additive, deploying readers before writers.

## Testing and metrics

Test connector contracts, dedup arrival order, TTL boundaries, partial/total supplier failure, duplicate booking requests, timeout-after-send, `ticket_by` expiry, void-window boundary, webhooks, process death, and reconciliation. Track time to useful result, supplier latency/error/quota, reprice mismatch, booking success, unknown-state age, duplicate prevention, and refund lag.

## Follow-ups

**Why POST search?** Complex criteria and a durable async session.  
**How prevent double booking?** Stable local/downstream idempotency plus supplier status lookup.  
**Search cache authoritative?** Never; reprice/revalidate.

**Interviewer checkpoint:** After the capacity estimate, pause: "Is ~500:1 look-to-book (≈10k booking attempts/day at 5M searches) the right scale, or is booking volume fixed at 500k/day, which makes supplier quota and cost the main design driver?"

## Spoken close

> I separate an eventually consistent, partial search path from a durable booking state machine. Supplier connectors are isolated behind strategies and deadlines; booking references a server offer, revalidates, holds, authorizes payment, confirms with stable idempotency, and reconciles every unknown outcome.

