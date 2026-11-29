# Flight Booking System

> **Source:** [Reddit — Backend Staff/SSE Agoda interview experience](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) — browser-verified October 2025 platform-round report covering contention, payment failures, and aggregator synchronization.

## 1. Clarifying questions

- Does Agoda own any inventory or is every seat supplier-owned?
- Supplier hold, idempotency, webhook, and status-query support?
- Payment authorization/capture sequence and refund policy?
- Booking volume, regions, SLA, and allowed `PROCESSING` state?
- Search/reprice mismatch tolerance and customer experience?

## 2. Functional requirements

- Select a server-owned search offer.
- Reprice/revalidate inventory.
- Create supplier hold/reservation.
- Authorize/capture payment.
- Confirm/ticket, retrieve, cancel, refund, and reconcile.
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

Relational workflow state easily handles throughput; external tail latency and correctness dominate.

## 5. Entities/state

```text
booking, booking_step, offer_reference,
supplier_hold, payment_attempt, traveler_token,
outbox_event, reconciliation_case
```

State:

```text
CREATED -> REVALIDATING -> HOLD_ACTIVE -> PAYMENT_PENDING
-> CONFIRM_PENDING -> CONFIRMED
repair: PRICE_CHANGED, SOLD_OUT, SUPPLIER_UNKNOWN,
PAYMENT_UNKNOWN, VOID_PENDING, REFUND_PENDING
```

## 6. API

```http
POST /v1/bookings
Idempotency-Key: ...
GET /v1/bookings/{id}
POST /v1/bookings/{id}/cancellations
```

Request references `search_id/offer_id`; server loads amount/provenance. Same key/body returns original resource; conflicting reuse returns `409`.

## 7. Database and indexes

- Relational booking DB for transitions/idempotency/outbox.
- Unique `(customer_id, idempotency_key)`.
- Unique stable supplier client reference where supported.
- Index `(state, updated_at)` for reconciliation.
- Encrypt/tokenize traveler/PII; payment method remains tokenized.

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

## 9. Components

- Workflow persists step before/after every external effect.
- Supplier adapter owns auth/protocol/idempotency/status.
- Payment gateway owns authorization unknowns and ledger.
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
    B->>P: Authorize
    B->>S: Confirm/ticket
    B-->>C: CONFIRMED or PROCESSING
```

If supplier has no hold, choose payment-first versus supplier-first explicitly and compensate the losing side.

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

- Reprice changes: return explicit new quote/confirmation action.
- Supplier timeout after send: `SUPPLIER_UNKNOWN`, query stable reference before retry.
- Payment timeout: `PAYMENT_UNKNOWN`, webhook/status/reconcile.
- Authorized but supplier fails: void/refund.
- Confirmed but local write fails: supplier status reconciliation completes local record.

## 14. Consistency/availability

- Supplier is authoritative for external inventory/ticket.
- Local booking state is strongly consistent and may temporarily be processing/unknown.
- No global ACID transaction across supplier/payment.
- Saga plus compensation/reconciliation provides business consistency.

## 15. Trade-offs

Supplier hold + payment authorization + confirmation is ideal. Without hold, payment-first risks refund; supplier-first risks unpaid reservation. Select per supplier contract and keep one durable state machine rather than hiding differences in branches.

## Security/testing/metrics

Tokenize payment/PII, least privilege supplier credentials, signed callbacks, audit access. Test duplicate requests, timeout before/after send, webhook order, process death at every step, price change, sold out, compensation, and reconciliation. Track booking success, reprice mismatch, supplier/payment p99, unknown state age, duplicate prevented, refund/void lag, and reconciliation divergence.

## Follow-ups

**How prevent duplicate booking?** Local unique idempotency plus stable supplier reference/status lookup.  
**Payment or supplier first?** Prefer supplier hold then auth; otherwise explicit compensation trade-off.  
**What user sees on timeout?** `PROCESSING`, not false failure.

## Spoken close

> Search is advisory; booking is a durable saga. I load the server offer, reprice, create a supplier hold when possible, authorize payment with stable identity, confirm, and publish from an outbox. Every ambiguous external call becomes a visible unknown state that webhook/status lookup and reconciliation resolve without duplicate booking or charge.

