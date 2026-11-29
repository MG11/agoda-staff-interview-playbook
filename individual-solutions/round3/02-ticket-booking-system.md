# High-Traffic Ticket Booking System

> **Prompt source:** [Hello Interview — Design a Ticket Booking System](https://www.hellointerview.com/community/questions/ticket-booking-system/cm4szwvht003pnqlrkhad2xjd?company=Agoda). **Confirmed Agoda variant:** [LeetCode — Concert booking / flash sale](https://leetcode.com/discuss/interview-experience/7082771).

> **Evidence note:** This is retained because it was in the supplied question bank and is strong preparation for the directly reported Agoda concert flash-sale design. The rendered Hello Interview ticket page did not independently show Agoda in its visible company list.

## 1. Clarifying questions

- Assigned seats, general admission, or both?
- Expected launch burst, inventory, hold duration, and purchase limit?
- Fairness/FIFO requirements and bot policy?
- Payment methods/latency and cancellation/refund?
- Multi-region write requirement?

## 2. Functional requirements

- Browse event/seat map.
- Enter waiting room and receive admission.
- Hold exact seats or GA quantity.
- Pay/confirm, issue ticket, expire/cancel/refund.
- Query order state and support reconciliation.

## 3. Nonfunctional requirements

- Zero confirmed oversell.
- Millions of users can arrive without collapsing inventory.
- Hold p95 under 500 ms after admission.
- Idempotent APIs and durable recovery.
- Fair, auditable, secure access.

## 4. Capacity

Assume 2 million users over 10 minutes and 50,000 tickets:

```text
average arrivals ≈ 3,333/sec
bursts may be 50,000–100,000 requests/sec
only 2.5% can win
```

Admission control is mandatory before inventory.

## 5. Entities/state

```text
event, section, seat_inventory, section_inventory,
admission, hold, hold_item, order, payment_attempt, ticket
```

```text
AVAILABLE -> HELD -> SOLD
              -> AVAILABLE on fenced expiry/release
```

## 6. API

```http
POST /v1/events/{event_id}/admissions
GET  /v1/admissions/{id}
GET  /v1/events/{event_id}/availability
POST /v1/holds          # Idempotency-Key
POST /v1/orders         # Idempotency-Key
GET  /v1/orders/{id}
POST /v1/orders/{id}/cancellations
```

Admission token is signed, event/account-bound, short-lived, and replay-protected.

## 7. Database/indexes

- Relational inventory/order DB per event shard.
- Assigned seat primary `(event_id, seat_id)`.
- GA counter `(event_id, section_id)` plus `hold_item` ownership.
- Unique account/idempotency key.
- Expiry index `(hold_state, expires_at)`.
- Outbox in same transaction as inventory changes.

## 8. Architecture

```mermaid
flowchart LR
    User --> CDN
    User --> Edge[WAF / Bot Defense]
    Edge --> Wait[Waiting Room]
    Wait --> API[Booking API]
    API --> Cache[(Advisory Availability)]
    API --> Inventory[Inventory Service]
    Inventory --> DB[(Inventory DB + Outbox)]
    API --> Order[Order Workflow]
    Order --> Payment[Payment Gateway]
    DB -. events .-> Bus[(Event Bus)]
    Bus --> Ticket[Ticket/Notification]
    Expiry[Expiry Workers] --> Inventory
    Recon[Reconciler] --> Order
```

## 9. Components

- Waiting room meters signed admissions.
- Inventory conditional writes enforce capacity.
- Holds separate fast inventory correctness from slow payment.
- Durable order saga handles payment/confirmation.
- Cache/CDN absorbs read traffic but is not authoritative.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant U as User
    participant W as Waiting Room
    participant I as Inventory
    participant P as Payment
    participant O as Order
    U->>W: Join/admit
    U->>I: Hold seats/quantity
    I-->>U: hold_id + expiry
    U->>O: Create order
    O->>P: Authorize
    O->>I: Confirm held units
    O-->>U: CONFIRMED or PROCESSING
```

## 11. Scaling/partitioning

- Home shard/region per event.
- Partition huge event by section/seat block without overlapping ownership.
- CDN all static data; coalesce availability reads.
- GA can use hard-cap allocation buckets if one counter remains hot.
- Waiting room limits DB attempt rate.

## 12. Cache/queues

- Seat map cache is advisory.
- Event/outbox queue updates cache/ticket/notification.
- Delayed expiry queue plus periodic scanner.
- Queue priorities protect confirmation/payment repair over email.
- Cache loss increases read DB load but cannot oversell.

## 13. Failures

- Two users same seat: one conditional transaction wins.
- Hold expires during payment: `PAYMENT_PENDING` fencing/grace; reconcile/void.
- Payment timeout: unknown state and provider status/webhook.
- Pod dies after hold: idempotency retrieves durable hold.
- Region failover: fence old writer before new region sells.
- Bot flood: edge/waiting room, not inventory DB.

## 14. Consistency/availability

- Inventory is strongly consistent per event/section.
- Read availability is eventual.
- A single event write home is simpler than global active-active.
- During partition, reject minority writes rather than oversell.
- Ticket/email is asynchronous and not order truth.

## 15. Trade-offs

Optimistic update suits individual seats; short row transaction suits seat sets; GA uses atomic count/buckets. Redis locks may reduce work but never replace DB condition. Waiting room improves overload/fairness at extra UX/state complexity.

## Testing/metrics

Thousands race for one seat: exactly one hold. Property `held + sold <= capacity`; expiry/payment boundaries; duplicate APIs/webhooks/events; flash-load skew; DB failover/fencing. Track waiting depth/admission, hold conflict/expiry, order/payment states, inventory invariant, shard lock/CPU, ticket lag, and fraud/bot.

## Follow-ups

**Why not lock during payment?** It is slow/external; use expiring durable hold.  
**Scale GA counter?** Admission first, then non-overlapping allocation buckets.  
**Active-active?** Only with consensus; prefer event home.

## Spoken close

> I protect a strongly consistent inventory boundary with a waiting room. Assigned seats and GA quantities move atomically into expiring holds; payment runs outside inventory locks through a durable idempotent saga. Event sharding, bot control, fenced failover, and invariant-based tests provide scale without overselling.

