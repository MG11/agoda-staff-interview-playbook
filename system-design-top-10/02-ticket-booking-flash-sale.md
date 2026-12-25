# 2. Ticket and concert booking flash sale

> **Evidence: first-hand, Staff level, architecture round.**
>
> - **Best match:** [LeetCode 7082771](https://leetcode.com/discuss/interview-experience/7082771/), Staff, Bangkok, interviewed July–August 2025, published 15 August 2025. A 60-minute architecture round on concert booking that behaves like a flash sale. It names scale, trade-offs, bottlenecks, metrics and telemetry. It gives no traffic number and no hold time.
> - **Weaker:** two Staff entries on Hello Interview from June and July 2026, round not stated. See the [evidence ledger](evidence.md#2-ticket-and-concert-booking-flash-sale).
> - **Assumed here:** the crowd size, ticket count, hold time, draw rule, latency targets and every product name.

**Prompt to practice:** Design a system that sells concert tickets, both numbered seats and standing places, when millions of people arrive in the same minute. Never sell a ticket twice.

**The answer in one line:** a waiting room limits how many people may try, and one short database transaction decides who gets each ticket.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | Seats, standing, fairness, hold time |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Crowd, admission speed, time to sell out |
| 5 | 13–16 | 3 min | Core entities | Seat, stock, hold, order |
| 6 | 16–20 | 4 min | APIs | Queue, hold, order |
| 7 | 20–24 | 4 min | Database | One database per event |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | Waiting room; the hold transaction |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with an unknown payment |
| 11 | 42–46 | 4 min | Scaling | Hot event, first bottleneck |
| 12 | 46–50 | 4 min | Caching, events, repeats | Why a repeat is harmless |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 1,900 words to say, or 15 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 19 minutes. That leaves about 26 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** I'd ask four things. Are the tickets numbered seats, standing places, or both? How big are the crowd and the stock in the largest sale? How long may a buyer keep seats while paying? And does "fair" mean first come, first served, or a draw among everyone waiting at the opening? I'll assume both ticket types, five million people for 100,000 tickets, a ten-minute hold, and four tickets per account. I'd also choose a draw, because rewarding the fastest click mostly rewards bots.

**Board:**

- In scope: browse, wait, hold, pay, receive tickets, release.
- Out of scope: resale, price setting, gate scanning.
- Rule that must never break: `held + sold ≤ capacity`.

**Decision:** There are two problems here: too many people, and too few tickets. The waiting room solves the first. The database solves the second.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** I'd keep five. The third one is where most designs go wrong: seeing a free seat on the map is not owning it. A buyer owns a seat only after a successful hold. I'd leave out resale, seat recommendations and changing the ticket price during the sale.

**Board:**

1. Show the event, the seat map and the full price with all fees.
2. Join a waiting room, see an honest estimate, and enter in a fair order.
3. Hold exact seats or a number of standing places. All or nothing.
4. Pay within ten minutes and get a confirmed order with tickets.
5. Return tickets to the sale when a hold expires or a payment fails.

**Decision:** The hold is the moment of ownership. Everything before it is only a hint.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** The first target is absolute. "99.99% correct" would still mean ten people at the door with someone else's seat, so the oversell target is zero. After that, I protect the people we have already let in. Someone who is paying must not suffer because a million others are refreshing the page. Fairness must be checkable afterwards, because a popular sale always ends with complaints.

**Board:**

| Property | Target (assumed) |
|---|---|
| Oversell | 0 confirmed tickets above capacity |
| Hold | p95 ≤ 500 ms for admitted buyers |
| Waiting room | Stays up when the crowd is far bigger than planned; status refreshes every 5 s |
| Fairness | The order follows a published rule and can be checked later |
| Availability | 99.95% for admitted buyers during the sale |
| Durability | No committed hold, order or payment lost when a zone fails |

**Decision:** Correct first, then fast for the people inside, then informative for the people waiting.

## 4. Capacity [08–13 min | 5 min]

**Say:** An ordinary day is easy. The sale is what sizes the system. Five million people in sixty seconds is about 83,000 arrivals a second, and at two tickets per order only 1% of them can win. So the first job is to protect the database, and the second is to tell the other 99% quickly.

I'd load-test one database at 2,000 hold attempts a second. A buyer tries about four times, because popular seats are taken while they click. So we can let in 500 people a second. If 60% of them buy, that's 300 orders a second, and the stock is gone in under three minutes. Letting in all five million would take almost three hours, so the page has to change its message within minutes, not at the end of the queue.

**Board:** 5M people in 60 s, 100,000 tickets, 2 per order, a 2 MB page, 4 hold attempts per buyer, 60% of admitted people buy. 100 B per person in the queue store. Ordinary day: 2M visitors × 10 reads, 100,000 orders of 2 KB.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Ordinary day | reads: 20M ÷ 86,400; orders: 100,000 ÷ 86,400 | 231/s; 1.2/s | The average tells us nothing |
| Peak arrivals | 5M ÷ 60 s | 83,000/s | A queue before everything |
| Joins saved | 5M ÷ 60 s; 5M × 100 B | 83,000 writes/s; 0.5 GB | A key-value store, split by account |
| People who can win | 50,000 orders ÷ 5M | 1% | Tell the rest early |
| Page download | 83,000/s × 2 MB | 167 GB/s (1.3 Tbit/s) | CDN only |
| Queue status checks | 5M ÷ 5 s, 0.5 KB each | 1M/s; 500 MB/s (4 Gbit/s) | One shared file on the CDN |
| Admission speed | 2,000 holds/s ÷ 4 tries | 500 people/s | Speed of the waiting room |
| Time to sell out | 50,000 ÷ (500/s × 60%) | 167 s | Fast status changes |
| Storage | 100,000 × 2 KB × 365 | 73 GB a year; 219 GB with 3 copies | Size is not the problem |

**Decision:** Admission speed is set by the database and the payment provider, never by the size of the crowd.

## 5. Core entities [13–16 min | 3 min]

**Say:** Two kinds of stock need two models. A numbered seat is one row with a state. Standing places have no identity, so they're a counter with a limit. Both are taken by a hold, and a hold becomes an order. The payment attempt is separate, because one order may need a second try with another card. The hold has a state called PAYING, and it matters: once money may be moving, time alone can't release the seats.

**Board:**

| Entity | Key | States or numbers |
|---|---|---|
| Seat | `event_id, seat_id` | `AVAILABLE → HELD → SOLD`, or back to `AVAILABLE` |
| Section stock | `event_id, section_id, bucket` | `capacity`, `held`, `sold` |
| Account limit | `event_id, account_id` | `held`, `sold`; at most 4 together |
| Hold | `hold_id` | `ACTIVE → PAYING → CONFIRMED` or `RELEASED` |
| Order, payment attempt | `order_id`, `attempt_id` | One order per hold; one open attempt per order; one provider key per attempt |

**Decision:** `ACTIVE` ends by time. `PAYING` ends only with a definite payment result.

## 6. APIs [16–20 min | 4 min]

**Say:** Joining returns a place. For everyone in the draw, that's a number between 0 and 1. The cursor is one small public file that says how far the queue has moved. The browser compares the two by itself, so a million checks a second never reach us. The hold call needs a pass and an idempotency key. It returns every seat or none, and on a conflict it suggests neighbors. The client never sends a price.

**Board:**

```http
POST /v1/events/e_9/queue-entries
200 {"place":0.0082,"place_token":"<signed: event, account, place>"}

GET  /v1/events/e_9/cursor                        (CDN, at most 3 s old)
200 {"cursor":0.0083,"state":"SELLING","crowd":5000000}
GET  /v1/events/e_9/seat-map                      (CDN, at most 3 s old)
200  one small file: 2 bits per seat, 25 KB for 100,000 seats

POST /v1/holds        Pass: <signed, 10 min>      Idempotency-Key: 51ab
{"event_id":"e_9","seats":["B12","B13"]}
     or {"event_id":"e_9","section":"F","quantity":2}
201 {"hold_id":"h_7","expires_at":"2027-01-09T10:10:00Z",
     "total_minor":780000,"currency":"THB"}
409 {"code":"SEATS_TAKEN","suggestions":[["B14","B15"],["C12","C13"]]}

POST /v1/orders       Idempotency-Key: 90cd
{"hold_id":"h_7","payment_token":"tok_1"}
202 {"order_id":"o_3","status":"PAYING"}          then GET /v1/orders/o_3
```

`state` is `SELLING`, `PAUSED` (every ticket is in someone's basket; some may return) or `SOLD_OUT`.

**Decision:** Reading the queue costs us nothing. Only people with a pass can touch the booking path.

## 7. Database [20–24 min | 4 min]

**Say:** I'd use PostgreSQL, because the whole problem is a transaction with conditions. The partition key is the event. Seats, account limits, holds and orders for one event live in one database, so taking a seat and confirming an order are both local transactions. I keep the counter's limit as a database constraint too. If our code has a bug, the transaction fails instead of selling ticket 100,001.

**Board:**

```sql
seat(event_id, seat_id, section_id, state, hold_id,      PRIMARY KEY (event_id, seat_id))
section_stock(event_id, section_id, bucket, capacity, held, sold,
              PRIMARY KEY (event_id, section_id, bucket),
              CHECK (held >= 0 AND sold >= 0 AND held + sold <= capacity))
account_limit(event_id, account_id, held, sold,          PRIMARY KEY (event_id, account_id))
hold(hold_id PK, event_id, account_id, state, expires_at, idem_key,
     UNIQUE (event_id, account_id, idem_key))            -- index (state, expires_at)
orders(order_id PK, hold_id UNIQUE, state, total_minor, currency)
payment_attempt(attempt_id PK, order_id, provider_key UNIQUE, state,
     UNIQUE (order_id) WHERE state <> 'FAILED')          -- never two attempts that can take money
outbox(id PK, event_id, type, payload, published_at)
```

`hold_item` records what each hold owns: seat IDs, or a bucket and a quantity. The waiting room uses its own key-value store, with one small row per account.

**Decision:** One event, one database. A key-value store could scale further, but it would make "two seats or none" harder for no gain at 2,000 holds a second.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw two paths. The first is for the crowd. Fans load the page, the seat map and the cursor from the CDN. The bot filter checks the sign-in and blocks obvious automation. The waiting room gives each account its place and, when the cursor passes it, a signed pass.

The second path is only for people with a pass. The Booking API runs the hold as one short transaction in the event database. To pay, it calls our payment service, which talks to the card provider. We never hold a database lock during that call.

A sale controller connects the two paths. Every second, it asks the Booking API which seats are free and how fast the booking path is. Then it publishes two small files to the CDN: the seat map and the new cursor.

Timer workers do two jobs: they release holds that ran out of time, and they settle payments that never answered. When an order is confirmed, an outbox row goes to the events topic, and a worker creates one ticket per seat and sends it. A slow email never changes whether the order is confirmed.

**Board:** diagram 1.

![Ticket sale architecture: crowd path, buying path and timer workers](diagrams/02-architecture.png)

[Editable SVG](diagrams/02-architecture.svg)

**Decision:** The event database is the only thing that can give away a ticket. The queue, the seat map and the cache can all be wrong without selling anything twice.

## 9. Deep dives [31–37 min | 6 min]

### A. The waiting room (3 min)

**Say:** Everyone signs in first. For people waiting before the opening, the place is a keyed hash of the event ID and the account ID, turned into a number between 0 and 1. The key is a secret seed. We publish the seed's fingerprint before the sale and the seed itself afterwards, so anyone can check that their place was fair. Joining twice gives the same place, and so does losing a server. I store only one small row per account: "joined before the opening". People who come later get a number above 1, in arrival order, so they're behind the whole draw.

The cursor is also a number. If your place is below it, you may enter. The controller moves it forward by about 500 people a second. It slows down when database or payment latency rises, and it stops when no ticket is free. Then the page says "all tickets are in baskets, some may come back". It says "sold out" only when every ticket is really sold.

**Board:** `place = HMAC(seed, event_id + account_id) → 0…1`; enter when `place ≤ cursor`; 0.0082 × 5M ≈ 41,000 people ahead.

### B. The hold transaction (3 min)

**Say:** The transaction does three things, in this order: save the hold with the buyer's key, check the account's limit, and take the seats. The key comes first for a reason. If our reply gets lost, the browser sends the same request again. Then the key exists already, and I return the first hold. If I looked at the seats first, the buyer would meet her own hold and hear "just taken". I lock the seat rows in seat order with NOWAIT. If someone else is taking one of them right now, the request fails at once and we suggest neighbors, instead of waiting behind a lock. Standing places are one conditional update on a counter. A single counter row becomes hot, because each transaction keeps it locked for about two milliseconds, so it allows about 500 a second. I split it into 16 buckets with fixed shares. The shares add up to the real capacity, so no bucket can oversell. Releasing or confirming a hold is a transaction of the same kind: the seats, the hold and the account's counter always change together. And each one starts with a conditional update of the hold. Paying needs an active hold with time left. The timer needs one without. So they can't both win.

**Board:**

```sql
BEGIN;
INSERT INTO hold (hold_id, event_id, account_id, state, expires_at, idem_key)
VALUES (:h, :e, :a, 'ACTIVE', now() + interval '10 minutes', :key)
ON CONFLICT (event_id, account_id, idem_key) DO NOTHING;    -- 0 rows: a repeat, return that hold
INSERT INTO account_limit (event_id, account_id, held, sold)
VALUES (:e, :a, 0, 0) ON CONFLICT DO NOTHING;               -- first time: create the row
UPDATE account_limit SET held = held + 2                    -- must change 1 row
 WHERE event_id = :e AND account_id = :a AND held + sold + 2 <= 4;
-- numbered seats:
SELECT seat_id FROM seat                                    -- must return 2 rows
 WHERE event_id = :e AND seat_id IN ('B12','B13') AND state = 'AVAILABLE'
 ORDER BY seat_id FOR UPDATE NOWAIT;
UPDATE seat SET state = 'HELD', hold_id = :h
 WHERE event_id = :e AND seat_id IN ('B12','B13');
-- or standing places:
UPDATE section_stock SET held = held + 2                    -- 0 rows: try the next bucket
 WHERE event_id = :e AND section_id = 'F' AND bucket = :b
   AND held + sold + 2 <= capacity;
INSERT INTO hold_item ...;
COMMIT;                                       -- any other wrong count: ROLLBACK, also the hold

-- later, every change starts with one UPDATE of the hold; 0 rows: somebody was faster, stop
--   pay       ACTIVE -> PAYING      only if expires_at > now()
--   timer     ACTIVE -> RELEASED    only if expires_at <= now()
--   result    PAYING -> CONFIRMED;  after a definite "no": ACTIVE again, or RELEASED
```

**Decision:** The queue decides who may try. The conditional update decides who wins. Neither trusts the other.

## 10. Critical flow [37–42 min | 5 min]

**Say:** I'll follow one buyer. She joins, watches the cursor, and gets a pass when her turn comes. She holds B12 and B13 until ten past ten. She pays. Before we call the provider, the hold moves from ACTIVE to PAYING, and we save the key for this payment attempt. The charge also carries the event, the seats and the account. I'll need that if we ever lose a region. The provider says captured. One transaction marks the seats sold and the order confirmed.

Now the failure. The charge times out, so nobody knows whether she paid. We tell her we're checking. Ten past ten arrives, but the state is PAYING, so the seats stay held. A timer worker settles it. It asks the provider to cancel the payment. If the cancel succeeds, that payment can never charge her later, and we release the seats. If the provider says it was already captured, we confirm the order. While money may be moving, we never release a seat just because time passed.

**Board:** diagram 2.

![Ticket purchase sequence with an unknown payment result](diagrams/02-sequence.png)

[Editable SVG](diagrams/02-sequence.svg)

**Decision:** To release seats, I need proof that the money can't move later. A timeout is not proof.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** The event is the unit of scale. Small events share a database. A big one gets its own database for the sale, so it can't slow down anyone else's booking. Page views, the map and the cursor come from the CDN and scale without us.

The first bottleneck is locks in the event's database, and the waiting room is set to stay below that. The second is the payment provider. At 300 charges a second, I'd agree the limit with them before the sale, not during it.

I would not trust autoscaling here. Most of the crowd arrives within a minute, and new servers take longer than that. So we scale up beforehand, warm the CDN, open the connection pools and rehearse with fake load. If one database really can't keep up, I'd split the event by section, because a buyer normally takes seats in one section.

**Decision:** Scale before the sale, isolate the big event, and split by section only when a load test says so.

## 12. Caching, events and repeats [46–50 min | 4 min]

**Say:** The sale controller rebuilds the seat map every second, and the CDN keeps it for up to two seconds, so it can be three seconds old. It's a hint, and the hold is the truth. When the map is wrong, the buyer sees "just taken" and gets a suggestion. The cursor travels the same way.

Events leave through the outbox, so an order can't be confirmed without its ticket message eventually being sent. Delivery is at least once. If a ticket message keeps failing, it goes to a dead-letter queue with an owner and an alert, because someone has paid for that ticket.

**Board:**

| Repeat | What makes it harmless |
|---|---|
| Joining twice or on two devices | The place is computed from the account, so it's the same place |
| Sending the hold twice | The key is saved before the seats are checked, so the second call finds the first hold |
| Clicking pay twice | One order per hold, and one open payment attempt per order |
| Sending the charge again | The provider runs one attempt key only once |
| Receiving the event twice | Ticket ID = order + seat, or order + 1, 2, 3 for standing places; the second insert does nothing |

**Decision:** Each repeat is stopped by a stored key, not by hoping that the client behaves.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** The table covers what breaks. The signals matter just as much, because a sale lasts minutes. I'd put five numbers on one screen. People waiting and people admitted per second. Hold success and conflict rate. The p95 time of a hold. Payments with an unknown result, and the age of the oldest. And a check every few seconds that held plus sold never passes capacity.

Each number has a limit and an action. If the p95 hold time passes one second, the controller halves the cursor speed by itself. If the capacity check ever fails, we pause the sale and wake someone up. The Booking API checks this pause itself, because thousands of people already have a pass.

**Board:**

| Failure | What we do |
|---|---|
| The database primary fails | The standby takes over in 1–2 minutes. The sale and the timer stay paused until all active holds are extended by the length of the pause |
| The card provider is slow or down | Pause: no new holds, no new charges. Active holds are extended, `PAYING` holds stay |
| Waiting-room servers die | Others compute the same places from the same seed |
| The events topic is down | Orders still confirm; tickets are sent later from the outbox |

**Decision:** When in doubt, slow the queue. People can wait longer, but a wrong sale can't be undone quietly.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** For tickets, I choose consistency. If the event database can't confirm a write, we stop selling. A two-minute pause is annoying; two people with the same seat is a refund and a bad story in the news. Each event has one home region. I wouldn't let two regions sell the same seats, because then every sale would need an agreement across an ocean. If we lose that region, the last seconds of orders are missing in the copy. But every charge at the provider names the event, the seats and the account. So we write these orders again first, and then we sell what's left.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Seats, holds, orders | Synchronous standby in a second zone | 0 for a zone loss | 1–2 min, sale paused |
| Places in the queue | Recomputed; who joined when is kept in 3 copies | 0 | Seconds |
| Seat map and cursor | Rebuilt from the database | Not needed | Seconds |
| A whole region | Asynchronous copy in another region | Seconds of holds; paid orders are written again from the provider's list | 30–60 min, when no payment of that time is open any more |

**Decision:** Stop rather than sell twice. After a region loss, write the missing orders from the provider's payments before selling again.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** A sale has too many people and too few tickets, so I solve the two separately. The waiting room gives each account a fair place and lets in only as many people as the database and the payment provider can serve. Inside, one short transaction checks the limit and takes all the seats or none. Payment happens outside that transaction, and a hold that is being paid can't expire.

My three main decisions are one database per event, a cursor on the CDN, and releasing seats only with proof that no money can move. The bottleneck is row locks in one database. I handle it by controlling admission first and splitting by section later.

The main trade-off is that people wait in a queue. For an ordinary concert I'd switch the waiting room off, because the hold transaction is enough by itself.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to go deeper on fairness and bots, or on the payment edge cases?"

**Decision:** Close with the rule: held plus sold never passes capacity.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: two buyers want the same seat

**If asked:** "Two people click B12 at the same millisecond. Show me exactly what happens."

**Answer to speak:** Both see B12 as free, because the map is only a hint. Both send a hold, and the database decides. The first transaction locks the row for B12. The second asks for the same row with NOWAIT, gets an error immediately, and returns "just taken" with two suggestions. If the second one arrives a moment later, after the first has committed, it finds no row in the AVAILABLE state and gets the same answer. If someone wanted B12 and B13 but only B13 was free, the transaction rolls back and they get neither. So one buyer wins, the other knows within milliseconds, and nobody waits behind a lock.

**Deeper explanation:** Lina wants B12 and B13. Omar wants B12.

| Time | Lina | Omar |
|---|---|---|
| 0 ms | Locks B12 and B13, in that order | |
| 1 ms | Sets both to `HELD` | `FOR UPDATE NOWAIT` on B12 fails: lock not available |
| 2 ms | Commits | Gets `409 SEATS_TAKEN` with B14 and B15 |
| 60 ms | Has a hold until 10:10 | Tries B12 again: zero rows are `AVAILABLE`, so `409` |

Locking in seat order prevents a deadlock when two groups overlap. `READ COMMITTED` isolation is enough, because every row the decision depends on is locked or changed with a condition.

**Trade-off and limits:** `NOWAIT` gives fast failures but more of them. With plain waiting, some buyers would succeed after a short delay when the first transaction rolls back. During a flash sale, I prefer the fast answer.

**Likely cross-question:** "Why not a Redis lock on the seat?" A lock expires on a timer. If the owner pauses for longer than the timer, two buyers both think they own the seat. I'd still need the database condition to be safe, so the Redis lock adds work without adding safety.

### Follow-up 2: the hold ends while the payment is unknown

**If asked:** "The payment timed out and the hold has just expired. Do you release the seats?"

**Answer to speak:** No. A timeout means I don't know, and "I don't know" isn't "not paid". When payment starts, the hold moves to PAYING, and the expiry job ignores that state. A worker then settles the payment. First it looks up the attempt by our own reference. If it was captured, I confirm the order. If it wasn't, I ask the provider to cancel it. Only a successful cancel proves that the money can't move later, and then I release the seats. If the provider says it's still processing, I keep the seats and wait. This blocks a few seats for a few minutes, which is far cheaper than selling a seat that someone has paid for.

**Deeper explanation:**

| Provider's answer | Action |
|---|---|
| Captured | Seats `SOLD`, order `CONFIRMED` |
| Declined | Hold back to `ACTIVE` if time is left, so the buyer can try another card; otherwise release |
| Not found | Not proof: the request may still be on its way. Keep the seats and check again until the provider's longest processing time has passed |
| Cancel accepted | Release the seats |
| Still processing | Keep the seats, wait for the provider's webhook, alert after 15 minutes |

The cost is small. If 0.2% of 50,000 orders are unknown, that's 100 orders, or about 200 of 100,000 tickets, held a little longer.

**Trade-off and limits:** This needs a provider that supports cancelling and looking up by our reference. If it doesn't, and we got no answer at all, I'd resend with the same idempotency key. The provider then returns its first result, or runs the charge once. After a `5xx` that doesn't help, because the provider may only repeat the stored error. Then I'd wait for its webhook and keep the seats longer.

**Likely cross-question:** "What if a captured payment has no seats anyway?" The rules should prevent it, but I'd still check. Every few minutes, a job looks for captured payments without a confirmed order. If the hold is still `PAYING`, it confirms the order in the normal way. Only if the hold was released, it refunds the money and raises an alert, because then there's a bug. After a region loss, this job stays off until the missing orders are written again.

### Follow-up 3: fairness and bots

**If asked:** "How do you keep the queue fair and stop bots from taking everything?"

**Answer to speak:** I make speed worthless and accounts expensive. Everyone who joins before the opening gets a random place, so clicking faster gains nothing. The place comes from the account, so ten tabs give the same place. That moves the problem to people with many accounts. So an account needs a verified phone number, and we limit tickets per account and per payment card. Suspicious sign-ins get an extra check when they join, not at the moment of payment. After the sale we publish the seed, so anyone can check the draw. I can't stop every bot, but I can make each extra ticket cost real money and effort.

**Deeper explanation:**

- **Commit, then reveal.** Before the sale, publish `SHA-256(seed)`. After it, publish `seed`. Changing the order in between would break the fingerprint.
- **Early and late.** One row per account says whether she joined before the opening. So a second device gets the same place, also after the opening. A late place is `1 + arrival number ÷ 5M`, so the cursor passes late people at the same speed.
- **The card limit.** The card provider gives every card number a fixed fingerprint. When a payment starts, the transaction that sets `PAYING` also adds the tickets to a row for this event and card, with the same limit of four.
- **The pass.** Signed; includes event, account, expiry and a one-time number. A copied pass fails, because the account in the pass must match the signed-in account.
- **Measure it.** Report tickets per card, per address and per device after each sale. A strange cluster is reviewed before tickets are sent.

**Trade-off and limits:** A draw feels unfair to someone who waited two hours. That's a product decision, so I'd explain both options: first come, first served rewards patience and bots; a draw rewards nobody in particular.

**Likely cross-question:** "Could an employee cheat?" The seed is the weak point. Create it in a key-management service, log every read, and publish the fingerprint early. After that, any change is visible.

### Follow-up 4: standing places on one counter

**If asked:** "A standing area has 20,000 places. Isn't that counter row a hot spot?"

**Answer to speak:** Yes, if it's one row. Every hold locks it, and the lock lasts until the transaction commits, about two milliseconds. That gives around 500 holds a second, and we planned for 2,000. So I split the section into 16 buckets of 1,250 places. A hash of the account picks the first bucket, and a full bucket sends the buyer to the next one. Because the shares add up to exactly 20,000, no bucket can oversell, and I don't need any agreement between buckets. The awkward part is the end of the sale, when four places may be spread over three buckets. Then one transaction takes them from several buckets in order.

**Deeper explanation:** Put the counter update last in the transaction, just before the commit. The lock is then held for the shortest time.

| Design | Holds per second | Note |
|---|---|---|
| One row, 2 ms lock | About 500 | Simple; right for normal events |
| 16 buckets | Up to about 8,000 in theory | Limited to 2,000 by admission anyway |
| Redis counter | Much higher | Must still be written to the database, so there are two truths |

Expiry must return places to the bucket they came from. That's why `hold_item` stores the bucket number.

**Trade-off and limits:** Showing "places left" now means adding 16 rows. The page uses a value that is up to three seconds old, which is fine for display.

**Likely cross-question:** "Why not move unused places between buckets?" You can, inside one transaction that lowers one capacity and raises another. I'd add it only if the end of the sale is slow in practice.

### Follow-up 5: what to watch, and when to pause

**If asked:** "You're on call for this sale. What's on your screen, and when do you stop it?"

**Answer to speak:** I'd watch five numbers: people waiting and admitted each second, hold conflicts, p95 hold time, unknown payments with their oldest age, and the capacity check. Most problems need less admission, not a stop, so the controller slows down by itself first. I'd pause the whole sale in three cases: the capacity check fails, payments stop returning definite results, or the database is failing over. A pause is one switch that the Booking API checks: no new passes, holds or charges. It's safe, because people keep their places, holds are extended, and a payment that has started is still settled. One person owns that button, and we practice using it before the sale.

**Deeper explanation:**

| Signal | Normal | Action |
|---|---|---|
| p95 hold time | < 300 ms | > 1 s for 10 s: halve the cursor speed |
| Hold conflicts | 40–70% near the end | > 90%: the map is stale, or tickets are nearly gone; refresh the map faster |
| Unknown payments | < 0.5% | > 3% for 1 min: stop the cursor, call the provider |
| Oldest unknown payment | < 2 min | > 15 min: a person looks at it |
| `held + sold ≤ capacity` | Always | Once false: pause the sale and page the team |

One trace ID follows a buyer from the queue to the ticket. When someone says "I paid and got nothing", support can find the exact step.

**Trade-off and limits:** Automatic slowing can overreact to one slow second, so each rule needs a time window and the queue speeds up again gradually. The thresholds are starting points until a rehearsal gives real ones.

**Likely cross-question:** "How do you test this before the day?" A full rehearsal with synthetic buyers: far more arrivals than tickets, a provider that times out for 5% of charges, and one planned database failover. It passes only if exactly 100,000 tickets are sold.

### Follow-up 6: ten times the crowd, and ten concerts at once

**If asked:** "Ten concerts go on sale together, with fifty million people. What breaks first?"

**Answer to speak:** The payment provider breaks first. The crowd side scales well: pages and the cursor are on the CDN, and a place is calculated, with one small row per account, so I just add servers. Each concert has its own database, so ten concerts are ten separate systems. But they all share one payment provider. Ten times 300 charges a second is 3,000, and a single provider account may not allow that. So I'd spread the openings over an hour, agree a higher limit, and add a second provider for new attempts. I'd also give each concert its own share of the payment capacity, so one can't starve the others.

**Deeper explanation:**

| Part | One concert | Ten concerts | Change |
|---|---|---|---|
| Arrivals | 83,000/s | 833,000/s | More CDN, waiting-room servers and queue-store nodes |
| Holds | 2,000/s | 20,000/s in total | One database each; still 2,000/s per database |
| Charges | 300/s | 3,000/s | Staggered openings, second provider, a share per concert |
| Tickets to send | 100,000 | 1,000,000 | The topic absorbs it; delivery takes longer |

A second provider is used only for **new** attempts. An attempt with an unknown result stays with its first provider until it is settled.

**Trade-off and limits:** Staggered openings need the organizers to agree, so that's a business conversation before it's a technical one.

**Likely cross-question:** "Could two regions sell the same concert to be closer to fans?" I'd give each region its own fixed share, for example 60,000 and 40,000 tickets, and move unsold tickets with an explicit transfer. Selling the same seat from both regions would need a cross-region agreement on every hold.

## Sources and provenance

- **Prompt evidence:** the reports linked at the top, read on 23 December 2026 in an authorized browser session. Details and limits are in the [evidence ledger](evidence.md#2-ticket-and-concert-booking-flash-sale).
- **Already in this playbook:** [the longer booking chapter](../07-round3-booking-and-flash-sales.md), [the ticket walkthrough](../individual-solutions/round3/02-ticket-booking-system.md) and [the concert walkthrough](../individual-solutions/round3/08-concert-booking-flash-sale.md). This answer keeps the concert page's crowd of 5 million people for 100,000 tickets, and its rule that an order is confirmed only after the money is captured.
- **Checked while writing (23 December 2026):** the [PostgreSQL `SELECT` documentation](https://www.postgresql.org/docs/current/sql-select.html) for `FOR UPDATE NOWAIT`, and [Stripe's page on cancelling a payment intent](https://docs.stripe.com/api/payment_intents/cancel): once it is cancelled, it makes no further charges, but a payment that is still processing usually can't be cancelled.
- **Checked on 25 December 2026:** Stripe's [metadata](https://docs.stripe.com/api/metadata), with room for the seats of an order, and the [card fingerprint](https://docs.stripe.com/api/cards/object).
- **Tested on PostgreSQL 17:** 480 holds that end at the moment when the buyer pays. With "read first, then write", 19 were paid and released at the same time. With one conditional update, none. Also: repeated confirmations, five clicks on "pay", six accounts with one card, and a retry after a lost reply.
- **My own reasoning:** the computed place, the cursor, the settle-then-release rule, the numbers and the follow-up answers. None of it describes Agoda's real system.
