# Order Orchestration Service

> **Source:** [Hello Interview — Design an Order Orchestration Service](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda) — browser-verified prompt with Agoda visibly associated; no round, volume, or mandated protocol was shown.

## What was asked

Coordinate payment, inventory, vendors, and user communication to complete orders reliably across distributed services. Explain consistency and recovery when only some steps succeed.

**Source boundary:** [Audit of this specific prompt](../../14-browser-source-audit.md#16-order-orchestration); [original-source index](../../sources.md#round-3). No volume, SLA, interview round, or mandatory workflow protocol was visible. Saga steps, ordering, and compensation policies below are proposed solution decisions.

## Beginner guide: one order crosses several independent businesses

Imagine Niran books a RiverView room. Our inventory service reserves availability,
the payment service authorizes his card, RiverView confirms its reservation, and
we capture payment and notify Niran. Each participant can succeed while another fails.

**Actors:** customer, order coordinator, inventory owner, payment owner, vendor,
notification workers, and repair operators.
**Simple goal:** know which steps really happened, finish or explicitly repair the
order, and never charge/book twice merely because a response was lost.

**Scope:** sequence, durable progress, deadlines, cancellations, and recovery.
Inventory calculations, card processing, and vendor fulfillment remain domain
responsibilities; the orchestrator is not allowed to write their databases directly.
Email delivery is not a prerequisite for a correctly confirmed order.

**Original versus practice:** the prompt names participating domains and consistency
needs but supplies no mandatory starting diagram, volume, or workflow protocol.
RiverView is fictional; vendor-confirmation-as-pivot and authorization-first are
chosen practice policies. Another product may have a different irreversible step.

Read this guide, the issue stories, and the architecture walkthrough first. Then
follow the state machine and step budgets; finally study engines, migration, and
failure tests. The existing 15-step structure supplies the complete technical answer.

### Small glossary

| Term | Meaning for Niran's order |
| --- | --- |
| HLD | High-Level Design: major responsibilities and information paths, not exact servers |
| Orchestrator | Coordinator recording which domain step is next |
| Saga / compensation | Series of local commits / a business action undoing an earlier effect |
| Pivot / forward recovery | First not-cleanly-reversible step / finishing required work after it |
| Authorize / capture / void | Hold card capacity / collect funds / remove unused authorization |
| Idempotent step | Re-delivery uses the same identity and does not repeat the intended effect |
| Outbox / inbox | Durable outgoing work / incoming-event deduplication record |
| Lease / fence | Temporary worker ownership / rejecting an old worker's writes |
| 3DS / PSP | Customer card authentication / payment service provider |
| DLQ / reconciliation | Isolated failed messages / comparing records to resolve unfinished work |
| Version / RPO / RTO | Workflow definition or state revision / tolerated data loss / recovery time |

### Issues explained: why “try each API and roll back” is insufficient

These risks motivate the proposed solution; they are not disclosed defects in an
original source implementation.

#### Assuming a database rollback undoes vendor success

**Meaning:** a local rollback cannot cancel a reservation committed in RiverView's system.
**Example:** the vendor confirms, then capture fails and the orchestrator deletes its order.
**Impact:** RiverView still expects a guest, the customer may owe money, and operators
cannot see the obligation because the local record disappeared.
**Fix:** persist every outcome, identify the pivot, and recover payment forward after
vendor confirmation; cancel explicitly only under the vendor's cancellation terms.
**Tradeoff:** the workflow may remain action-required or incur a cancellation penalty.
A saga restores business consistency, not the illusion that nothing ever happened.

#### Retrying a command without knowing whether it succeeded

**Meaning:** a timeout reveals missing knowledge, not a failed external effect.
**Example:** RiverView creates reservation R101, but the response to our worker is lost.
**Impact:** repeating with a new reference may create R102 and consume another room.
**Fix:** persist the step identity before send, reuse it for an unknown resend, and
query vendor/payment status by the known reference before starting a new attempt.
**Tradeoff:** some vendors lack strong idempotency/status APIs; such cases need
bounded reconciliation and manual review, not a claim of universal exactly-once delivery.

#### Forgetting that reservations and authorizations expire

**Meaning:** the order crosses independent clocks, not one common transaction deadline.
**Example:** a 15-minute card challenge consumes the inventory hold; the vendor later
confirms just as the authorization reaches its capture window.
**Impact:** the order may be confirmed without inventory or with uncollectible payment.
**Fix:** nest step deadlines within reservation and payment lifetimes, extend owned
holds safely, store provider `auth_expires_at`, and request a new method before the
vendor's useful cancellation deadline.
**Tradeoff:** longer reservations reduce availability; short deadlines hurt conversion.
Product and partner terms must choose the policy, not an arbitrary worker timeout.

#### Deploying new workflow code over old in-flight orders

**Meaning:** long-lived orders may reach a step whose semantics changed after creation.
**Example:** version N authorizes first; N+1 expects immediate capture before vendor work.
**Impact:** replay or resume can skip money collection or capture it twice.
**Fix:** pin definition versions and keep compatible handlers until old workflows drain;
test recorded histories and introduce new states before emitting them.
**Tradeoff:** several versions coexist operationally. A rollback changes new routing,
not the history of already-executed business actions.

## 1. Clarifying questions

- Product/order type and participating domains?
- Inventory reservation and vendor idempotency capabilities?
- Payment authorize/capture order and authorization validity (`auth_expires_at`)?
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
-> VENDOR_CONFIRMED (pivot) -> CAPTURE_PENDING -> CAPTURED -> CONFIRMED
capture attempt: CAPTURE_PENDING -> CAPTURED | CAPTURE_FAILED | CAPTURE_UNKNOWN
repair before pivot: CANCEL_PENDING, VOID_PENDING
repair after pivot: REAUTH_PENDING, PAYMENT_METHOD_REQUIRED (until payment_deadline_at),
                    VENDOR_CANCEL_PENDING, REFUND_PENDING, MANUAL_REVIEW
```

**Pivot = `VENDOR_CONFIRMED`**, the first step that cannot be cleanly compensated (the vendor may refuse or penalize cancellation). Before it, compensate: release inventory, void the authorization. After it, recover forward—resolve an unknown capture with its original key or retry a soft decline with a new key, reauthorize, request a new payment method—and only then compensate explicitly by cancelling the vendor booking, possibly with a penalty.

## 6. API

```http
POST /v1/orders          # Idempotency-Key
GET  /v1/orders/{id}
POST /v1/orders/{id}/cancellations
```

Return `PROCESSING/ACTION_REQUIRED` when external outcome is unknown; do not lie with terminal failure.

## 7. Database/indexes

- Relational workflow DB with optimistic version; `workflow.definition_version` pinned at creation.
- Unique `(customer/merchant, idempotency_key)`.
- `workflow_step` unique `(workflow_id, step_name, attempt_identity)`.
- Index `(state, next_retry_at)` and `(state, updated_at)`.
- `payment_reference` copies `auth_expires_at` from Payment; index `(status, auth_expires_at)` drives the expiry scanner (capture or reauthorize with a safety margin; alert on near-expiry backlog).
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

### Architecture walkthrough: coordinator state is not everyone's data

This **conceptual HLD** describes responsibilities, not a required microservice fleet.
The solid domain arrows represent commands/status reads; they may be direct calls
or queued activities. Dotted DB-to-bus arrows are asynchronous committed facts.

- **Client → Order API/Orchestrator:** submit one intended order with an idempotency
  key; GET retrieves durable progress even if the original request timed out.
- **Order → Workflow DB + Outbox:** commit order/step state, version, deadlines, and
  outgoing work. This DB owns progress, not inventory quantities or bank balances.
- **Order → Inventory Service:** reserve/extend/release by stable reservation identity.
  Inventory decides whether that reservation is valid.
- **Order → Payment Service:** authorize/capture/void/refund by stable operation
  identities. Payment owns money facts and supplies the authorization expiry.
- **Order → Vendor/Fulfillment:** confirm/query/cancel fulfillment under the partner's
  contract. Vendor confirmation is the chosen pivot in this illustrative policy.
- **Workflow DB → Event Bus:** an outbox relay publishes committed facts after the
  local transaction. Publishing and DB commit are not one external transaction.
- **Bus → Communication:** send customer messages idempotently from durable facts.
  Notification retries do not rerun inventory or payment.
- **Bus → Analytics:** build eventual reporting; reports do not advance workflows.
- **Reconciliation/Repair → Order:** scan overdue/unknown steps, query domain owners,
  and submit guarded repair actions through the orchestrator.

Domain services need their own durable state and idempotency; this drawing does not
claim that one workflow DB transaction atomically commits their outcomes too.
The sequence diagram compresses durable step scheduling into command arrows.

#### Numbered happy path

1. Niran's key is bound to his order request and workflow version.
2. The coordinator persists reserve work, then inventory returns a reservation.
3. It records authorization work; Payment returns approved capacity plus expiry.
4. It records vendor-confirm work; RiverView confirms reservation R101.
5. At the pivot, the coordinator records the vendor obligation and schedules capture.
6. Payment captures within the authorization window and returns a durable result.
7. The coordinator commits confirmed progress and notification outbox together.
8. Niran can query confirmation; communication and analytics catch up asynchronously.

#### Cancellation before and after the pivot

1. Before vendor confirmation, cancel only after resolving any unknown vendor command;
   then void authorized money and release inventory through their owners.
2. After confirmation, a failed capture triggers forward recovery: resolve unknown,
   retry eligible definite failure with a new operation, or reauthorize if expired.
3. If necessary ask Niran for a payment method before the recorded payment deadline.
4. If recovery is exhausted, explicitly cancel RiverView's reservation under its
   penalty policy, void/refund as applicable, release inventory, and notify Niran.
5. A compensation failure remains durable pending work; “cancelled” must not conceal
   an outstanding vendor obligation or unresolved charge.

#### Failure recovery and tradeoffs

A worker crash after domain success is repaired with the saved step identity and
status lookup; short leases plus conditional versions prevent two owners advancing
the same state. An outbox crash delays facts but does not erase progress. A poison
event has a DLQ owner and replay procedure. Reconciliation compares what the workflow
expects with what each domain actually committed. Orchestration buys one queryable
recovery story at the cost of durable timers, versioning, and operational ownership.
Choreography is still useful for analytics/email, whose failure must not block money.

## 9. Components

- Orchestrator owns sequence/progress, not domain data.
- Inventory owns reservation.
- Payment owns money state/ledger and enforces `Σcaptured ≤ authorized` and `Σrefunded ≤ Σcaptured`; the workflow copies `auth_expires_at` (PSP value preferred) to schedule capture before expiry.
- Capture policy (Payments with Product; Finance signs off): capture on vendor confirmation, so a vendor failure costs only a void. Immediate sale is the alternative where vendor failure is rare, at the cost of refunds.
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
    O->>P: Authorize (stores auth_expires_at)
    O->>V: Confirm fulfillment
    Note over O,V: Pivot - a confirmed vendor booking cannot be cleanly undone
    O->>P: Capture (same step key on retry)
    alt Captured
        O-->>C: Confirmed
    else Capture failed or unknown
        O->>P: Resolve unknown, retry soft decline, or reauthorize
        O-->>C: Action required - new payment method before deadline
        O->>V: Deadline missed - cancel booking (penalty possible)
        O->>P: Void remaining authorization
        O->>I: Release
        O-->>C: Cancelled and notified
    end
```

Every command uses a stable workflow-step idempotency key; each step is persisted before dispatch and after outcome.

Per-step budgets (illustrative assumption):

| Step | Attempt timeout | Step deadline | On expiry |
|---|---|---|---|
| Reserve | 300 ms | 2 s | Fail order; nothing to undo |
| Authorize | 10 s | 60 s; 3DS challenge 15 min | `UNKNOWN` → status query/reconcile; decline → release |
| Confirm vendor (pivot) | 30 s | 15 min | `UNKNOWN` → vendor status query; failure → void + release |
| Capture | 10 s | `auth_expires_at` − margin; recovery until `payment_deadline_at` | Capture-failure path (section 13) |
| Notify | async | 5 min | Retry/DLQ; never blocks `CONFIRMED` |

Deadlines nest: the inventory hold must outlive authorize + vendor confirmation (≈16 min; ≈30 min with 3DS), and the workflow extends it during capture recovery. Set `payment_deadline_at` before the vendor's free-cancellation cutoff where one exists.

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
- Payment authorized, vendor fails (before the pivot): void authorization/release.
- Vendor confirmed, capture fails or is unknown (after the pivot)—a first-class path:
  1. Resolve `CAPTURE_UNKNOWN` by the known provider ID before any retry (a resend reuses its key); retry a soft decline as a new capture attempt with a new key, because a reused key can replay the stored failure.
  2. If `auth_expires_at` has passed, reauthorize (a new attempt with its own key; it can be declined).
  3. `PAYMENT_METHOD_REQUIRED`: ask the customer for a new payment method before `payment_deadline_at`.
  4. Otherwise cancel the vendor booking (penalty possible), void any remaining authorization, release inventory, and notify the customer.
  5. High value or a penalty above a Risk-owned threshold → `MANUAL_REVIEW`.
- Provider timeout: step `UNKNOWN`, status lookup/reconcile.
- Worker dies after domain success: redelivered stable command returns existing result.
- Event duplicates/out of order: inbox and expected-state transition.

## 14. Consistency/availability

- No ACID transaction across domains/external providers.
- Local workflow state strongly consistent.
- Saga provides eventual business consistency through compensation.
- Favor visible `PROCESSING` over unsafe retry/fake rollback.
- Region ownership/fencing prevents two coordinators.
- RPO/RTO: workflow, order, and payment state RPO ≈ 0 via synchronous/quorum replication, RTO in minutes with fenced failover; read views and caches are rebuildable (no RPO).

## 15. Trade-offs

Orchestration is preferred for critical multi-step workflows because sequence, compensation, timeout, and repair need one queryable view. Choreography remains appropriate for analytics/notification. A “god service” must not bypass domain APIs/databases.

## Engine, versioning, and migration

| Option | Gains | Costs |
|---|---|---|
| Temporal (self-hosted or cloud) | Durable timers, retries, replayed history, visibility, versioning APIs | Deterministic workflow code; history-size limits (continue-as-new); a new stateful platform to operate |
| AWS Step Functions Standard | Managed; executions up to 1 year; AWS integrations | Billed per state transition (≈50M+/day here); AWS lock-in; Express (≤5 min) is too short for vendor waits |
| Build: workflow DB + outbox + timer scanner | Full control over schema, ownership, and repair | Timers, leases, versioning, visibility, and repair tooling are ours to build |

Decision: buy an engine when many teams need long-running workflows; build on the workflow DB when this is the only critical saga and the team already runs the database and outbox well.

- Versioning: pin `definition_version` per workflow; deploy N+1 beside N, route only new orders to N+1, and drain N. Replay engines need deterministic workflow code (no wall clock, randomness, or I/O outside activities); use version markers (`GetVersion`/patching) and replay recorded histories in CI.
- Rollback: route new orders back to N; keep N+1 handlers deployed until its in-flight instances drain. Schema changes go expand → migrate → contract; readers learn a new state before any writer emits it.
- Decision rights: Payments owns capture policy and retries (with Product; Finance signs off); Partner management owns vendor cancellation terms; Risk owns review thresholds; Product owns customer messaging and `payment_deadline_at`; the orchestration team owns SLOs and on-call.

## Testing/metrics

State-transition/model tests, duplicate commands/events, timeout before/after send, crash at each durable boundary, compensation failures, capture failure after the pivot, replay of recorded histories against a new workflow version, queue outage, region failover, and reconciliation. Track orders by state/age, step retry/unknown, inventory release lag, payment void/refund lag, near-expiry authorization backlog, vendor p99, DLQ, and manual-review backlog.

## Follow-ups

**Why saga not 2PC?** External systems do not participate and availability would suffer.  
**Orchestration or choreography?** Orchestrate correctness-critical sequence; choreograph side effects.  
**Exactly once?** Stable identities and conditional effects over at-least-once transport.

**Interviewer checkpoint:** After the state model, pause: "Is vendor confirmation the pivot—can a confirmed vendor booking be cancelled, and at what penalty—so a capture failure means forward recovery before cancellation?"

## Learning resources

Evidence: [original order prompt](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda)
and [specific audit](../../14-browser-source-audit.md#16-order-orchestration) state the
participants without mandating a protocol. These are **technical learning, not question evidence**:

- [Saga pattern](https://microservices.io/patterns/data/saga.html): local transactions, compensation, and why a pivot changes recovery.
- [Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html): committing progress and publishable work without a DB-to-broker gap.
- [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests): why unknown resends reuse a key but a definite failed operation may need a new attempt.
- [Stripe payment holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): authorization expiry and capture timing.

## Spoken close

> I use a durable orchestration saga whose steps are persisted, idempotent, and retryable. Steps before the vendor-confirmation pivot are compensated; capture after it recovers forward—retry, reauthorize, new payment method—before any explicit cancellation. Inventory, payment, and vendor services retain ownership; outbox/inbox messaging and reconciliation recover process or network failures. Customer-visible processing states represent unavoidable uncertainty honestly.

