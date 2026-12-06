# Round 3 — Booking, Limited Inventory, and Flash Sales

This file covers:

- High-traffic ticket/concert booking.
- Assigned seats and general-admission inventory.
- Movie-seat booking.
- Flight booking through external suppliers.
- Hotel inventory availability and booking.

The central design question is not the diagram. It is:

> Where is the authoritative inventory, and what atomic operation prevents two customers from receiving the same unit?

## Sources and first-reading map

These are related **but separate** interview families, not one reported system.

| Variant / respective original source | What was asked; evidence boundary | Further depth |
| --- | --- | --- |
| [Ticket booking](https://www.hellointerview.com/community/questions/ticket-booking-system/cm4szwvht003pnqlrkhad2xjd?company=Agoda) | Ticketmaster-like seated/GA inventory, high traffic, flash sales and concurrency; December 3 catalog audit shows Agoda Staff association, exact round unspecified | [Ticket solution](individual-solutions/round3/02-ticket-booking-system.md) |
| [Concert flash sale](https://leetcode.com/discuss/interview-experience/7082771) | Directly reported architecture round: bottlenecks, scale, trade-offs, metrics/telemetry; no numeric traffic or hold duration | [Concert solution](individual-solutions/round3/08-concert-booking-flash-sale.md) |
| [Movie seats](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) | Simultaneous claims, locking, payment-to-confirmation in a **later development-manager round**, not Round 3; 2021 Software Engineer report | [Movie solution](individual-solutions/round3/10-movie-seat-booking.md) |
| [Flight booking](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) | Platform-round contention, payment/failures and aggregator synchronization; no prescribed scale/protocol | [Flight solution](individual-solutions/round2/11-flight-booking-system.md) |
| [Hotel lookup](https://leetcode.com/discuss/interview-experience/6859065) | Senior platform-round internal/external inventory lookup, scale/fault tolerance; its Round 3 was culture fit, no count/refresh interval | [Hotel solution](individual-solutions/round2/14-hotel-inventory-aggregation.md) |

See the [recorded ticket audit](14-browser-source-audit.md#15-ticket-booking)
and [source index](sources.md#round-3). These are community reports, not official
Agoda designs. Waiting room, transaction boundaries, payment ordering, owned hotel
booking extension and **all numeric traffic/SLO/hold-policy examples** are practice
synthesis. The traffic assumptions here differ from the individual concert
exercise; do not combine them into one reported capacity requirement.

| Small glossary | Meaning |
| --- | --- |
| Assigned seat / general admission (GA) | One named unit / a quantity within section capacity |
| Admission / hold | Permission to attempt purchase / durable temporary inventory ownership |
| CAS / row lock | Update only if expected state holds / serialize a short database transaction |
| Authorization / capture / void / refund | Reserve payment capacity / collect / cancel authorization / return collected money |
| Saga / unknown / reconciliation | Durable cross-service steps / unresolved external effect / establish and repair it |
| Outbox / projection | Event saved with local state / derived availability copy |
| Home shard / fencing | One write owner for the inventory group / reject stale owners |

Read Part A's story and HLD walkthrough first. Then choose B, C or D for the
inventory owner in your question; do not apply local seat locks to external stock.

---

# Part A — Concert/ticket booking under flash-sale load

## Beginner story: viewing a seat does not reserve it

Lina and Omar both see B12 available. Lina wants B12/B13 together; Omar wants B12.
Thousands of other fans compete for named seats or standing-section quantities.
Only the authoritative hold transaction can choose a winner.

**Actors:** fans, organizer/Product, bot-defense team, waiting room, inventory
owner, order workflow, PSP, ticket/notification workers and sale operators.
**Scope:** seated/GA tickets, admission, holds, pay/confirm, expiry and delivery.
**Excluded:** artist scheduling, resale, venue-entry hardware and full PSP internals.
The generic ticket variant emphasizes the inventory model; the concert report
also emphasizes operating the burst, bottlenecks, metrics and pause/resume.

| Issue: meaning / example | Impact | Fix and trade-off |
| --- | --- | --- |
| Every fan reaches seat rows at sale opening | Losing contenders exhaust locks/connections | Admission before inventory; fair queue policy and waiting UX are additional work |
| Availability cache says B12 is free | Two clients think they own it | Recheck in atomic hold transaction; occasional conflicts are honest, not oversell |
| Claim B12 then fail B13 outside one transaction | Partial seat set despite all-or-none promise | Stable-order local multi-seat transaction; more contention for groups |
| GA counter has no hold-item ownership | Duplicate expiry returns someone else's quantity | Store exact hold quantities and conditional transitions; extra rows/logic |
| Lock seat while waiting for payment | Slow PSP blocks other buyers/database | Commit durable expiring hold, call PSP outside transaction; expiry/unknown races need policy |
| Payment reply lost, then release seat immediately | Money collected for a seat sold to someone else | Protected payment-pending state and reconciliation; scarce stock may stay held longer |
| Queue/email success determines booking truth | Delayed side effect becomes false purchase failure | Durable order/inventory truth and outbox; ticket delivery may lag confirmation |

## 1. Clarify requirements

Functional:

- Browse events and seat map.
- Join a waiting room for a hot event.
- Select assigned seats or quantity for a general-admission section.
- Hold inventory for a short period.
- Pay and confirm.
- Expire/cancel holds and refund/cancel confirmed orders.
- Display booking status and issue tickets.

Nonfunctional assumptions:

- 2 million users may arrive over 10 minutes.
- Bursts of 50,000–100,000 requests/second at sale opening.
- 50,000 tickets for one event.
- Zero oversell for assigned seats and strict capacity for general admission.
- p95 inventory action under 500 ms after admission.
- 99.99% correctness is not enough if it still permits five oversold seats out of 50,000; express the invariant as zero confirmed units above capacity.

Clarify:

- Is strict arrival order legally/product required, or approximate fairness?
- Can users choose exact seats?
- Hold duration and maximum seats/account.
- Payment methods and authorization latency.
- Are transfers/resale/cancellations in scope?
- Multi-region active-active or one home region per event?

## 2. Capacity

```text
2,000,000 arrivals / 600 seconds ≈ 3,333 arrivals/sec average
launch bursts may exceed 100,000 HTTP requests/sec
only 50,000 tickets can succeed
```

The winning design sheds/queues demand **before** the inventory store.

If every user polls availability every second, the read load is unnecessary. Use cached seat maps plus push/controlled refresh; exact availability is resolved only by the hold transaction.

## 3. State machines

### Seat/inventory

```text
AVAILABLE -> HELD -> SOLD
              |
              +-> AVAILABLE (expiry/cancel/payment failure)
```

### Booking/order

```text
CREATED
  -> HOLD_ACTIVE
  -> PAYMENT_PENDING   (authorize + capture; bounded by payment_deadline_at)
  -> CONFIRMED         (only after capture succeeds)

Terminal/repair states:
  HOLD_EXPIRED
  PAYMENT_FAILED
  CANCELLED
  PAYMENT_UNKNOWN
  CONFIRMATION_FAILED
  REFUND_PENDING
```

Persist these states. Do not infer them from queue position or cache contents.

## 4. APIs

```http
POST /v1/events/{event_id}/admission
GET  /v1/admissions/{admission_id}

GET  /v1/events/{event_id}/availability?section=...

POST /v1/holds
Idempotency-Key: ...
{
  "event_id": "evt_1",
  "seats": ["A-10", "A-11"]
}

GET /v1/holds/{hold_id}

POST /v1/orders
Idempotency-Key: ...
{
  "hold_id": "hold_1",
  "payment_method_token": "pm_tok"
}

GET /v1/orders/{order_id}
POST /v1/orders/{order_id}/cancellations
```

The admission token is signed, short-lived, bound to event/account, and single-use or replay-protected.

`POST /holds` returns either all requested seats held or a conflict; do not silently return a subset unless the API explicitly supports alternatives.

## 5. High-level architecture

```mermaid
flowchart LR
    User --> CDN[CDN / Static Event Data]
    User --> Edge[WAF / Bot Defense / Rate Limit]
    Edge --> Wait[Waiting Room / Admission Control]
    Wait --> API[Booking API]
    API --> AvailCache[(Availability Read Cache)]
    API --> Inventory[Inventory Service]
    Inventory --> InvDB[(Authoritative Inventory DB + Outbox table)]
    API --> Order[Order Workflow]
    Order --> OrderDB[(Order / Ledger DB)]
    Order --> Payment[Payment Gateway]
    Payment --> PSP[External Processor]
    InvDB -. outbox publisher .-> Bus[(Event Bus)]
    Bus --> CacheUpdate[Cache Projector]
    CacheUpdate --> AvailCache
    Bus --> Ticket[Ticket Issuance]
    Bus --> Notify[Notification]
    Expiry[Hold Expiry Workers] --> Inventory
    Reconcile[Payment / Inventory Reconciliation] --> Order
```

### Explain every component and connection

| Diagram path | Meaning / source of truth |
| --- | --- |
| User → CDN | Static event descriptions/maps; cache does not sell seats |
| User → edge → waiting room → Booking API | Authenticate/limit abuse, meter signed admission, then validate hold/order requests; admission is not a reservation |
| API → availability cache | Synchronous advisory reads, possibly behind current inventory |
| API → Inventory → authoritative DB/outbox | Short local transactions own exact seats/GA capacity and hold identity; state/event commit together |
| API → Order workflow → Order/Ledger DB | Persist customer-visible workflow and payment-step identity; not a direct write into inventory's DB |
| Order → payment gateway → external processor | Synchronous bounded calls may authorize/capture; PSP reports external money effects, local attempts track what is known |
| Inventory DB ⇢ bus → cache projector → cache | Asynchronous outbox publication rebuilds availability; bus/cache are not stock authority |
| Bus → ticket issuance / notification | Idempotent side effects on committed facts; ticket issuance must require confirmed/paid order, not any hold event |
| Expiry workers → Inventory | Conditional local release of expired active holds, never a blind cache deletion |
| Reconciliation → Order | Compare workflow, inventory and provider records through owned APIs; resolve missing/unknown steps rather than start another charge |

The bus needs a confirmed-order fact as well as inventory updates. The sequence
diagram below supplies the Order→CONFIRMED+outbox step; the HLD compresses that
order outbox path. Do not issue tickets just because a hold or `SOLD` projection
event arrived before the customer-order transition.

**Happy path:** Lina receives admission, atomically holds both seats, creates an
idempotent order, protects the hold as PAYMENT_PENDING, authorizes/captures, then
confirms only her units. Inventory and order are separate local transactions;
outbox/workflow recovery closes their handoff. Confirmed-order events issue
tickets and notify asynchronously.

**Failure/recovery:** Omar's hold conflicts on B12 and offers alternatives. An API
crash returns Lina's existing hold/order on retry. A lost PSP response leaves
Payment Unknown and protected stock, resolved by the same reference/key. A bus
outage delays cache/ticket/email but durable outbox work catches up. Selling pauses
on an unavailable authoritative shard rather than selling from stale cache.

For the **concert operations variant**, meter admission against measured payment
latency, lock wait and unknown-state backlog, not only HTTP capacity. If those
rise, reduce/pause admissions while preserving admitted orders and durable queue
ranks. Broadcast cached status at controlled intervals rather than every waiting
fan polling inventory. Resume only after repair/capacity checks. Admission improves
fairness and survival but cannot create more seats or guarantee every fan success.

## 6. Admission control and fairness

### Why

The inventory database should process only a bounded number of serious purchase attempts. Millions of losing users must not contend on seat rows.

### Flow

1. Users receive a waiting-room ID before sale.
2. Waiting-room service meters signed admission tokens at a rate the booking path can sustain.
3. Token includes event, account, issuance/expiry, and nonce.
4. Booking API verifies token and per-account limits.
5. Token is consumed/marked to prevent sharing/replay.

Fairness:

- Strict global FIFO is expensive and fragile across regions.
- A common policy is randomized ordering for users present before opening, then approximate FIFO for later arrivals.
- Make the policy explicit and auditable.
- Accessibility/VIP/presale allocations are separate inventory pools, not hidden priority hacks.

Bot controls:

- Account/device risk, CAPTCHA only where needed, velocity limits, payment-instrument limits, and suspicious resale patterns.
- Avoid using IP alone because shared networks create false positives.

## 7. Assigned-seat correctness

Schema:

```text
seat_inventory(
  event_id,
  seat_id,
  section_id,
  status,
  hold_id,
  hold_expires_at,
  version,
  PRIMARY KEY(event_id, seat_id)
)

hold(
  hold_id,
  account_id,
  event_id,
  state,
  expires_at,
  payment_deadline_at,      -- set on HOLD_ACTIVE -> PAYMENT_PENDING
  idempotency_key,
  request_hash,
  version
)
```

### Conditional update

For one seat:

```sql
UPDATE seat_inventory
SET status = 'HELD',
    hold_id = :hold_id,
    hold_expires_at = :expires_at,
    version = version + 1
WHERE event_id = :event_id
  AND seat_id = :seat_id
  AND status = 'AVAILABLE';
```

Success requires exactly one updated row.

Do not directly steal a row merely because `hold_expires_at` is in the past. The old workflow could already be `PAYMENT_PENDING`. Reclaim through the fenced hold-expiry transition below, which verifies the hold state and releases only seats still owned by that hold, then retry the new claim.

For several exact seats:

- Begin a database transaction.
- Lock/read the requested rows in stable seat-ID order to avoid deadlock.
- Verify all are available. If an expired hold is encountered, expire/release that hold through its conditional state transition before retrying.
- Update all to the same hold.
- Insert the hold and outbox event.
- Commit.

Only one of two concurrent transactions can hold the same seat.

### Optimistic conditional writes vs row locks

**Optimistic/CAS**

- Good when collisions are normally low.
- Failed contender retries or asks the user to choose again.
- Simple in databases with conditional update.

**Pessimistic row lock**

- Good for selecting several exact seats atomically.
- Holds the lock only for the short local transaction, never while calling payment.
- Hot seats create contention but admission control bounds it.

**Distributed lock**

- Do not use Redis lock as the sole correctness boundary.
- Lease expiry, pause, and network partition can create split ownership.
- A distributed lock may reduce contention, but the database conditional write remains authoritative.

## 8. General-admission correctness

Simple schema:

```text
section_inventory(
  event_id,
  section_id,
  capacity,
  held,
  sold,
  version,
  CHECK (held >= 0 AND sold >= 0 AND held + sold <= capacity)
)

hold_item(
  hold_id,
  event_id,
  section_id,
  allocation_bucket_id,
  quantity,
  state,
  PRIMARY KEY(hold_id, section_id, allocation_bucket_id),
  CHECK (quantity > 0)
)
```

The CHECK constraints are a last line of defense: any bug that would push `held + sold` past capacity, drive a counter negative, or record a non-positive quantity aborts the transaction instead of silently overselling. Allocation buckets carry the same checks against their sub-capacity.

The counter alone is insufficient because expiry/confirmation must prove which hold owns which quantity. In one local transaction on the event/section shard:

1. Get/create the idempotent hold record.
2. Conditionally increment `section_inventory.held` only when capacity remains.
3. Insert `hold_item` with the exact quantity/bucket ownership.
4. Insert the outbox event.
5. Commit all or none.

The conditional counter update is:

```sql
UPDATE section_inventory
SET held = held + :qty,
    version = version + 1
WHERE event_id = :event_id
  AND section_id = :section_id
  AND capacity - held - sold >= :qty;
```

One hot counter may bottleneck for a huge event. Evolution options:

1. Admission control may already reduce writes enough.
2. Partition a section's sellable inventory into allocation buckets, each with a hard sub-capacity.
3. Route requests to bucket owners/single-writer partitions.
4. Rebalance only unallocated capacity between buckets through an auditable allocator.

Invariant:

```text
sum(bucket held + sold) <= section capacity
```

Do not use eventually consistent cache decrement as the source of truth.

Confirmation atomically transitions the matching `hold_item` and moves its quantity to sold (`held -= qty`, `sold += qty`). Expiry/cancellation releases only active items owned by that hold and decrements `held`; duplicate transitions are rejected by hold/item state and version.

## 9. Hold expiry

Do not rely only on a timer message arriving exactly once.

Use both:

- Delayed/timer queue for efficient expiry.
- Periodic scanner indexed by `(state, expires_at)` as repair.

Expiry transition is idempotent:

1. Lock/conditionally update hold only if still `HOLD_ACTIVE` and expired.
2. Release seats/capacity still owned by that hold.
3. Write outbox event in same transaction.

If payment may be in flight, state and policy matter. Stop new payment before expiry, or atomically move the hold to `PAYMENT_PENDING` with `payment_deadline_at` before starting a permitted payment attempt. This expiry scanner skips `PAYMENT_PENDING`; the payment-deadline scanner in section 10 resolves those holds.

## 10. Payment and confirmation saga

```mermaid
sequenceDiagram
    participant U as User
    participant B as Booking API
    participant I as Inventory
    participant O as Order Store
    participant P as Payment Gateway
    participant X as PSP

    U->>B: POST /holds (idempotency key)
    B->>I: Conditional hold transaction
    I-->>B: hold_id + expires_at
    B-->>U: Hold active
    U->>B: POST /orders
    B->>O: Create durable order/payment step
    B->>I: Hold -> PAYMENT_PENDING + payment_deadline_at
    B->>P: Authorize, then capture (stable key per attempt)
    P->>X: Authorization and capture, or one immediate sale
    X-->>P: Captured / Declined / Capture failed / Unknown
    P-->>B: Durable payment status
    alt Captured
        B->>I: HELD by hold_id -> SOLD
        B->>O: Order -> CONFIRMED + outbox
        B-->>U: Confirmed
    else Declined or capture failed
        B->>P: Void authorization if one exists
        B->>I: Release hold
        B->>O: Order -> PAYMENT_FAILED
        B-->>U: Failed
    else Unknown
        B->>I: Keep seats held, extend hold
        B->>O: Order -> PAYMENT_UNKNOWN
        B-->>U: Processing
    end
```

Preferred flow:

1. Inventory hold is committed.
2. Order/idempotency record is committed.
3. Before any provider call, the hold moves `HOLD_ACTIVE → PAYMENT_PENDING` with `payment_deadline_at`; the plain hold-expiry scanner skips it.
4. Payment authorization uses stable provider idempotency key; capture is a separate attempt with its own stable key, or authorization and capture are one immediate-sale call.
5. Only after capture succeeds, Inventory conditionally changes only that hold's units to `SOLD` and writes an outbox event in its local transaction.
6. The booking workflow idempotently changes the order to `CONFIRMED`; the inventory outbox/reconciler retries this projection if the process dies between the two stores. These are not one cross-service transaction.
7. If the inventory confirmation still loses an expiry race, refund the capture and keep the order in a compensating state until resolved.
8. On decline, release the hold. On capture failure (after soft-decline retries within `payment_deadline_at`), void the authorization, release the hold, and mark the order `PAYMENT_FAILED`.
9. On authorization or capture timeout, mark `PAYMENT_UNKNOWN`: keep the seats held with an extended hold and resolve by the known provider ID (query/webhook/reconcile); any retry reuses the same idempotency key.

Capture lifecycle for tickets:

- Capture policy (Payments with Product; Finance signs off): capture right after authorization, or use an immediate sale, and confirm only after capture succeeds; a ticket purchase completes in minutes, far inside the stored `auth_expires_at`.
- Capture attempts move `CAPTURE_PENDING → CAPTURED | CAPTURE_FAILED | CAPTURE_UNKNOWN` (steps 8–9); invariants `Σcaptured ≤ authorized` and, after refunds, `Σrefunded ≤ Σcaptured`.
- A scanner on `(state, payment_deadline_at)` resolves overdue `PAYMENT_PENDING` holds by the same rules; it never releases a seat whose capture may have succeeded.

If hold expires just as payment succeeds:

- The `PAYMENT_PENDING` transition with `payment_deadline_at` (step 3) is the fence; a short confirmation grace is the weaker alternative.
- Reconciliation either confirms if inventory is still reserved or voids/refunds payment.
- User sees `PROCESSING`, not a false failure/success.

Ticket generation and email are asynchronous and must not decide whether the booking succeeded.

## 11. Idempotency

For each mutating API:

```text
scope: account + operation
key: client Idempotency-Key
stored: canonical request hash + resource ID + status/response
```

- A mutating call without a key returns `400 IDEMPOTENCY_KEY_MISSING`.
- Same key and same request hash replays the stored first outcome.
- Same key with a different request hash returns `422 IDEMPOTENCY_KEY_REUSED`; a retry while the first request is still running returns `409 REQUEST_IN_PROGRESS` with `Retry-After`. These codes align with `draft-ietf-httpapi-idempotency-key-header-09` (IETF Internet-Draft, published November 21, 2026, expires May 25, 2027; a draft, not a standard).
- The key is bound to the canonical request hash before any external payment call.
- Domain conflicts stay separately coded problem+json errors, such as `409 SEAT_UNAVAILABLE` or `409 INVALID_STATE_TRANSITION`; clients branch on `code`, not on status alone.
- Stable downstream payment/supplier keys are derived from the local workflow step, not regenerated on retry.
- Database unique constraints enforce idempotency under races:

```text
orders(
  order_id PRIMARY KEY,
  account_id,
  hold_id,
  state,
  amount_minor,
  currency,
  idempotency_key,
  request_hash,
  provider_payment_id,
  version,
  UNIQUE(hold_id),                     -- one order, so one charge, per hold
  UNIQUE(account_id, idempotency_key)
)
```

## 12. Partitioning and hot events

Partition inventory by `event_id`, then section/seat block for a very large event.

Advantages:

- Event operations colocate.
- Different events scale independently.
- Event can have a home region/shard, avoiding cross-region write races.

Problem:

- One globally popular event is a hot partition.

Mitigations:

- CDN/cache all read-heavy event metadata.
- Waiting room limits write admission.
- Divide inventory by section/seat block with no overlapping ownership.
- Dedicated shard/capacity for the event.
- Pre-scale and load-test using the event's expected launch curve.

Avoid random sharding of seats if a transaction frequently selects adjacent seats across arbitrary shards. Align ownership with selection behavior.

## 13. Multi-region

For strict seat ownership, a single write home per event is the simplest correct design:

- Global edge/waiting room.
- Route admitted writes to event home region.
- Read replicas/caches globally.
- Multi-AZ synchronous durability in home region.
- Regional failover is controlled; use fencing/consensus so only one region can sell an event.

Active-active writes for the same seat require a strongly consistent global database/consensus and add latency/complexity. Recommend only if the SLO justifies it.

RPO/RTO by data class: holds, orders, payments, and sold inventory need RPO ≈ 0 through synchronous multi-AZ/quorum replication and an RTO of minutes (selling pauses during fenced failover); waiting-room order must survive failover (durable ranks or a recorded seed); seat-map and availability caches are rebuildable (no RPO; RTO = warm-up).

## 14. Failure scenarios

| Failure | Correct behavior |
| --- | --- |
| User retries hold/order | Idempotency returns existing resource. |
| Two users select same seat | One conditional transaction succeeds; other receives conflict and alternatives. |
| Booking pod dies after hold commit | Hold exists durably; response retry finds it by idempotency key. |
| Payment times out | State becomes `PAYMENT_UNKNOWN`; status query/webhook/reconciliation resolves it. |
| Capture fails or is unknown after authorization | Failed: void the authorization and release the seat. Unknown: `PAYMENT_UNKNOWN`, extended hold, reconcile by provider ID with the same key. |
| Payment succeeds, confirmation write fails | Outbox/workflow retry confirms or voids/refunds; no blind second charge. |
| Expiry message duplicates | Conditional state transition makes it harmless. |
| Cache shows available but DB says held | Hold request fails; cache is advisory and updates asynchronously. |
| Queue unavailable | Inventory/order transaction still commits with outbox; publisher catches up. Nonessential ticket/email waits. |
| Database shard fails | Stop selling affected event, preserve existing holds/orders, fail over with fencing, then extend/reconcile holds if policy allows. |
| Bot flood | Edge/waiting room absorbs it; booking path sees bounded admitted traffic. |

## 15. Metrics

- Waiting-room depth, estimated wait, admission rate, token replay/failure.
- Hold attempt, conflict, latency, expiry, extension.
- Inventory invariant checks and oversell count.
- Orders by state and age.
- Payment authorization/capture success, decline, failure, and unknown; `PAYMENT_PENDING` holds past `payment_deadline_at`; provider latency; duplicate webhooks.
- Confirmation and ticket issuance lag.
- Cache staleness and DB/cache divergence.
- Per-event/shard CPU, lock wait, conditional-write conflicts.
- Fraud/bot and per-account limit violations.

## 16. Testing

- Concurrency test: thousands of contenders for one seat; exactly one hold.
- Property test: `held + sold <= capacity`; CHECK constraints reject over-capacity, negative counters, and non-positive quantities.
- Multi-seat all-or-none and deadlock tests.
- Expiry/payment race at exact boundaries.
- Capture failed/unknown after authorization, and late provider success after `payment_deadline_at`.
- Duplicate client requests, provider webhooks, and queue events.
- Pod death after every durable step.
- Flash-sale load with realistic skew, not uniform event IDs.
- Waiting-room fairness and token abuse.
- Database failover and event-home fencing.
- Reconciliation from provider and inventory ledgers.

Migration/rollback: schema changes are additive (nullable `payment_deadline_at`); add each CHECK as `NOT VALID`, then `VALIDATE CONSTRAINT` once violating rows are fixed (PostgreSQL syntax); ship confirm-after-capture per event behind a flag with in-flight orders pinned to their flow version, so rollback is a flag flip for new orders.

Decision rights: Payments owns capture policy and retries (with Product; Finance signs off); Product owns hold duration, availability messaging, and, with each organizer, purchase limits; Risk owns bot thresholds; Legal/Compliance owns regulatory text; the owning engineering team owns SLOs, on-call, and on-sale pause/resume.

---

# Part B — Movie-seat booking concise answer

## Beginner story, source and scope

Eva and Ken choose A1 at the same 19:00 show. The
[2021 source](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer)
asks about simultaneous claims, locks and payment-to-confirmation in a later
development-manager round; [audit correction](14-browser-source-audit.md#19-distributed-key-value-store-and-movie-seat-flow).
**Actors:** moviegoers, booking API, show-seat DB, PSP and expiry/recovery workers.
**Scope:** one show's claims/payment/confirmation. **Excluded:** movie licensing
and an assumed concert-size burst. Full holds/scanners/payment policy are synthesis.

The HLD is deliberately smaller: **client → booking API → shared show-seat/booking
DB**, with **API/workflow → PSP** outside database locks, and **DB outbox →
ticket/notification workers** asynchronously. The shared DB owns seat and booking
truth; the PSP owns external money status. A row-lock/CAS claim prevents Eva and
Ken both winning. Holding the lock throughout payment would instead stall every
contender, so a durable hold separates those phases.

Happy path is the numbered flow below. On a crash after its final local commit,
retry finds the confirmed booking/outbox; on a lost payment response, preserve
the hold and reconcile rather than charge/release blindly. If box-office sales
are added, they must use the same authority or explicitly disjoint preallocated
stock; a stale POS cache cannot independently sell A1. That is a practice extension.

Use the same assigned-seat model. Part B assumes seat inventory and bookings share one relational database (one show's seats and bookings on one shard); that is what makes step 5 atomic. Part A's split inventory and order services instead need its outbox/saga.

Flow:

1. Read cached seat map.
2. `POST /holds` performs conditional transactional claim.
3. Return hold expiry.
4. Move the hold to `PAYMENT_PENDING` with `payment_deadline_at`, then authorize and capture with stable idempotency keys (or one immediate-sale call).
5. Only after capture succeeds, change the held seats to `SOLD`, the booking to `CONFIRMED`, and insert the outbox event in the same database transaction.
6. On decline, release. On capture failure, void the authorization and release. On timeout, mark `PAYMENT_UNKNOWN`, keep the seats held with an extended hold, and reconcile by the known provider ID, retrying only with the same idempotency key.

Question: “What happens if two users book the same seat?”

> Both may see stale availability, but availability display is advisory. Their hold transactions contend on the authoritative seat row/version. Exactly one conditional update commits; the loser receives `409 SEAT_UNAVAILABLE`. We never hold a database lock during payment—the winning user has an expiring durable hold.

---

# Part C — Flight booking through an external supplier

## Beginner story, source and scope

Emma selects a fare, the airline creates PNR E11, and the ticketing reply vanishes.
Refreshing must recover E11, not buy another ticket. The respective
[Reddit platform report](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda)
reports contention, payments/failures and synchronization; its
[audit](14-browser-source-audit.md#11-staffsse-flight-booking-and-architecture-comparison)
does not prescribe this protocol.

**Actors:** traveler, Booking API/workflow, supplier connector, airline/aggregator,
PSP and recovery operators. **Scope:** selected-offer purchase.
**Excluded:** full flight discovery and assuming locally owned airline seats.
**PNR** means reservation locator; it may not yet be a ticket. **`ticket_by`**
is the supplier deadline for issuing one. Hold support and deadlines are contract facts.

### HLD and the issue a local lock cannot fix

```text
Traveler -> Booking API -> local booking/attempt DB + outbox
Workflow -> supplier connector -> airline hold/confirmation/ticketing
Workflow -> Payment API -> PSP
Outbox -> synchronization / notification consumers
Recovery workers -> known supplier/PSP references -> local conditional updates
```

API binds request identity and verifies the server offer; DB owns local progress.
Connector owns protocol/auth/error mapping, not airline stock. Supplier owns
reservation/ticket truth. Payment owns financial attempt state; PSP reports the
external effect. Outbox asynchronously synchronizes aggregate views; recovery
scanners resume durable steps/deadlines. Supplier/payment calls are bounded
synchronous operations within an overall resumable asynchronous workflow, never
inside a database transaction.

**Happy path:** reprice, supplier hold if supported, authorize, confirm/ticket,
persist and capture per policy. Unlike Part A's immediate ticket-sale policy,
Part C may confirm supplier fulfillment before capture because supplier contracts
determine the pivot. Track capture failure forward recovery from
[payment orchestration](08-round3-payments-and-orchestration.md#part-b--multi-party-payment-orchestration).
**Failure/recovery:** new price requires consent; sold-out fails before commitment.
An unknown supplier reply queries E11 and does not mint a new purchase reference.
If supplier confirmation fails before capture, void authorization; after capture,
refund when appropriate. Holds buy coordination time but can expire; no-hold
suppliers force an explicit unpaid-reservation versus void/refund trade-off.

Flight inventory is usually owned by an external supplier, so local row locking cannot guarantee the seat. The supplier's reservation/confirmation is authoritative.

## State

```text
CREATED
-> REVALIDATING
-> HOLD_PENDING
-> HOLD_ACTIVE
-> PAYMENT_PENDING
-> CONFIRM_PENDING
-> CONFIRMED

Repair/terminal:
PRICE_CHANGED, SOLD_OUT, PAYMENT_FAILED,
SUPPLIER_UNKNOWN, PAYMENT_UNKNOWN,
CANCEL_PENDING, CANCELLED, REFUND_PENDING
```

## API

```http
POST /v1/bookings
Idempotency-Key: ...
{
  "search_id": "fs_123",
  "offer_id": "off_456",
  "traveler_token": "...",
  "payment_method_token": "..."
}
```

Do not trust client-supplied price. Load the server-side offer snapshot and verify ownership/expiry.

## Preferred flow when supplier supports holds

1. Create durable local booking/idempotency record.
2. Reprice and revalidate offer.
3. Create supplier hold using stable downstream reference.
4. Authorize payment.
5. Confirm/ticket with supplier.
6. Mark local booking confirmed and publish outbox.
7. Capture payment now or later according to policy.

## If supplier has no hold

Trade-off:

- Authorize payment, then book supplier: may need void/refund if sold out.
- Book supplier, then pay: may create unpaid reservation/cancellation cost.

Choose based on supplier contract, cancellation window, and payment behavior. Persist every step and compensation.

## Unknown supplier outcome

If confirmation times out:

- Do not create a new booking reference blindly.
- Mark `SUPPLIER_UNKNOWN`.
- Query supplier by stable client reference/PNR status.
- Process supplier webhook if available.
- Reconcile periodically.
- Tell the user the booking is processing.
- If later confirmed, complete payment/capture as policy allows.
- If absent/failed, release/void/refund.

## Prevent double booking

- Local unique idempotency record.
- Stable supplier client reference.
- Supplier idempotency key where supported.
- Status lookup before retry after ambiguous outcome.
- Traveler/itinerary duplicate-risk detection as an additional warning, not the sole correctness mechanism.

---

# Part D — Hotel inventory availability

This is an additional reported variant and overlaps the supplied hotel-inventory aggregation prompt.

## Beginner story, source and scope

Sofia wants December 10–13: three occupied nights, not four. Internal stock and
external channels may expose the same rooms. The respective
[hotel report](https://leetcode.com/discuss/interview-experience/6859065)
asked for scalable/fault-tolerant internal/external lookup in a **Senior platform
round**, not a Round 3 booking protocol; [audit](14-browser-source-audit.md#14-hotel-inventory-aggregation).

**Actors:** guest, Hotel Search API, internal owner, provider adapters, property/
channel-manager sources and booking/recovery workflow. **Scope:** comparable
lookup plus a clearly labeled owned-inventory booking extension.
**Excluded:** assuming all providers' stock belongs to the platform.
Room type describes the category; rate plan describes price/meal/cancellation
terms; allotment is contracted capacity; stay-date row is one night's owned stock.

### HLD and hotel-specific risks

**Guest → search → internal lookup + provider connectors → normalized offer view**
is the advisory read flow. Normalize property/room/rate/occupancy/fees, preserving
provenance; cache/index updates may be asynchronous. **Selected booking → owner**
is the reservation flow: local property-day DB for owned stock, or provider API
for external stock. **Hold/booking outbox → projections/notifications** and
**reconciliation → known confirmations** run in the background.

| Issue / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Only first-night capacity checked | Guest has no room for another night | Minimum over all nights and all-or-none owned hold; more local rows/locks |
| Refundable breakfast rate merged with room-only nonrefundable | False comparison | Match commercial terms, at the cost of more offers |
| Sum quantities from channels sharing one pool | Invented capacity | Keep source/contract provenance; sum only proven independent allocations |
| Expiry races confirmation | Sold capacity is released | Conditional owning-hold transition with payment protection; explicit scanners/repair |

**Happy path:** compare offers, revalidate exact stay/rate and reserve every night
with the selected owner. **Failure/recovery:** external timeout stays unknown until
provider reference resolution; local failure rolls back every night's change.
Stale search cannot guarantee rooms. Stable property sharding makes all-night
transactions possible, but a very hot property may need dedicated placement.

## 1. Model

Owned inventory:

```text
inventory_day(
  property_id,
  room_type_id,
  stay_date,
  physical_capacity,
  approved_overbooking_buffer,
  sellable_capacity,
  held,
  sold,
  version
)
```

Allotments/contracts may add:

```text
channel/supplier allocation
release date
minimum stay
closed-to-arrival/departure
rate plan restrictions
```

## 2. Availability query

For a stay from check-in inclusive to checkout exclusive:

```text
available quantity =
  minimum over every stay_date of
  (sellable_capacity - held - sold)
```

Search may use a denormalized cache/index. Booking must check every night in the authoritative inventory transaction.

## 3. Atomic reservation

For owned inventory:

1. Lock requested `(property, room_type, date)` rows in ascending date order.
2. Verify capacity and restrictions for every night.
3. Increment `held` for every night.
4. Create one hold and outbox event.
5. Commit all or none.

For long stays, cap range length. All nights required by one reservation must be colocated on a property/property-group shard so the transaction stays local; `stay_date` may be a local table/partition dimension, not an independent distributed shard key.

## 4. External provider inventory

- Provider search result is advisory.
- Revalidate selected room/rate plan.
- Use provider hold/booking idempotency if supported.
- Preserve provider cancellation/meal/occupancy/fee semantics.
- Reconcile local booking state with provider confirmations.

## 5. Aggregating internal and provider inventory

- Keep provenance.
- Deduplicate property and comparable room/rate products.
- Do not sum capacities from sources unless contracts establish they are independent; two channels may expose the same underlying room pool.
- Prefer a sellable-offer model over pretending all providers share one authoritative quantity.

## 6. Overbooking

If allowed, it is an explicit business policy:

```text
sellable_capacity = physical_capacity + approved_overbooking_buffer
```

Version, cap, monitor, and audit it. Do not let eventual consistency accidentally create an unplanned overbooking policy.

---

# Part E — Trade-off summary

### Optimistic conditional update

Best default for one unit or low contention. Simple and scalable; losers retry/select another.

### Row-level transaction

Best for an all-or-none set of exact seats/nights. Keep it short and local.

### Single-writer/event actor

Useful for extremely hot inventory partitions and deterministic ordering. Requires durable log, failover, and careful latency/throughput planning.

### Distributed lock

May reduce duplicate work but should not replace the authoritative conditional write.

### Reservation hold

Separates scarce-inventory correctness from slow payment, but temporarily reduces sellable inventory and requires robust expiry/reconciliation.

### Waiting room

Protects the system and improves fairness under demand far beyond supply. It does not itself reserve inventory.

---

# Part F — Two-minute final summary

> I would put a waiting room in front of a hot sale so the inventory path receives bounded traffic. The source of truth is a partitioned inventory store: assigned seats use a conditional transactional transition from available to an expiring hold; general admission uses an atomic capacity decrement, split into hard-cap allocation buckets only when one counter becomes hot. We never hold a database lock while calling payment. A durable order saga authorizes and captures payment, confirms inventory only after capture, emits through an outbox, and represents unknown provider outcomes for reconciliation. Every mutation is idempotent. Cached seat maps are advisory, event writes have one home region unless we pay for global consensus, and tests prove the capacity invariant under races, retries, expiry, process loss, and failover.

# Part G — Learning resources by booking family

Original sources above establish the respective prompts. These references,
recorded in the index/matching individual solutions, teach **implementation**, not
Agoda's design. Repeated resources have different uses in each family:

| Family | Resource and what to learn |
| --- | --- |
| Ticket / assigned-seat / GA | [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html): short all-or-none claims and stable lock order. [Saga pattern](https://microservices.io/patterns/data/saga.html): inventory/order/payment handoffs. [Stripe holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): capture and authorization expiry are separate from seat-hold expiry. |
| Concert flash-sale operations | [SRE overload handling](https://sre.google/sre-book/handling-overload/): meter demand before scarce resources. [SRE SLO alerting](https://sre.google/workbook/alerting-on-slos/): sale pause/resume signals tied to customer harm. [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html): distinguish admission capacity from lock throughput. |
| Movie seats | [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html): shared show-seat/booking transactions. [Stripe idempotency](https://docs.stripe.com/api/idempotent_requests): recover a lost payment reply without another charge. [Fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): stale expiry/ownership workers cannot reclaim confirmed seats. |
| External flight booking | [Saga pattern](https://microservices.io/patterns/data/saga.html): supplier ticketing can be a pivot. [Stripe holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): payment deadline differs from PNR/ticket deadline. [Stripe Search](https://docs.stripe.com/search): delayed “not found” does not prove no external effect; supplier guarantees remain contract-specific. |
| Hotel owned/provider inventory | [OpenTravel](https://opentravel.org/): hotel availability/rate vocabulary, an optional integration extension. [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html): all-night local holds. [Saga pattern](https://microservices.io/patterns/data/saga.html): provider/payment partial failure and compensation. |

