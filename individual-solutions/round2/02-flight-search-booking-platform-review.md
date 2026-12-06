# Flight Search and Booking Platform Review

> **Source:** [LeetCode — Agoda Interview Experience, IC5 Backend Lead](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4) — browser-verified Round 2 platform report from the September–October 2026 selected-candidate experience.

## What was asked

Improve a supplied flight search and booking architecture, its API contracts, and its behavior when external suppliers fail. Explain QA and nonfunctional validation, then review supplier-specific code and booking HTTP methods. This is an existing-system review, not the same report's separate Round 3 greenfield aggregation question.

**Source boundary:** [Audit of this report's Round 2 and Round 3 prompts](../../14-browser-source-audit.md#2-ic5-flight-platform-and-20200-supplier-architecture); [original-source index](../../sources.md#round-2). The 20–200 supplier count and one-hour validity belong to its Round 3 prompt; do not treat them as mandatory Round 2 constraints.

## Beginner guide: Maya searches, then buys a ticket

Maya searches Bangkok–Tokyo for one adult. Two suppliers return what appears to be the same flight,
but one fare includes baggage and one does not. Maya selects an offer; the platform must check it
again before taking payment and claiming that a ticket exists.

**Actors:** Maya/client, search service, external airlines/aggregators, booking workflow,
payment provider, and the team resolving uncertain bookings.
**Scope:** review the existing search/booking boundaries, contracts, failure behavior, and code.
**Excluded:** building an airline inventory system or treating the separate Round 3 constraints as requirements here.
An existing HLD and code review are reported, but the complete supplied artifacts are not reproduced.
The diagram below is a practice target; missing controls are hypotheses to check against the real design.

**Simple goal:** fast, honest search results followed by one safely completed booking.
Read the explained issues and section 8 walkthrough first; then the state machine/API and booking sequence.
Return to the capacity sensitivity last: it explains when cost and quota dominate.

| Term | Plain meaning in Maya's journey |
| --- | --- |
| Offer / provenance | A particular fare with terms / which supplier provided it |
| Fan-out / bulkhead | Calling several suppliers / limiting one supplier's resource pool |
| PNR / `ticket_by` | Supplier reservation record / deadline to issue its ticket |
| Authorization / capture | Reserving payment spending capacity / actually collecting it |
| Idempotency | Retrying the same purchase identity without another booking |
| `UNKNOWN` / reconciliation | External outcome not yet established / investigating and repairing it |
| Outbox / eventual consistency | Durable pending event / search copies catching up later |
| p95 / RPO / RTO | 95th-percentile latency / permitted data loss / recovery time |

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

## Explained issues: review business consequences before adding boxes

### Search availability is not a reservation

**Meaning:** a cached offer describes what a supplier reported earlier.
**Example:** Maya sees the last cheap seat, but another traveler buys it before Maya clicks.
**Impact:** charging from the cache can leave a paid customer without a ticket.
**Fix:** load the server-owned offer, reprice/revalidate, and obtain a hold if supported.
Require consent to a new quote when the price changes.
**Trade-off:** revalidation adds latency and a paid supplier call, but prevents false confirmation.

### Waiting for every supplier couples customer latency to the slowest one

**Meaning:** sequential calls or unbounded fan-out let external tails occupy the whole request.
**Example:** nineteen suppliers answer quickly while one takes minutes.
**Impact:** useful results are hidden and shared threads/connections fill.
**Fix:** parallel bounded connectors with per-supplier deadlines/bulkheads; return honest
`PARTIAL` coverage and retain valuable late work in a search session where justified.
**Trade-off:** early results may not contain the cheapest fare; label them "cheapest found",
and use synchronous fan-out instead of queues when only a few fast suppliers are involved.

### Similar flight numbers do not establish equivalent fares

**Meaning:** deduplication must compare itinerary and fare conditions, not just a displayed flight.
**Example:** one supplier's refundable fare includes a bag; another's cheaper fare does neither.
**Impact:** collapsing them misrepresents the product and can choose a worse offer.
**Fix:** normalize itinerary, passengers, baggage/refund/change terms, taxes, and currency;
keep supplier alternatives and original tokens for booking.
**Trade-off:** stricter matching leaves more groups and requires explicit unknown-term handling.

### A timeout does not mean the airline or bank did nothing

**Meaning:** a response can disappear after an external mutation succeeded.
**Example:** the supplier issues Maya's ticket, but the adapter times out before receiving the PNR result.
**Impact:** a blind retry can issue a second ticket, and changing payment provider can create a second charge.
**Fix:** durably record each operation identity and outcome; use `SUPPLIER_UNKNOWN` or
`PAYMENT_UNKNOWN`, then status lookup/webhook/reconciliation before repeating an effect.
**Trade-off:** Maya may see Processing, and support must own cases that cannot be resolved automatically.

### A hold and a payment authorization each have a clock

**Meaning:** neither the PNR nor the reserved payment amount lasts indefinitely.
**Example:** queue delay exceeds `ticket_by`, while the UI still says Maya's booking is secured.
**Impact:** the airline auto-cancels or payment expires before capture.
**Fix:** persist both deadlines, scan pending states, and ticket/cancel with a safety margin.
Capture only after ticketing; track a capture timeout separately from ticket success.
**Trade-off:** proactive cancellation may lose a sale, but is safer than silently letting a hold expire.
Void windows are supplier/settlement-dependent, not a universal same-day promise.

### Code structure can hide these failures

**Meaning:** supplier branches and broad exception-to-empty handling erase behavior differences.
**Example:** a broken supplier parser returns `[]`, which QA mistakes for a valid no-flight result.
**Impact:** reduced coverage is invisible and a new supplier changes unrelated orchestration code.
**Fix:** injected strategy connectors with typed outcomes, transport deadlines, and contract fixtures.
**Trade-off:** abstractions need clear ownership; keep the refactor incremental rather than building a generic framework.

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

### Architecture walkthrough: two paths with different promises

The diagram is conceptual. Gateway/booking identity checks still apply even though the client
arrow goes directly to Booking; it does not mean a public unauthenticated bypass.
Boxes describe responsibilities, not a mandated service per box or a prescribed cloud deployment.

| Component / arrow | What it does |
| --- | --- |
| Client → Gateway → Search Session Service | Validate and create/read a customer search context |
| Search → Search Cache | Look up a matching age-labeled snapshot; the response comes back to Search |
| Search → Supplier Planner | Decide which suppliers to query within time, coverage, cost, and quota budgets |
| Planner → Tasks | Record bounded work; queue consumption may outlive the initiating HTTP call |
| Tasks → Supplier Connectors → External Suppliers | Translate protocols/auth and execute isolated external calls |
| Connectors → Normalize/Deduplicate | Interpret successful offers and preserve typed failures/completeness |
| Normalize → Durable Results | Persist session results for reads and, if offered, reconnect/late-result handling |
| Client → Booking Workflow | Start a separate authenticated, idempotent purchase |
| Booking → Supplier Booking Adapter | Revalidate, hold, ticket, cancel, and query supplier status |
| Booking → Payment Gateway | Authorize/capture/void under payment policy and stable operation identities |
| Booking → Booking DB + Outbox | Persist transitions and pending business events together |

The diagram omits result-read/cache-publication plumbing and recovery workers;
the Search service must read durable results to return them, and booking reconciliation
must operate on persisted pending states. These are explanatory responsibilities, not extra reported boxes.
External suppliers own external seat/ticket truth; the local DB owns the platform workflow and idempotency.

**Happy path:**

1. Maya submits a search; Search canonicalizes the context and checks a valid cache entry.
2. Missing coverage goes to Planner, then bounded tasks and isolated connectors.
3. Responses are normalized into comparable groups and durable session results.
4. Search returns available results with age and completeness, without waiting indefinitely.
5. Maya selects a server-owned offer; Booking claims her request identity in its DB.
6. The adapter revalidates and obtains a PNR hold with `ticket_by`.
7. For the depicted platform-merchant flow, payment is authorized, the ticket issued,
   then capture attempted; every transition/effect is durably tracked.
8. Maya receives confirmed business status or Processing if an outcome remains unresolved.

**Cancellation/update:** cancellation is a new idempotent workflow, not deletion of the booking row.
Check the supplier's void window and fare rules, request void/cancellation, then reverse
authorized or captured payment appropriately. Preserve pending refund/unknown states until resolved.
A late search result updates the search session, never an already accepted booking price silently.

**Failure recovery:** a task worker restarts from durable task state; duplicate results need source identity.
Cache loss uses durable results with controlled live admission, not unlimited vendor calls.
A booking worker restarts from its recorded step and reconciles sent-but-unanswered operations.
A notification/event delivery failure cannot decide whether a ticket exists.

**Sync versus async:** external booking steps can complete while HTTP is waiting, but the durable
workflow must also survive beyond that request. Search task/result propagation is background work;
GET results retrieves existing state. There is no transaction covering supplier, payment, and local DB.
The price of isolation and resumability is session/workflow storage, eventual search freshness,
and a more explicit Processing UX; compare that with the simpler bounded synchronous option.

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

## Learning resources

Question evidence: [original report](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4)
and [Round 2/3 audit](../../14-browser-source-audit.md#2-ic5-flight-platform-and-20200-supplier-architecture).
These distinguish the review from the separate 20–200-supplier problem.
**Technical learning, not interview evidence:**

- [Saga pattern](https://microservices.io/patterns/data/saga.html): understand why supplier and payment effects need compensation/recovery rather than one database transaction.
- [Stripe payment holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): learn authorization/capture and expiry; supplier PNR deadlines are a separate contract.
- [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests): study stable retry identity and provider-specific response replay behavior.
- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): distinguish safe reads, mutations, and partial business results from range responses.

## Spoken close

> I separate an eventually consistent, partial search path from a durable booking state machine. Supplier connectors are isolated behind strategies and deadlines; booking references a server offer, revalidates, holds, authorizes payment, confirms with stable idempotency, and reconciles every unknown outcome.

