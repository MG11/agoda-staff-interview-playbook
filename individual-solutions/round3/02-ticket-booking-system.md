# High-Traffic Ticket Booking System

> **Prompt source:** [Hello Interview — Design a Ticket Booking System](https://www.hellointerview.com/community/questions/ticket-booking-system/cm4szwvht003pnqlrkhad2xjd?company=Agoda). **Directly reported Agoda variant:** [LeetCode — Concert booking / flash sale](https://leetcode.com/discuss/interview-experience/7082771).

> **Evidence note (updated December 3, 2026):** Retained from the supplied question bank as preparation for the reported Agoda concert flash-sale design. A December 3, 2026 authenticated browser audit found this question in Hello Interview's Agoda-filtered catalog; its detail timeline visibly lists Agoda Staff reports from late July and late June 2026, so the Agoda association is visible, though the exact round is unspecified. The concert flash-sale variant is also reported in LeetCode post 7082771. These are community reports, not official Agoda confirmation.

## What was asked

Design a Ticketmaster-like booking system supporting seated and general-admission tickets, high traffic, flash sales, limited inventory, and concurrent buyers. Prevent conflicting purchases while handling the demand burst.

**Source boundary:** [Audit of the ticket prompt](../../14-browser-source-audit.md#15-ticket-booking); [audit of the separately reported concert variant](../../14-browser-source-audit.md#12-booking-review-and-concert-flash-sale); [original-source index](../../sources.md#round-3). These are related but distinct sources. Exact traffic counts, hold duration, waiting-room policy, and implementation below are practice assumptions; attribution caveats remain above.

## 1. Clarifying questions

- Assigned seats, general admission, or both?
- Expected launch burst, inventory, hold duration, and purchase limit?
- Fairness/FIFO requirements and bot policy?
- Payment methods/latency and cancellation/refund?
- Multi-region write requirement?

## 2. Functional requirements

- **Purchase limit:** show the per-account, per-event ticket limit on the event page and in the waiting room, before seat selection, and enforce it atomically at hold time (assumption: 4 per account; the organizer sets the real limit).
- Search events by keyword, city, venue, and date; browse event/seat map.
- Enter waiting room and receive admission.
- Hold exact seats, best-available seats, or GA quantity.
- Pay (authorize and capture), confirm, issue ticket, expire/cancel/refund.
- **Total price** (regulatory summary, not legal advice; FTC Rule on Unfair or Deceptive Fees, 16 CFR Part 464, published January 10, 2025, 90 FR 2066; effective May 12, 2025): live-event tickets must display the total price including all mandatory fees, so show that total wherever a ticket price appears, from search to checkout.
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
queue_entry, admission, hold, hold_item, order, payment_attempt, ticket,
account_event_limit(event_id, account_id, held, sold)
```

```text
AVAILABLE -> HELD -> SOLD
              -> AVAILABLE on fenced expiry/release

hold/order: HOLD_ACTIVE -> PAYMENT_PENDING (payment_deadline_at)
            -> CONFIRMED (only after capture) | PAYMENT_FAILED | PAYMENT_UNKNOWN
```

## 6. API

```http
GET  /v1/events?q=&city=&venue=&from=&to=   # event search
POST /v1/events/{event_id}/admissions
GET  /v1/admissions/{id}
GET  /v1/events/{event_id}/availability
POST /v1/holds          # Idempotency-Key; exact seats, BEST_AVAILABLE, or GA quantity
POST /v1/orders         # Idempotency-Key
GET  /v1/orders/{id}
POST /v1/orders/{id}/cancellations
```

Admission token is signed, event/account-bound, short-lived, and replay-protected. A best-available hold sends `section_id`, `quantity`, and `mode: BEST_AVAILABLE` instead of seat IDs; the response lists the exact seats held.

## 7. Database/indexes

- Relational inventory/order DB per event shard.
- Assigned seat primary `(event_id, seat_id)`.
- GA counter `(event_id, section_id)` plus `hold_item` ownership.
- Purchase limit: `account_event_limit` (same event shard) is conditionally incremented in the hold transaction (`WHERE held + sold + :qty <= :limit`) and decremented on release/expiry, so parallel tabs or devices cannot exceed it.
- Unique account/idempotency key; orders `UNIQUE(hold_id)`.
- Expiry index `(hold_state, expires_at)`; payment-deadline index `(hold_state, payment_deadline_at)`.
- Outbox in same transaction as inventory changes.
- Event search uses a separate index projected from catalog events; it never answers availability.

## 8. Architecture

```mermaid
flowchart LR
    User --> CDN
    User --> Search["Event Search (index)"]
    Catalog[(Event Catalog)] -. events .-> Search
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

- Event search: an index (e.g., OpenSearch) projected from catalog events and CDN-cached; advisory, never availability truth.
- Waiting room meters signed admissions at the rate Inventory can absorb:
  - Admission token: signed; bound to `event_id`, `account_id`, admission epoch, expiry, and a nonce; the hold API rejects tokens that are expired, from another account, or replayed.
  - Fairness: users present before the on-sale get a randomized rank from a committed, auditable seed; later arrivals queue FIFO behind them.
  - Queue position = `rank − admitted_up_to` (cursor CDN-cached); ETA = position ÷ admission rate; both shown as approximate, never promised.
  - Bot defense: verified accounts, device signals, risk-based CAPTCHA, velocity limits per account and payment instrument, and the purchase limit.
- Best-available: choose the best contiguous run from a per-section ranked view of available seats (advisory), claim it with the same conditional multi-seat transaction, and on conflict try the next-best run a bounded number of times; split a party only with consent.
- Inventory conditional writes enforce capacity.
- Holds separate fast inventory correctness from slow payment.
- Durable order saga handles payment/confirmation; capture rules are in section 10.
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
    O->>I: Hold -> PAYMENT_PENDING + payment_deadline_at
    O->>P: Authorize, then capture (stable key per attempt)
    alt Captured
        O->>I: Confirm held units -> SOLD
        O-->>U: CONFIRMED
    else Declined or capture failed
        O->>P: Void authorization if one exists
        O->>I: Release hold
        O-->>U: FAILED
    else Unknown
        O->>I: Keep seats held, extend hold
        O-->>U: PROCESSING (PAYMENT_UNKNOWN)
    end
```

- Confirm only after capture succeeds, or use one immediate-sale call; invariant `Σcaptured ≤ authorized`.
- Capture unknown: the seat stays held under `PAYMENT_UNKNOWN` with an extended hold; reconcile by the known provider ID and retry only with the same idempotency key.
- Capture failed (after soft-decline retries): void the authorization and release the seat.
- A scanner on `(hold_state, payment_deadline_at)` resolves overdue `PAYMENT_PENDING` holds by these rules; it never releases a seat whose capture may have succeeded.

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
- Hold expires during payment: `PAYMENT_PENDING` with `payment_deadline_at` fences the expiry scanner; reconcile/void.
- Payment or capture timeout: `PAYMENT_UNKNOWN`, extended hold, provider status/webhook by known provider ID.
- Capture fails after authorization: void the authorization and release the seat.
- Pod dies after hold: idempotency retrieves durable hold.
- Region failover: fence old writer before new region sells.
- Bot flood: edge/waiting room, not inventory DB.

## 14. Consistency/availability

- Inventory is strongly consistent per event/section.
- Read availability is eventual.
- A single event write home is simpler than global active-active.
- During partition, reject minority writes rather than oversell.
- Ticket/email is asynchronous and not order truth.
- RPO/RTO: holds, orders, payments, and sold inventory need RPO ≈ 0 (synchronous multi-AZ/quorum replication) and RTO of minutes, with sales paused during fenced failover; seat-map cache and search index are rebuildable (no RPO; RTO = warm-up/reindex).

## 15. Trade-offs

Optimistic update suits individual seats; short row transaction suits seat sets; GA uses atomic count/buckets. Redis locks may reduce work but never replace DB condition. Waiting room improves overload/fairness at extra UX/state complexity.

## Testing/metrics

Thousands race for one seat: exactly one hold. Property `held + sold <= capacity`; purchase limit across parallel tabs; best-available conflict retry; expiry/payment boundaries; capture failed/unknown after authorization; duplicate APIs/webhooks/events; flash-load skew; DB failover/fencing. Track waiting depth/admission, hold conflict/expiry, order/payment and capture states, `PAYMENT_PENDING` past `payment_deadline_at`, inventory invariant, shard lock/CPU, ticket lag, and fraud/bot.

Migration/rollback: ship the capture flow behind a per-event flag; in-flight orders keep the flow version they started with, so rollback affects only new orders.

Decision rights: Payments owns capture policy and retries (with Product; Finance signs off); Product owns hold duration and, with each organizer, purchase limits; Risk owns bot thresholds; Legal/Compliance owns total-price disclosure text; the owning engineering team owns SLOs and on-call.

## Follow-ups

**Why not lock during payment?** It is slow/external; use expiring durable hold.  
**Scale GA counter?** Admission first, then non-overlapping allocation buckets.  
**Active-active?** Only with consensus; prefer event home.

**Interviewer checkpoint:** After the state model, pause: "Should payment capture happen before confirmation (or as one immediate sale), and are a 10-minute hold and a 4-ticket limit acceptable?"

## Spoken close

> I protect a strongly consistent inventory boundary with a waiting room. Assigned seats and GA quantities move atomically into expiring holds; payment runs outside inventory locks through a durable idempotent saga that confirms only after capture. Event sharding, bot control, fenced failover, and invariant-based tests provide scale without overselling.

