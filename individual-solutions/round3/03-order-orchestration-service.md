# Order Orchestration Service

> **Source:** [Hello Interview — Design an Order Orchestration Service](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda) — browser-verified prompt with Agoda visibly associated; no round, volume, or mandated protocol was shown.

## 1. Clarifying questions

- Product/order type and participating domains?
- Inventory reservation and vendor idempotency capabilities?
- Payment authorize/capture order?
- Customer-visible atomic outcome and cancellation rules?
- Throughput, workflow duration, and manual-review tolerance?

## 2. Functional requirements

- Create order idempotently.
- Reserve inventory.
- Authorize/capture payment.
- Confirm vendor/fulfillment.
- Send communication.
- Cancel/compensate/refund and expose progress.

## 3. Nonfunctional requirements

- No duplicate charge/order.
- Durable resume after process/queue/service loss.
- Explicit unknown/processing states.
- Domain services retain ownership.
- Complete audit, reconciliation, and operational repair.

## 4. Capacity

Assume 10 million orders/day and 10× peak:

```text
average ≈ 116 TPS; peak ≈ 1,160 TPS
5 workflow events/order => 50 million events/day
```

Partitioned relational workflow plus event bus is sufficient; external tail latency dominates.

## 5. Entities/state

```text
order, workflow, workflow_step, inventory_reservation,
payment_reference, vendor_confirmation, outbox, inbox
```

Example:

```text
CREATED -> INVENTORY_RESERVED -> PAYMENT_AUTHORIZED
-> VENDOR_CONFIRMED -> PAYMENT_CAPTURED -> CONFIRMED
repair: CANCEL_PENDING, VOID_PENDING, REFUND_PENDING, MANUAL_REVIEW
```

## 6. API

```http
POST /v1/orders          # Idempotency-Key
GET  /v1/orders/{id}
POST /v1/orders/{id}/cancellations
```

Return `PROCESSING/ACTION_REQUIRED` when external outcome is unknown; do not lie with terminal failure.

## 7. Database/indexes

- Relational workflow DB with optimistic version.
- Unique `(customer/merchant, idempotency_key)`.
- `workflow_step` unique `(workflow_id, step_name, attempt_identity)`.
- Index `(state, next_retry_at)` and `(state, updated_at)`.
- Local outbox and consumer inbox/dedup.

## 8. Architecture

```mermaid
flowchart LR
    Client --> Order[Order API / Orchestrator]
    Order --> DB[(Workflow DB + Outbox)]
    Order --> Inventory[Inventory Service]
    Order --> Payment[Payment Service]
    Order --> Vendor[Vendor/Fulfillment]
    DB -. events .-> Bus[(Event Bus)]
    Bus --> Notify[Communication]
    Bus --> Analytics
    Recon[Reconciliation / Repair] --> Order
```

## 9. Components

- Orchestrator owns sequence/progress, not domain data.
- Inventory owns reservation.
- Payment owns money state/ledger.
- Vendor owns fulfillment confirmation.
- Notification is choreography after durable facts.
- Repair service handles old/unknown workflows.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant C as Client
    participant O as Orchestrator
    participant I as Inventory
    participant P as Payment
    participant V as Vendor
    C->>O: Create order
    O->>I: Reserve
    O->>P: Authorize
    O->>V: Confirm fulfillment
    O->>P: Capture
    O-->>C: Confirmed
```

Every command uses a stable workflow-step idempotency key; each step is persisted before dispatch and after outcome.

## 11. Scaling/partitioning

- Partition workflow/order by order ID/home region.
- Workers acquire short conditional leases.
- Per-domain/client bulkheads and queues.
- Keep one workflow's state on one shard.
- Old/repair work separated from interactive priority.

## 12. Cache/queues

- Cache read-only order view if needed; state DB remains source.
- Outbox publishes workflow facts.
- Queue durable commands/retries with deadlines and backoff.
- DLQ requires repair/replay ownership, not silent abandonment.
- Notification queue independent from confirmation.

## 13. Failures

- Inventory reserved, payment declines: release reservation.
- Payment authorized, vendor fails: void authorization/release.
- Provider timeout: step `UNKNOWN`, status lookup/reconcile.
- Worker dies after domain success: redelivered stable command returns existing result.
- Event duplicates/out of order: inbox and expected-state transition.

## 14. Consistency/availability

- No ACID transaction across domains/external providers.
- Local workflow state strongly consistent.
- Saga provides eventual business consistency through compensation.
- Favor visible `PROCESSING` over unsafe retry/fake rollback.
- Region ownership/fencing prevents two coordinators.

## 15. Trade-offs

Orchestration is preferred for critical multi-step workflows because sequence, compensation, timeout, and repair need one queryable view. Choreography remains appropriate for analytics/notification. A “god service” must not bypass domain APIs/databases.

## Testing/metrics

State-transition/model tests, duplicate commands/events, timeout before/after send, crash at each durable boundary, compensation failures, queue outage, region failover, and reconciliation. Track orders by state/age, step retry/unknown, inventory release lag, payment void/refund lag, vendor p99, DLQ, and manual-review backlog.

## Follow-ups

**Why saga not 2PC?** External systems do not participate and availability would suffer.  
**Orchestration or choreography?** Orchestrate correctness-critical sequence; choreograph side effects.  
**Exactly once?** Stable identities and conditional effects over at-least-once transport.

## Spoken close

> I use a durable orchestration saga whose steps are persisted, idempotent, retryable, and compensatable. Inventory, payment, and vendor services retain ownership; outbox/inbox messaging and reconciliation recover process or network failures. Customer-visible processing states represent unavoidable uncertainty honestly.

