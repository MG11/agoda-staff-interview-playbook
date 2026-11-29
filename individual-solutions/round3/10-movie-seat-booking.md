# Movie-Seat Booking

> **Source:** [LeetCode — Agoda Software Engineer, Bangkok, December 2021](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) — browser-verified candidate report.

> **Evidence note:** The 2021 Agoda report contains this discussion, but it appeared in a later development-manager round rather than Round 3. It remains useful contention and payment-flow practice.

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
```

## 9. Components

- Catalog/read model serves search.
- Inventory service is sole seat-state writer for online and box-office channels.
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

## 15. Trade-offs

Pessimistic row locks are easy and correct for a few seats but can wait under contention; optimistic conditional updates fail fast and retry. A Redis lock is optional load optimization, not truth. Longer holds improve checkout UX but reduce sell-through.

## Testing/metrics

Race thousands of users for one seat, overlapping multi-seat groups, deadlock ordering, expiry/payment boundary, duplicate APIs/webhooks, provider timeout, worker crash, and DB failover. Assert no seat has two confirmed bookings. Track seat hold conflict/latency, hold expiry, payment unknown/age, confirmation/refund, cache freshness, lock waits/deadlocks, and invariant violations.

## Follow-ups

**DB locking?** Short seat-set transaction only; deterministic lock order.  
**Payment takes minutes?** Durable expiring hold and state machine, never open lock.  
**Both users paid?** Idempotency should prevent it; if external ambiguity produces a second successful charge, keep one booking and refund/reconcile the other.

## Spoken close

> I colocate all seats for a show and enforce `AVAILABLE -> HELD -> CONFIRMED` with one short relational transaction. Payment occurs outside locks through an idempotent recoverable workflow; expiry uses version fencing. Cached seat maps improve reads, but every hold is rechecked against authoritative inventory, so two users cannot confirm the same seat.

