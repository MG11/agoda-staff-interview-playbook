# Movie-Seat Booking

> **Source:** [LeetCode — Agoda Software Engineer, Bangkok, December 2021](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) — browser-verified candidate report.

> **Evidence note:** The 2021 Agoda report contains this discussion, but it appeared in a later development-manager round rather than Round 3. It remains useful contention and payment-flow practice.

## What was asked

Explain a movie-seat booking flow from payment to confirmation, including simultaneous claims on the same seat and database locking. The question tests contention and booking correctness.

**Source boundary:** [Audit of this specific 2021 report and round correction](../../14-browser-source-audit.md#19-distributed-key-value-store-and-movie-seat-flow); [original-source index](../../sources.md#round-3). This appeared in the final 15 minutes of a later development-manager round, not Round 3. The full architecture, hold policy, and scale below extend that discussion for practice.

## 1. Clarifying questions

- Reserved seating only?
- Multiplex/screen/show count and peak release traffic?
- Hold duration and maximum seats/order?
- Payment provider callback semantics?
- Cancellation/refund and walk-in box office?

## 2. Functional requirements

- Search cinema/showtime.
- Display seat map.
- Hold a seat set.
- Pay and confirm booking.
- Expire/release hold.
- Query/cancel/refund and issue ticket.
- Sell through the cinema box office (POS), including while offline.

## 3. Nonfunctional requirements

- A seat is confirmed at most once per show.
- Fast seat selection and bounded hold.
- Duplicate requests/payment callbacks safe.
- Durable recovery from payment uncertainty.
- Consistent online and box-office inventory.

## 4. Capacity

Assume 100,000 screens, six shows/day, 200 seats:

```text
120M seat instances/day
1M bookings/day ≈ 12 TPS average
50× release/weekend peak ≈ 600 TPS
```

Content browsing is read-heavy; contention is localized to popular shows.

## 5. Entities/state

```text
cinema, auditorium, seat, show,
show_seat(show_id, seat_id, state, hold_id, hold_expires_at, version),
hold, booking, payment_attempt, ticket
```

```text
AVAILABLE -> HELD -> CONFIRMED
HELD -> AVAILABLE only through fenced release
```

## 6. API

```http
GET  /v1/shows?movie_id=&cinema_id=&date=
GET  /v1/shows/{id}/seats
POST /v1/holds             # Idempotency-Key
POST /v1/bookings          # Idempotency-Key
GET  /v1/bookings/{id}
POST /v1/bookings/{id}/cancellations
```

Hold response includes authoritative expiry; seat-map response includes freshness/version.

## 7. Database/indexes

- Relational DB is a natural fit.
- `show_seat` primary `(show_id, seat_id)`.
- Conditional update or `SELECT ... FOR UPDATE` in sorted seat order.
- Unique booking/idempotency key and payment provider reference.
- Hold index `(state, hold_expires_at)`.
- Transactional outbox for ticket/notification.

## 8. Architecture

```mermaid
flowchart LR
    User --> API[Booking API]
    API --> Catalog[Movie/Show Catalog]
    API --> Cache[(Seat-Map Cache)]
    API --> Inventory[Seat Inventory]
    Inventory --> DB[(Booking DB + Outbox)]
    API --> Payment[Payment Workflow]
    Payment --> PSP[Payment Provider]
    DB -. events .-> Bus[(Event Bus)]
    Bus --> Ticket[Ticket / Notification]
    Expiry[Hold Expiry Worker] --> Inventory
    POS[Box-Office POS] --> Inventory
    Bus --> POS
```

## 9. Components

- Catalog/read model serves search.
- Inventory service is sole seat-state writer for online and box-office channels when we are the seat master (see Box office and POS integration).
- Hold service performs short all-or-none seat transaction.
- Payment workflow uses stable operation identity.
- Expiry/reconciliation repairs abandoned/unknown bookings.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant U as User
    participant I as Inventory
    participant P as Payment
    participant D as DB
    U->>I: Hold seats A1,A2
    I->>D: Conditional update AVAILABLE -> HELD
    D-->>U: hold_id + expiry
    U->>P: Pay for hold
    P-->>U: success, failure, or processing
    P->>D: HELD -> CONFIRMED when valid
    D-->>U: booking/ticket status
```

Lock seats in deterministic order to reduce deadlocks; never keep DB locks open during payment.

## 11. Scaling/partitioning

- Partition by cinema/show; all seats for a show colocated.
- Read replicas/cache for catalog and seat-map reads.
- Hot-show requests can use admission and request coalescing.
- Stateless APIs; DB connection admission.
- Archive completed shows to cheaper storage.

## 12. Cache/queues

- Cache seat map for short TTL and update from outbox, but hold transaction checks DB.
- Delayed queue wakes expiry; scanner is a repair backstop.
- Notification/ticket generation asynchronous.
- Cache outage degrades read latency, never correctness.
- Queue duplicates handled idempotently.

## 13. Failures

- Two users select same seat: one transaction/conditional update wins.
- Multi-seat partial availability: transaction rolls back all.
- Payment timeout after send: booking `PAYMENT_UNKNOWN`; query provider/webhook before releasing or retrying.
- Hold expires while callback arrives: fencing token/version decides; late successful charge triggers confirm-if-reserved policy or automatic refund/manual repair.
- Expiry worker duplicate: conditional state/version makes release safe.
- DB failover: single primary/consensus and writer fencing.

## 14. Consistency/availability

- Strong consistency for show-seat writes.
- Eventual seat-map display is acceptable with conflict response.
- During DB partition reject holds rather than risk duplicate confirmation.
- Payment and inventory are a saga; no distributed transaction with PSP.
- Ticket delivery is eventual after confirmed booking.
- RPO/RTO: show-seat state, holds, bookings, and payments need RPO ≈ 0 (synchronous multi-AZ/quorum replication) and RTO of minutes; seat-map cache and catalog read model are rebuildable (no RPO; RTO = warm-up); box-office sales made offline replay from the POS queue.

## 15. Trade-offs

Pessimistic row locks are easy and correct for a few seats but can wait under contention; optimistic conditional updates fail fast and retry. A Redis lock is optional load optimization, not truth. Longer holds improve checkout UX but reduce sell-through.

## Box office and POS integration

Decide seat authority per cinema:

- **We own seats:** the box-office POS calls our hold/confirm API with `channel=BOX_OFFICE`, so the same conditional transaction protects both channels.
- **Cinema POS owns seats** (a cinema POS such as Vista, named only as an example): our seat map is a projection of POS events, holds/confirms call the POS with stable references, and `UNKNOWN` outcomes are reconciled by reference before any retry.

Offline box-office sales and sync:

- Reserve a per-show box-office allocation; while offline, the POS sells only those seats, queues sales locally, and replays them on reconnect.
- At a cutoff, unsold allocation returns to online sale through a conditional transfer, only after the POS has synced (never while it is offline).
- POS events carry an idempotent `pos_txn_id`; online changes reach the POS from the outbox; per-show snapshots are reconciled periodically.
- Conflict (same seat sold on both channels, e.g., manual override): the first committed sale wins by version; reseat the other customer to an equivalent seat or refund, and alert.
- Migration/rollback: onboard cinemas one at a time behind a flag, start in allocation mode with shadow reconciliation until conflicts reach zero, then switch; rollback returns that cinema to allocation mode.
- Decision rights: Partner management owns each cinema's contract and seat-authority model; Product, with the cinema, owns allocation size, cutoff, and the reseat-or-refund policy; the owning engineering team owns POS-sync SLOs and on-call.

## Testing/metrics

Race thousands of users for one seat, overlapping multi-seat groups, deadlock ordering, expiry/payment boundary, duplicate APIs/webhooks, provider timeout, worker crash, DB failover, offline POS replay, duplicate `pos_txn_id`, and allocation cutoff. Assert no seat has two confirmed bookings. Track seat hold conflict/latency, hold expiry, payment unknown/age, confirmation/refund, cache freshness, lock waits/deadlocks, POS sync lag and channel conflicts, and invariant violations.

## Follow-ups

**DB locking?** Short seat-set transaction only; deterministic lock order.  
**Payment takes minutes?** Durable expiring hold and state machine, never open lock.  
**Both users paid?** Idempotency should prevent it; if external ambiguity produces a second successful charge, keep one booking and refund/reconcile the other.

**Interviewer checkpoint:** After the data model, pause: "Is our inventory the seat master, or does each cinema's POS own seats—and must the box office keep selling offline?"

## Spoken close

> I colocate all seats for a show and enforce `AVAILABLE -> HELD -> CONFIRMED` with one short relational transaction. Payment occurs outside locks through an idempotent recoverable workflow; expiry uses version fencing. Cached seat maps improve reads, but every hold is rechecked against authoritative inventory, so two users cannot confirm the same seat.

