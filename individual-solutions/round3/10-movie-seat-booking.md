# Movie-Seat Booking

> **Source:** [LeetCode — Agoda Software Engineer, Bangkok, December 2021](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) — browser-verified candidate report.

> **Evidence note:** The 2021 Agoda report contains this discussion, but it appeared in a later development-manager round rather than Round 3. It remains useful contention and payment-flow practice.

## What was asked

Explain a movie-seat booking flow from payment to confirmation, including simultaneous claims on the same seat and database locking. The question tests contention and booking correctness.

**Source boundary:** [Audit of this specific 2021 report and round correction](../../14-browser-source-audit.md#19-distributed-key-value-store-and-movie-seat-flow); [original-source index](../../sources.md#round-3). This appeared in the final 15 minutes of a later development-manager round, not Round 3. The full architecture, hold policy, and scale below extend that discussion for practice.

## Beginner guide: one show, one authority for each seat

Imagine Eva and Ken both select A1 for the 19:00 showing at fictional MoonCinema.
Eva wants A1/A2 together; Ken wants A1 only. A box-office employee is also selling
tickets. The visible seat map can be stale, but only one buyer may confirm A1.

**Actors:** moviegoers, booking API, cinema catalog, seat authority, payment provider,
expiry/repair workers, ticket workers, and box-office POS (point-of-sale terminal).
**Simple goal:** temporarily claim a whole seat set, safely complete payment, and
confirm each show-seat at most once across online and box-office channels.

**Scope:** show search, seat selection, short transactional hold, payment, cancellation,
and channel synchronization. Movie licensing, recommendation, and a complete cinema
management platform are excluded. Offline POS support is a practice extension.

**Original versus practice:** the report discusses simultaneous claims, locking,
and payment-to-confirmation in a later development-manager round, **not Round 3**.
No full starting design is disclosed. Our complete HLD, hold/expiry policy, offline
allocation, and capacity estimates extend that narrower discussion for practice.

Read the issues and HLD walkthrough, then seat state/transactions and payment
recovery. Read POS authority before discussing offline selling. The 15-step answer
retains detail; this entry is not a replacement with generic booking terminology.

### Small glossary

| Term | Meaning at MoonCinema |
| --- | --- |
| HLD | High-Level Design: major responsibilities and information paths, not exact servers |
| Show-seat | Seat A1 for one showing, distinct from A1 at another time |
| Hold / confirmation | Temporary exclusive claim / completed booking |
| Row lock / conditional write | Short exclusive DB update access / commit only if expected state still holds |
| All-or-none / deterministic order | Claim the whole group or none / lock seats in the same sorted order |
| PSP / callback | Payment provider / asynchronous outcome notification |
| Idempotency / fencing | Safe repeated operation / rejecting stale hold owners or writers |
| Outbox / projection | Fact saved with booking / derived seat-map or POS view |
| Allocation / POS | Disjoint reserved seats for a channel / box-office terminal |
| Saga / reconciliation | Recoverable inventory/payment steps / matching records and repairing gaps |
| Shard / RPO / RTO | Show/cinema ownership partition / tolerated loss / recovery time |

### Issues explained: the seat and the payment have separate lifetimes

These are design risks, not claims that the original report disclosed every defect.

#### Checking availability separately from claiming it

**Meaning:** another buyer can change the seat between a read and an unconditional write.
**Example:** Eva and Ken both read A1 as available and both insert a booking.
**Impact:** two people receive a promise for one show-seat.
**Fix:** inventory conditionally changes A1 from available to held; A1/A2 are claimed
in one transaction or the entire set rolls back.
**Tradeoff:** Eva can receive a conflict despite a green map. Offer another selection;
locking a cached picture cannot enforce the underlying database invariant.

#### Holding database locks while the customer pays

**Meaning:** an external payment/authentication wait occupies local transaction resources.
**Example:** Eva's card challenge takes minutes while A1/A2 row locks remain open.
**Impact:** other seat operations block, connections exhaust, and deadlocks become
harder to recover. A local rollback still cannot undo a collected external charge.
**Fix:** commit a durable expiring hold in a short, sorted seat transaction; execute
payment outside locks and transition the owned hold with guarded state.
**Tradeoff:** holds and expiry workers are additional state. Their lifetime is a
product decision balancing checkout convenience against locked-up inventory.

#### Letting a late payment callback override a released hold

**Meaning:** old payment work may finish after seat ownership has changed.
**Example:** Eva's hold expires, Ken holds A1, then Eva's successful callback arrives.
**Impact:** unconditional confirmation steals Ken's seat or confirms both customers.
**Fix:** compare hold identity/version and payment state; confirm only if Eva still
owns the reservation. Otherwise refund the known charge or open manual repair.
**Tradeoff:** the customer may need a refund rather than a ticket. Prefer extending
payment-unknown reservations under policy, but never indefinitely or without repair.

#### Allowing offline box office and online sales to share seats

**Meaning:** an offline POS cannot observe new online claims or coordinate writes.
**Example:** the cashier sells A1 offline while Eva's online hold succeeds.
**Impact:** eventual event sync reports a conflict after both customers were promised A1.
**Fix:** identify the seat master per cinema; offline POS sells only a disjoint
preallocated set and returns unused seats only after sync plus conditional transfer.
**Tradeoff:** one channel may have unused inventory while another sells out. That
utilization cost is preferable to claiming synchronization can prevent offline races.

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

### Architecture walkthrough: online requests and box-office updates

This is a **conceptual HLD** for the “we own seats” option, not an actual cinema
deployment. When the POS owns seats, the inventory box becomes an adapter to that
authority as explained below. Solid arrows include calls/access; dotted facts are async.

- **User → Booking API:** validate buyer and intended request identity; status GET
  retrieves durable progress after an interrupted checkout.
- **API → Movie/Show Catalog:** retrieve movies, cinema schedules, and geometry.
  Catalog metadata does not decide whether A1 is sold for a particular show.
- **API → Seat-Map Cache:** serve a fast, versioned approximate map. The DB rechecks
  ownership even when the cache says green.
- **API → Seat Inventory → Booking DB + Outbox:** atomically create whole-group holds
  and guarded confirmation/release under one show-seat authority.
- **API → Payment Workflow → PSP:** persist operation identity, send money commands,
  and resolve callbacks/status outside seat locks. Provider records prove money outcome.
- **DB → Event Bus → Ticket/Notification:** committed confirmed facts issue tickets
  and messages; delivery retries do not rerun payment.
- **Hold Expiry Worker → Inventory:** conditionally release owned eligible holds,
  respecting payment-pending/unknown recovery rather than using time alone.
- **Box-Office POS → Inventory:** online box-office holds/confirmations use the same
  authority. Offline mode consumes only its reserved allocation.
- **Bus → POS:** replay committed online changes to the POS; also refresh derived
  seat-map views. The latter cache-refresh arrow is omitted for clarity.

Payment reconciliation/status queries are part of the workflow's responsibility,
although no separate reconciler is drawn. When the cinema POS is master, its
confirmed seat state is truth and our DB is a projection/workflow record; do not
run both master modes independently for the same show-seat.

#### Numbered happy path

1. Eva chooses a show and reads a map with freshness/version.
2. She requests A1/A2 with a stable hold key.
3. Inventory locks/conditionally checks seats in sorted order and commits both held
   or neither, with hold identity, version, and authoritative expiry.
4. Booking creation binds one booking/payment workflow to that hold.
5. The workflow records payment-pending/recovery ownership before the PSP call.
6. Confirmed payment success permits the still-owned seat set to become confirmed;
   authorization alone must not be confused with collected funds under the chosen policy.
7. Booking confirmation plus outbox commit before ticket/notification delivery.
8. POS and cached seat maps asynchronously reflect the committed state.

#### Expiry, cancellation, and offline updates

1. Unpaid expiry releases only the matching active hold; duplicate expiry is harmless.
2. Payment unknown preserves recovery state and, under policy, extends the owned hold;
   do not issue a new payment or release merely because a response timed out.
3. A late success with lost ownership cannot overwrite Ken's later hold; refund
   or manually repair Eva's known charge instead.
4. Confirmed cancellation follows cinema policy and a durable refund operation;
   an authorized inventory transition decides whether seats return to sale.
5. Offline POS queues uniquely identified sales from its allocation. Reconnect
   deduplicates `pos_txn_id`, reconciles show snapshots, and conditionally transfers
   unsold seats only after the terminal has synchronized.

#### Failure recovery and tradeoffs

Lost hold responses return the saved hold on retry. Multi-seat conflicts roll back
the whole claim; consistent lock ordering reduces but does not eliminate deadlocks,
so retry the entire safe transaction within bounds. PSP timeouts use known operation
identity/reference. Outbox replay deduplicates tickets and POS updates. Fenced DB
failover protects seat authority; cache loss affects latency, not allocation.
One show-local writer simplifies correctness; disjoint offline allocations sacrifice
utilization, while a POS-master adapter adds external latency and unknown-state repair.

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
**Both users paid?** Inventory ownership prevents two valid claims on one seat; idempotency prevents repeat charges for one intended operation, not charges to two different buyers. If a stale or ambiguous operation still collects money without seat ownership, preserve the valid booking and refund/reconcile the other charge.

**Interviewer checkpoint:** After the data model, pause: "Is our inventory the seat master, or does each cinema's POS own seats—and must the box office keep selling offline?"

## Learning resources

Evidence: [2021 original report](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer)
and [round-correction audit](../../14-browser-source-audit.md#19-distributed-key-value-store-and-movie-seat-flow).
These are **technical learning, not evidence of a Round 3 movie-seat assignment**:

- [PostgreSQL explicit locking](https://www.postgresql.org/docs/current/explicit-locking.html): row locks, deadlock handling, and short multi-seat transactions.
- [Saga pattern](https://microservices.io/patterns/data/saga.html): inventory/payment recovery without a shared PSP transaction.
- [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests): payment retry identity and unknown-versus-failed outcomes.
- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): why old hold workers cannot regain authority merely by waking up.

## Spoken close

> I colocate all seats for a show and enforce `AVAILABLE -> HELD -> CONFIRMED` with one short relational transaction. Payment occurs outside locks through an idempotent recoverable workflow; expiry uses version fencing. Cached seat maps improve reads, but every hold is rechecked against authoritative inventory, so two users cannot confirm the same seat.

