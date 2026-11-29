# Concert Booking / Flash Sale

> **Source:** [LeetCode — Agoda Bangkok Staff Software Engineer, July–August 2025](https://leetcode.com/discuss/interview-experience/7082771) — browser-verified architecture-round report emphasizing flash-sale bottlenecks, trade-offs, scale, metrics, and telemetry.

## 1. Clarifying questions

- Assigned seats, GA, or both?
- Expected concurrent arrivals, tickets, sections, and purchase limits?
- FIFO, lottery, or randomized waiting-room fairness?
- Hold/payment duration and resale/transfer?
- Geographic, anti-bot, and accessibility requirements?

## 2. Functional requirements

- Publish event and static seat map.
- Join pre-queue/waiting room.
- Fairly admit users at bounded rate.
- View approximate availability.
- Hold inventory, purchase, cancel/refund, issue ticket.
- Support operator pause and incident recovery.

## 3. Nonfunctional requirements

- Never exceed capacity.
- Survive massive synchronized burst.
- Auditable fairness and anti-bot controls.
- Graceful degradation and fast kill switches.
- Durable order/payment recovery.

## 4. Capacity

Assume 5 million users arrive in 60 seconds for 100,000 tickets:

```text
arrival burst ≈ 83,333 users/sec
maximum winners = 2%
if inventory safely handles 2,000 hold attempts/sec,
waiting room must absorb and meter the remaining burst
```

Static assets may reach millions of requests/sec and belong on CDN.

## 5. Entities/state

```text
event, queue_entry, admission_token, seat/section_inventory,
hold, hold_item, order, payment_attempt, ticket, fairness_audit
```

Admission token binds event, account/device, admission epoch, expiry, and nonce.

## 6. API

```http
POST /v1/events/{id}/queue-entries
GET  /v1/queue-entries/{id}
GET  /v1/events/{id}/availability
POST /v1/holds             # admission token + idempotency key
POST /v1/orders            # idempotency key
GET  /v1/orders/{id}
```

Do not promise exact queue position unless the algorithm can preserve it under failover.

## 7. Database/indexes

- Durable queue/admission store, strongly consistent per event/epoch.
- Inventory relational/consensus-backed partition by event/section.
- Assigned seat key `(event_id, seat_id)`.
- GA aggregate plus owned `hold_item`.
- Unique `(event_id, account_id, purchase_limit_scope)`.
- Hold expiry index and transactional outbox.

## 8. Architecture

```mermaid
flowchart LR
    User --> CDN
    User --> Edge[WAF / Bot / Device Signals]
    Edge --> Queue[Pre-Queue / Waiting Room]
    Queue --> Admit[Admission Controller]
    Admit --> Booking[Booking API]
    Booking --> Cache[(Advisory Availability)]
    Booking --> Inv[Inventory Owner]
    Inv --> DB[(Event Shards + Outbox)]
    Booking --> Pay[Payment Workflow]
    DB -. events .-> Bus[(Event Bus)]
    Bus --> Ticket[Ticket / Notification]
    Control[Operator Control Plane] --> Admit
```

## 9. Components

- CDN serves immutable event content.
- Edge blocks obvious automation before queue state.
- Queue absorbs burst; admission uses downstream health feedback.
- Inventory enforces capacity.
- Payment/order workflow handles unknown outcomes.
- Control plane can reduce admission, pause sale, or disable a section.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant U as User
    participant Q as Waiting Room
    participant A as Admission
    participant I as Inventory
    participant P as Payment
    U->>Q: Join before/on sale
    Q->>A: Eligible entry
    A-->>U: Signed bounded token
    U->>I: Hold exact inventory
    I-->>U: Hold + expiry
    U->>P: Pay/confirm
    P->>I: Confirm or release/reconcile
```

## 11. Scaling/partitioning

- One logical event home region; shard huge events by disjoint section/block.
- Admission rate dynamically follows inventory DB lock/CPU/p99 and payment health.
- Queue partition may be event/epoch buckets, with a deterministic fairness algorithm.
- Reserve capacity for retries/confirmations over new browsing.
- Avoid per-request global counters in the hottest path.

## 12. Cache/queues

- CDN and Redis/cache absorb seat-map/approximate availability reads.
- Cache cannot allocate inventory.
- Durable delayed expiry and order event queues.
- Separate priority classes: confirm/reconcile > hold > availability refresh > notification.
- Random TTL jitter/coalescing prevents stampede.

## 13. Failures

- Queue failover: preserve immutable entry rank/random seed and admission epoch.
- Token replay: nonce/account/event binding and one-use redemption.
- Oversubscription: reduce admission automatically; correctness remains in DB.
- Payment timeout: hold fenced in pending state; query/reconcile/void.
- Region loss: fence old inventory writer before promotion.
- Bot adaptation: layered signals, velocity, challenge, purchase limits; support appeal/accessibility.

## 14. Consistency/availability

- Strong inventory/order ownership.
- Queue estimate and availability display can be eventual.
- Prefer rejecting/queuing during partition to selling twice.
- Fairness means a published deterministic policy and auditable execution, not only FIFO wording.
- Notifications/tickets eventually follow confirmed order.

## 15. Trade-offs

FIFO is intuitive but vulnerable to clock/network edge and operational complexity; randomized pre-queue is often fairer for synchronized launches. Pessimistic locks are simple for tiny seat sets but must stay short; conditional version updates reduce lock waits. Strict purchase limits add identity friction but deter concentration.

## Testing/metrics

Property-test `held + sold <= capacity`; millions-to-one burst; fairness distribution and failover; duplicate token/API/webhook; bot flood; hold/payment expiry races; pause/resume and region failover. Track arrivals, admitted rate, queue age/abandonment, token redemption, hold conflict/expiry, inventory DB saturation, purchase conversion, payment unknowns, confirmed invariant, bot challenge, and fairness distribution.

## Follow-ups

**How protect the DB?** Queue/admission before booking plus read offload and bounded retries.  
**How ensure fairness?** Immutable queue identity/rank or committed random seed, signed admission, and audits.  
**What if Redis loses availability?** Rebuild advisory view; authoritative inventory remains intact.

## Spoken close

> The flash-sale problem is overload control before it is storage scale. I absorb the synchronized burst at CDN and a fair durable waiting room, meter signed admissions from live downstream health, and enforce capacity with short atomic inventory transactions. Idempotent payment recovery, writer fencing, and fairness telemetry make the system both correct and operable.

