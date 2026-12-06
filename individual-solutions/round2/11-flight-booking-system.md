# Flight Booking System

> **Source:** [Reddit — Backend Staff/SSE Agoda interview experience](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) — browser-verified October 2025 platform-round report covering contention, payment failures, and aggregator synchronization.

## What was asked

Discuss a flight-booking platform under contention, payment failures, and synchronization with external aggregators. Focus on safely completing a booking when inventory or external outcomes can change, rather than just searching flights.

**Source boundary:** [Audit of this report's platform round](../../14-browser-source-audit.md#11-staffsse-flight-booking-and-architecture-comparison); [original-source index](../../sources.md#round-2). The source does not prescribe traffic counts, hold duration, or a transaction protocol; the detailed workflow below is practice synthesis.

## Beginner guide: Emma must not buy two tickets after one timeout

Emma selects a Bangkok–Paris fare. The airline creates reservation PNR E11,
payment is authorized, and ticketing is requested. The ticket reply disappears.
Emma refreshes the page: the platform must investigate E11, not blindly purchase again.

**Actors:** Emma, Booking API/workflow, airline/aggregator, payment provider,
notification consumer, deadline scanners, and reconciliation/support teams.
**Scope:** safe booking under contention and supplier/payment uncertainty.
**Excluded:** designing full flight discovery or claiming the platform controls every airline seat.
The source reports booking concerns, not a complete starting HLD, transaction protocol,
traffic count, hold duration, or mandatory allotment ownership.
The owned seat-block, merchant-of-record variants and detailed state machine below are practice extensions.

**Simple goal:** one auditable purchase outcome, with truthful Processing status while uncertain.
Read the risk explanations and section 8 walkthrough first; then states/API and supplier capability questions.
Finish with multi-leg failure and deadlines; they show where compensation stops being simple.

| Term | Meaning for E11 |
| --- | --- |
| PNR / `ticket_by` | Supplier reservation locator / deadline for issuing its ticket |
| Hold / ticketing | Temporary reservation / issuing the travel document |
| Merchant of record (MoR) | Party charging the traveler and owning payment obligations |
| Authorization / capture / void / refund | Reserve funds / collect / undo eligible authorization or ticket / return captured money |
| Idempotency / request hash | One operation identity / same identity must have the same input |
| Saga / pivot | Durable business steps with recovery / step after which clean reversal is no longer assured |
| Allotment / CAS | Contracted owned seat block / atomic conditional state transition |
| Reconciliation / fencing | Establish and repair external outcome / reject stale workflow owners |

## 1. Clarifying questions

- Does Agoda own any inventory (allotments/seat blocks) or is every seat supplier-owned?
- Supplier hold (PNR with a ticketing time limit), void window, idempotency, webhook, and status-query support?
- Merchant of record (we charge vs the airline charges), authorization/capture sequence, and refund policy?
- Booking volume, regions, SLA, and allowed `PROCESSING` state?
- Search/reprice mismatch tolerance and customer experience?

## 2. Functional requirements

- Select a server-owned search offer.
- Reprice/revalidate inventory.
- Sell contracted allotment (seat-block) inventory without oversell.
- Create supplier hold/reservation.
- Authorize/capture payment.
- Confirm/ticket before the ticketing time limit; retrieve, void, cancel, refund, and reconcile.
- Process airline schedule changes.
- Prevent duplicate booking and charge.

## 3. Nonfunctional requirements

- Correctness over immediate success.
- Durable workflow survives process/region failure.
- Every mutation idempotent.
- Unknown external outcome represented and resolved.
- PII/payment security and complete audit.

## 4. Capacity

Assume 500,000 attempts/day, 20× peak:

```text
average ≈ 5.8 TPS; peak ≈ 116 TPS
```

Relational workflow state easily handles throughput; external tail latency and correctness dominate. This is a deliberate upper bound: at ~500:1 look-to-book it implies ~250M searches/day, while 5M searches/day yields only ~10k attempts/day (~2.3 TPS at peak).

## 5. Entities/state

```text
booking, booking_step, offer_reference,
supplier_hold(pnr, ticket_by), allotment, ticket, schedule_change,
payment_attempt, traveler_token, outbox_event, reconciliation_case
```

State:

```text
CREATED -> REVALIDATING -> HOLD_ACTIVE -> PAYMENT_PENDING
-> CONFIRM_PENDING -> CONFIRMED
void window: CONFIRMED -> VOID_PENDING -> VOIDED
repair: PRICE_CHANGED, SOLD_OUT, SUPPLIER_UNKNOWN,
PAYMENT_UNKNOWN, SCHEDULE_CHANGE_PENDING, REFUND_PENDING
```

- `HOLD_ACTIVE` means a PNR exists but is not ticketed; `CONFIRMED` means the ticket is issued. A scanner over `(state, ticket_by)` tickets or cancels before the ticketing time limit minus a margin; otherwise the airline auto-cancels the PNR.
- Cancellation inside the void window (carrier/BSP/ARC-dependent, often same-day) goes `VOID_PENDING -> VOIDED` with a full reversal; after it, `REFUND_PENDING` under fare rules. Payment voids and refunds are separate `payment_attempt` rows with their own idempotency keys.

## 6. API

```http
POST /v1/bookings
Idempotency-Key: ...
GET /v1/bookings/{id}
POST /v1/bookings/{id}/cancellations
```

Request references `search_id/offer_id`; server loads amount/provenance. Bind the `Idempotency-Key` to a canonical request hash before any supplier call:

- Same key and payload after completion: replay the stored original response.
- Same key, different payload: `422 IDEMPOTENCY_KEY_REUSED`; original still running: `409 REQUEST_IN_PROGRESS` with `Retry-After`; missing key: `400 IDEMPOTENCY_KEY_MISSING`.
- Domain conflicts are separate problem+json codes (`409 OFFER_STALE`, `409 INVALID_STATE_TRANSITION`); clients branch on `code`, not the HTTP status alone.

These codes align with IETF Internet-Draft `draft-ietf-httpapi-idempotency-key-header-09` (published November 21, 2026; a draft, not a standard).

## 7. Database and indexes

- Relational booking DB for transitions/idempotency/outbox.
- Unique `(customer_id, idempotency_key)` storing `request_hash` and the original response.
- Unique stable supplier client reference where supported; unique `(supplier_id, pnr)`.
- Index `(state, updated_at)` for reconciliation; `(state, ticket_by)` for the ticketing-deadline scanner.
- Allotment we own by contract: conditional decrement `UPDATE allotment SET sold = sold + :n WHERE allotment_id = :a AND sold + :n <= capacity` (zero rows = sold out); ticket against the block and return unsold seats to the airline by the contract's `release_at`.
- Encrypt/tokenize traveler/PII; payment method remains tokenized.

## Explained issues: success in one system is not success everywhere

### Searching a seat does not own it

**Meaning:** cached supplier availability is advisory, while a contracted allotment is locally managed capacity.
**Example:** Emma and another traveler select the same last external seat.
**Impact:** decrementing a local cache cannot prevent airline oversell.
**Fix:** revalidate/hold through the supplier; only enforce local conditional capacity
decrement for inventory the platform truly owns by contract.
**Trade-off:** external contention depends on supplier capabilities; owned allotments add
release deadlines and reconciliation obligations rather than replacing supplier ticket truth.

### A repeated click and an ambiguous external retry are different problems

**Meaning:** local uniqueness prevents duplicate workflow creation, but sent supplier effects also need stable identity.
**Example:** Emma retries after ticket E11 issued but local confirmation failed.
**Impact:** a new supplier reference creates another ticket despite a neat local state machine.
**Fix:** claim customer-scoped key/request hash before external work,
persist downstream identities, and query/resend the same unknown operation only under supplier policy.
**Trade-off:** unsupported lookup/idempotency needs conservative Processing/manual recovery;
do not claim a local unique index alone guarantees one external ticket.

### Payment order depends on who charges and what the supplier supports

**Meaning:** "pay then book" is not one universal integration contract.
**Example:** an airline-MoR supplier charges the card itself during ticketing,
but the platform also captures through its own gateway.
**Impact:** a double charge or incorrectly owned refund/chargeback responsibility.
**Fix:** persist merchant-of-record and capabilities per contract; platform-MoR flow
prefers supplier hold, authorization, ticketing, then capture.
**Trade-off:** suppliers without holds require explicit payment-first/supplier-first exposure and compensation.
Airline-MoR flow records the supplier payment outcome and does not duplicate platform capture.

### Hold and authorization deadlines can invalidate a delayed workflow

**Meaning:** a reserved seat and reserved funds expire on different clocks.
**Example:** a worker restart delays E11 past `ticket_by`; the airline auto-cancels.
**Impact:** funds may remain authorized while no valid travel reservation exists.
**Fix:** persist/scan deadlines, act before safety margins, and resolve payment expiry/re-authorization.
**Trade-off:** deadline-driven release may lose a recoverable sale; failing to act hides an inevitable cancellation.

### Cancellation after ticketing is not always clean compensation

**Meaning:** void windows and refund penalties change the reversibility of an issued ticket.
**Example:** leg A tickets, leg B fails, and A's void window has already closed.
**Impact:** cancelling can incur penalties and leave the customer without the intended itinerary.
**Fix:** hold all legs first where possible; recover forward before remaining deadlines,
then void within eligible windows or refund/rebook with consent and manual escalation.
**Trade-off:** forward recovery carries cost/exposure; supplier-specific rules decide when it is preferable.

### Notifications and schedule changes must not rewrite truth casually

**Meaning:** email delivery is not ticket confirmation, and later airline changes are new business events.
**Example:** notification fails after E11 tickets, or the airline changes a connection time.
**Impact:** duplicate purchase on notification failure or missed passenger disruption.
**Fix:** asynchronous notification from durable events; versioned schedule-change ingestion,
connection checks, and explicit accept/rebook/refund workflow.
**Trade-off:** recovery/user communication takes time and needs policy ownership;
keep pending cases visible rather than silently overwriting an issued itinerary.

## 8. Architecture

```mermaid
flowchart LR
    Client --> API[Booking API]
    API --> Workflow[Durable Booking Workflow]
    Workflow --> DB[(Booking DB + Outbox)]
    Workflow --> Supplier[Supplier Adapter]
    Workflow --> Payment[Payment Gateway]
    Supplier --> External[Airline / Aggregator]
    Payment --> PSP
    DB -. events .-> Bus[(Event Bus)]
    Bus --> Notify[Notification / Ticket]
    Recon[Reconciler] --> Workflow
```

### Architecture walkthrough: durable intent around external effects

This conceptual HLD does not prescribe a deployment per box.
Solid arrows describe calls; DB → Event Bus and notification consumption are asynchronous.
The reconciler branch is a recovery process, not a required step of every HTTP request.

| Component / arrow | Responsibility |
| --- | --- |
| Client → Booking API | Authenticate ownership, validate server offer reference, and claim request identity |
| API → Durable Booking Workflow | Start/resume a persisted state machine, potentially beyond HTTP lifetime |
| Workflow → Booking DB + Outbox | Persist intent, outcome, version/deadline, and pending event atomically |
| Workflow → Supplier Adapter | Reprice/hold/ticket/cancel/status using supplier-specific capabilities |
| Adapter → Airline/Aggregator | Execute actual external reservation/ticket effects |
| Workflow → Payment Gateway → PSP | Track authorization/capture/void/refund operations and provider outcomes |
| DB → Event Bus | Relay committed outbox events with retryable delivery |
| Bus → Notification/Ticket | Communicate the persisted outcome and generate documents; do not create booking truth |
| Reconciler → Workflow | Find aged pending/unknown steps, query supplier/payment status, and apply guarded repair |

Airline owns external reservation/ticket truth; PSP owns its executed money outcome.
Local DB owns workflow identity, attempts, and approved local inventory where applicable.
The Event Bus transports facts; it does not make a ticket exist.
The shown payment path is platform-MoR practice. Airline-MoR uses the contract's
PCI vault/proxy route and records outcome without platform capture.

**Happy path:**

1. Emma posts a server-owned offer and request identity; API persists a single workflow.
2. Workflow records revalidation intent, loads supplier terms/current availability, and checks consent.
3. Adapter obtains E11 hold and `ticket_by`; local state stores both.
4. Platform-MoR payment authorizes with a persisted operation key and expiry.
5. Workflow tickets before deadlines, records supplier identifiers, then attempts capture.
6. Local outcome and outbox facts commit; Emma sees Confirmed or an honest pending state.
7. Event relay/notification deliver the result independently; consumer retries cannot purchase again.

**Cancellation/update:** cancellation claims a new operation identity, checks fare/void rules,
requests supplier reversal and the correct payment void/refund, and retains all outcomes.
A release scanner must not undo a confirmed/in-payment hold; use guarded state transitions
and transactional owned-capacity release. Schedule changes create explicit pending customer actions.

**Failure recovery:** persist intent before send so a restart can identify ambiguous effects.
Query E11/payment status after timeout; absence in a lagging search is not proof of no charge.
After external success/local-write failure, reconciliation completes local state rather than issuing again.
Outbox relay retries delivery; expired authorization and multi-leg partial ticketing follow policy-controlled recovery.

**Sync versus async:** a request may await several steps, but durable execution continues/resumes
without its original process. Scanners, event delivery, and reconciliation are background work.
No transaction atomically commits airline, PSP, and local DB.
The trade-off is visible Processing states and operational recovery burden instead of false immediate certainty;
compensation may have penalties and cannot promise every issued ticket is freely reversible.

## 9. Components

- Workflow persists step before/after every external effect.
- Supplier adapter owns auth/protocol/idempotency/status.
- Payment gateway owns authorization unknowns and ledger.
- Merchant of record is per supplier contract, stored as `merchant_of_record` on the booking. If we are MoR, we authorize and capture, own refunds and chargebacks, and settle with the airline via BSP/ARC or supplier billing. If the airline is MoR, the card passes through a PCI vault/proxy as the form of payment in the ticketing request; we record the outcome and capture nothing.
- Reconciler resolves old unknown states.
- Notification is asynchronous and never determines booking truth.

## 10. Booking sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant B as Booking
    participant S as Supplier
    participant P as Payment
    C->>B: Create booking
    B->>S: Reprice/revalidate
    S-->>B: Current offer
    B->>S: Create hold
    S-->>B: PNR + ticket_by
    B->>P: Authorize
    B->>S: Confirm/ticket
    B->>P: Capture after ticket issued
    B-->>C: CONFIRMED or PROCESSING
```

If supplier has no hold, choose payment-first versus supplier-first explicitly and compensate the losing side.

When we are merchant of record, capture only after the ticket is issued; if ticketing fails, void the authorization. A capture or void timeout becomes `PAYMENT_UNKNOWN` and goes to reconciliation. If ticketing is deferred toward `ticket_by`, ticket and capture before `auth_expires_at` or reauthorize.

## 11. Scaling and partitioning

- Stateless APIs; booking keyed to one home shard/region.
- One workflow lease/version owner at a time.
- Connector bulkheads by supplier.
- Reconciliation workers partition by state/age.
- Multi-AZ DB; fenced regional failover.

## 12. Cache and queues

- Search offer cache is advisory only.
- Cache static supplier policy/reference.
- Outbox publishes booking events.
- Queue notification, ticket document generation, and reconciliation.
- Retried commands reuse the same downstream identity.

## 13. Failures

- `PRICE_CHANGED`: never auto-accept. Return a new quote (`quote_id`, total, `expires_at`); the client resubmits with the new `quote_id` as explicit customer consent. An honor-or-reprice policy owned by Product with Finance decides which small changes are absorbed.
- Supplier timeout after send: `SUPPLIER_UNKNOWN`, query stable reference before retry.
- Payment timeout: `PAYMENT_UNKNOWN`, webhook/status/reconcile.
- Authorized but ticketing fails: void the authorization (a `VOID` `payment_attempt`; unknown goes to reconciliation); refund only what was captured.
- Confirmed but local write fails: supplier status reconciliation completes local record.
- Schedule change: ingest supplier schedule-change messages or PNR sync as versioned events, re-check connections, move to `SCHEDULE_CHANGE_PENDING`, and offer accept, rebook, or refund per carrier policy and applicable passenger-rights rules (confirm with Legal).
- Multi-supplier itinerary: hold every leg before ticketing any; holds are compensable by release. Ticketing is the pivot: it stops being cleanly compensable once the void window closes. If leg B fails after leg A is ticketed, first recover forward before B's `ticket_by` (resolve an unknown outcome with B's original idempotency key; after a definite failure, retry with a new key or rebook B with customer consent); otherwise void A inside its window, else refund under fare rules; unresolved cases go to manual review.

## 14. Consistency/availability

- Supplier is authoritative for external inventory/ticket.
- Local booking state is strongly consistent and may temporarily be processing/unknown.
- No global ACID transaction across supplier/payment.
- Saga plus compensation/reconciliation provides business consistency.
- RPO/RTO: bookings, payments, and the ledger need RPO ≈ 0 via synchronous/quorum replication and RTO in minutes; the search offer cache is rebuildable (no RPO; RTO = warm-up).

## 15. Trade-offs

Supplier hold + payment authorization + confirmation is ideal. Without hold, payment-first risks refund; supplier-first risks unpaid reservation. Select per supplier contract and keep one durable state machine rather than hiding differences in branches.

Decision rights: Partner/Supplier management owns contracts, allotments, and merchant-of-record terms; Payments owns capture policy; Product owns honor-or-reprice; Finance owns reconciliation; Legal/Compliance owns passenger-rights rules.

## Security/testing/metrics

Tokenize payment/PII, least privilege supplier credentials, signed callbacks, audit access. Test duplicate requests, timeout before/after send, webhook order, process death at every step, price change, sold out, `ticket_by` expiry, void-window boundary, schedule change, one leg failing in a multi-supplier itinerary, compensation, and reconciliation. Roll out per supplier by canary; version workflow definitions and pin in-flight bookings to their version, so rollback routes only new bookings to the old path. Track booking success, reprice mismatch, supplier/payment p99, unknown state age, duplicate prevented, refund/void lag, and reconciliation divergence.

## Follow-ups

**How prevent duplicate booking?** Local unique idempotency plus stable supplier reference/status lookup.  
**Payment or supplier first?** Prefer supplier hold then auth; otherwise explicit compensation trade-off.  
**What user sees on timeout?** `PROCESSING`, not false failure.

**Interviewer checkpoint:** After the state machine, pause: "Who is merchant of record for each supplier, and do suppliers give PNR holds with a ticketing time limit and a void window, or must we ticket immediately?"

## Learning resources

Question evidence: [original report](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda)
and [specific audit](../../14-browser-source-audit.md#11-staffsse-flight-booking-and-architecture-comparison).
**Technical learning, not question evidence:**

- [Saga pattern](https://microservices.io/patterns/data/saga.html): understand local transactions, compensation, and why external booking cannot be one ACID commit.
- [Stripe payment holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): study payment authorization expiry independently of airline PNR deadlines.
- [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests): learn replay behavior; supplier ticket retry semantics are contract-specific, not guaranteed by analogy.
- [Stripe Search](https://docs.stripe.com/search): understand why delayed visibility means "not found" may not establish "not charged".

## Spoken close

> Search is advisory; booking is a durable saga. I load the server offer, reprice, create a supplier hold when possible, authorize payment with stable identity, confirm, and publish from an outbox. Every ambiguous external call becomes a visible unknown state that webhook/status lookup and reconciliation resolve without duplicate booking or charge.

