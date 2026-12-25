# 4. Order orchestration

> **Evidence: a Staff entry linked to Agoda, round not stated.**
>
> - **Best match:** [Hello Interview, order orchestrator service](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda), one Staff entry dated mid-July 2026 by the site, with no extra note. The page's general text asks for coordination of payment, inventory, vendors and customer messages.
> - **What it doesn't say:** the round, the city, the traffic, or how the steps must be ordered. See the [evidence ledger](evidence.md#4-order-orchestration).
> - **Assumed here:** a hotel order as the example, the order of the steps, all numbers and every product name. "Supplier" below means the vendor in the prompt.

**Prompt to practice:** Design a service that completes an order across inventory, payment, an outside supplier and customer messages, and that behaves correctly when only some of the steps succeed.

**The answer in one line:** a saved plan drives each order one step at a time. Before the point of no return we undo; after it we finish.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | Who owns what, what can be undone |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Steps, open orders, stuck orders |
| 5 | 13–16 | 3 min | Core entities | Order, item, step |
| 6 | 16–20 | 4 min | APIs | Order, status, cancel, command |
| 7 | 20–24 | 4 min | Database | Steps, deadlines, outbox |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | One safe step; the pivot |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with a silent supplier |
| 11 | 42–46 | 4 min | Scaling | Shards, slow suppliers |
| 12 | 46–50 | 4 min | Queues and repeats | Why a repeat is harmless |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 2,010 words to say, or 15 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 18 minutes. That leaves about 27 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** Three questions shape this design. Which services already exist, and does each one own its own data? Which steps can we undo for free, and which cost money to undo? And how long may a customer wait before they need an answer? I'll use a hotel booking as the example. Inventory, Payment and Notification are our own services. The hotel supplier is an outside company. A room hold and a card authorization can be undone for free. A confirmed supplier booking may have a cancellation fee. Most orders should finish in under a minute, but a slow supplier may need ten.

**Board:**

- In scope: order of steps, progress, deadlines, undo, repair, cancel.
- Out of scope: how Inventory counts rooms, how Payment talks to banks, search.
- Rule that must never break: a lost reply never causes a second booking or a second charge.

**Decision:** The orchestrator owns the plan and the progress. It never owns rooms or money.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** I'd keep five. The most important word is in number three: progress. An order can be waiting for something outside our control, so "processing" and "we need something from you" are normal states that the customer can see. I'd leave out changing an order after it's confirmed. That's a new order plus a cancellation.

**Board:**

1. Accept an order once, even if the customer clicks twice.
2. Run five steps: reserve the room, authorize the card, mark the room as sold, confirm with the supplier, collect the money.
3. Show true progress at any time, including "processing" and "action needed", and send a message when something changes.
4. When a step fails, either undo the earlier steps or finish the order. Never stop halfway.
5. Let the customer cancel, and let support staff see and repair a stuck order.

**Decision:** Every order must reach a clear end: confirmed, or cancelled with everything undone.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** The main target is about endings, not speed. An order that hangs is worse than an order that fails, because the customer has no room and may have money blocked. So I set a target for how fast orders reach an end, and I treat a stuck order as an incident. The second target is that losing any server costs us time, never an order.

**Board:**

| Property | Target (assumed) |
|---|---|
| Finish | 99% of orders end within 1 minute; 99.9% within 15 minutes |
| Stuck orders | After 15 minutes of waiting for **us**, an order has an owner; none waits for us longer than 24 hours. Waiting for the customer has its own deadline |
| Duplicates | 0 second bookings or charges caused by retries |
| Accepting orders | 99.95% available |
| Restart | Work continues within 1 minute after a worker dies, within 2 minutes after a database server dies |
| Audit | Every step, time and result can be read later |

**Decision:** Reaching a clear end is the main service target. Response time comes second.

## 4. Capacity [08–13 min | 5 min]

**Say:** I'll assume ten million orders a day, or 116 a second, with a tenfold peak of 1,160. Each order has five steps, so about 5,800 steps a second. A step costs six row writes: the step is created and later updated, its command is saved and later marked as sent, the result's message ID is saved, and the order changes. That gives about 39,000 row writes a second. I'd spread them over sixteen database shards.

The more interesting number is how many orders are open at once. If an average order takes 60 seconds, that's about 70,000 open orders at peak, each with a deadline to watch. And if one order in a thousand gets stuck, that's 10,000 a day. So repair must be automatic, and people should see only the difficult ones.

**Board:** 10M orders a day, 10× peak. Per order: 5 steps with 6 row writes each, 4 more for the order itself and its final event, 10 status reads, 60 s from start to end, 8 KB stored. 4 KB per request in, 2 KB per status answer out.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Orders (writes) | 10M ÷ 86,400 | 116/s; peak 1,160/s | Small |
| Status reads | 100M ÷ 86,400 | 1,157/s; peak 11,570/s, or 723/s per shard | The primary answers, so a new order is never "not found" |
| Steps | 1,160 × 5 | 5,800/s | Short transactions |
| Rows written | 1,160 × (5 × 6 + 4) | 39,400/s | 16 shards, about 2,500/s each |
| Open orders | 1,160/s × 60 s | 69,600 | Deadlines kept in the database |
| Storage | 10M × 8 KB × 365 | 80 GB a day; 29 TB a year; 88 TB with 3 copies | Keep 90 days, then archive |
| Network | in: 1,160 × 4 KB; out: 11,570 × 2 KB | 4.6 MB/s (37 Mbit/s); 23 MB/s (185 Mbit/s) | Not a concern |
| Stuck orders | 10M × 0.1% | 10,000 a day | Automatic repair |

**Decision:** Throughput is ordinary. The design effort goes into waiting, deadlines and repair.

## 5. Core entities [13–16 min | 3 min]

**Say:** An order has items, for example a room and an airport transfer. A step is one action for one item: reserve, authorize, mark as sold, confirm, or capture. A step has its own state, a deadline and the key we send to the other service. The order also stores the version of the plan it started with. That matters later, when we change the plan while orders are still open. A message to the customer is not a step. It follows from an event, so it can never block an order.

**Board:**

| Entity | Key | States |
|---|---|---|
| Order | `order_id` | `PROCESSING`, `ACTION_NEEDED`, `CANCELLING`, `NEEDS_REVIEW`; ends as `CONFIRMED` or `CANCELLED` |
| Order item | `order_id, item_no` | Supplier, price, cancellation terms |
| Step | `order_id, step, item_no, attempt` | `PENDING → SUCCEEDED`, `FAILED` or `UNKNOWN` |
| Outgoing command | `command_id` | Built from the step's key |
| Received result | `message_id` | Saved once |

**Decision:** The step is the unit of work and of recovery. If I can recover one step, I can recover an order.

## 6. APIs [16–20 min | 4 min]

**Say:** Creating an order returns 202 at once, because nobody should hold a connection open for a slow supplier. The client then reads the status, or gets a push message. Cancelling is a request, not a delete. If the supplier has already confirmed, a cancellation has a price, and we show that price first. Inside, every command has the same shape: what to do, for which step, before which time, and with which key.

**Board:**

```http
POST /v1/orders                       Idempotency-Key: cart_88
{"items":[{"offer_id":"of_55","type":"ROOM"}],"card_token":"tok_9",
 "expected_total_minor":1200000,"currency":"THB"}
202 {"order_id":"ord_5","status":"PROCESSING"}

GET /v1/orders/ord_5
200 {"status":"ACTION_NEEDED","action":{"type":"NEW_CARD","before":"2027-01-12T18:00:00Z"},
     "steps":[{"step":"CONFIRM","state":"SUCCEEDED"},{"step":"CAPTURE","state":"FAILED"}]}

POST /v1/orders/ord_5/cancellations   Idempotency-Key: c_1
{"accepted_fee_minor":300000}
202 {"status":"CANCELLING"}      409 {"code":"FEE_CHANGED","fee_minor":600000}
```

```json
{"command":"ConfirmBooking","key":"ord_5-room-1","order_id":"ord_5","attempt":1,
 "deadline":"2027-01-09T10:00:30Z","payload":{"offer_id":"of_55"}}
```

**Decision:** Every service must accept a repeated command with the same key and return the first result. That is the entry ticket to this workflow.

## 7. Database [20–24 min | 4 min]

**Say:** PostgreSQL again, because one local transaction must do three things: save the result, move the order forward, and store the next command. If those three were separate, a crash between them would lose the order's place. I partition by order ID, so everything about one order is on one shard. The order ID is calculated from the customer and the key, and it starts with the shard number. So a second click lands on the same shard, where the unique rule catches it. Even in another region after a disaster, it gets the same order ID and the same command keys. The deadline has an index, because finding late steps must be cheap.

**Board:**

```sql
orders(order_id PK, customer_id, idem_key, plan_version, status, version, updated_at,
       UNIQUE (customer_id, idem_key))
order_item(order_id, item_no, supplier_id, offer_id, price_minor, currency,
       free_cancel_until,                         PRIMARY KEY (order_id, item_no))
step(order_id, step, item_no, attempt, state, command_key, external_ref, deadline_at,
       PRIMARY KEY (order_id, step, item_no, attempt))
       -- index (state, deadline_at) for late steps
inbox(message_id PK, order_id, received_at)
outbox(id PK, order_id, destination, payload, published_at)

-- in the supplier link's own database
supplier_call(command_key PK, state, our_ref, result, sent_at)     -- saved as SENDING before the call
```

**Decision:** One order, one shard, one transaction per step. The database is the memory of the workflow; the workers have none.

## 8. Architecture [24–31 min | 7 min]

**Say:** The customer app calls the Order API. In one transaction, the API saves the order, the plan version and the first command. The outbox relay sends that command to the broker. Each service has its own queue, so a slow supplier can't block payments.

Inventory, Payment and the supplier link do the work in their own databases. They send their results to a results topic. The orchestrator reads a result, checks that this order is really waiting for it, and in one transaction saves the new state and the next command. Then it forgets everything. Any worker can take the next step, because the plan is in the database.

The orchestrator has a second job. It looks for steps whose deadline has passed and decides what to do: ask again, look it up, or undo. Those are commands too, so they take the same way through the broker.

Notification listens for the news that a customer must hear: confirmed, cancelled, or "we need a new card". It's outside the plan on purpose. A broken email server must never stop a booking. Support staff use the same API to see an order's steps and to press "retry" or "cancel", so repairs follow the same rules as everything else.

**Board:** diagram 1.

![Order orchestration architecture: order path, broker, owned services and orchestrator](diagrams/04-architecture.png)

[Editable SVG](diagrams/04-architecture.svg)

**Decision:** One coordinator for the steps that involve rooms and money. Plain events for everything that can be late.

## 9. Deep dives [31–37 min | 6 min]

### A. One safe step (3 min)

**Say:** Every step follows the same pattern. We save it as pending, together with its command. The relay sends it, maybe more than once. The other service does the work once, because it knows the key. The result comes back, maybe more than once. We apply it only if the step is still waiting. And before we choose the next step, we lock the order's row. If the customer has cancelled in the meantime, we see it and start to undo. If the cancel comes a moment later, it has to wait for us.

The difficult case is silence. When the deadline passes, the step becomes UNKNOWN. What happens next depends on the owner. For our own services, I send the same command again with the same key. For an outside supplier that has no such keys, I look up the booking by our reference. I never send a new booking while the old one is unknown. That rule must also survive a crash. So the supplier link saves the key as "sending" before it calls. If it dies during the call, the command comes back, and the next worker finds "sending". Then it looks up our reference and doesn't book again. If a supplier offers no lookup at all, a person must check each unknown booking, and I'd raise that cost before we sign the contract.

**Board:**

```sql
-- apply a result, in one transaction
INSERT INTO inbox ... ON CONFLICT DO NOTHING;          -- 0 rows: a repeat, stop
SELECT status FROM orders WHERE order_id = :o FOR UPDATE;   -- a cancel waits here, or came first
UPDATE step SET state = 'SUCCEEDED', external_ref = :ref
 WHERE order_id = :o AND step = 'CONFIRM' AND item_no = 1 AND attempt = 1
   AND state IN ('PENDING','UNKNOWN');   -- 0 rows: SUCCEEDED already = a repeat, stop; undone already = cancel it
-- the locked status decides: PROCESSING -> 'CAPTURE', CANCELLING -> 'CANCEL_SUPPLIER'
INSERT INTO step (... :next_step ...);
INSERT INTO outbox (... the command for it ...);
UPDATE orders SET version = version + 1, updated_at = now() WHERE order_id = :o;
COMMIT;
```

### B. The pivot: undo before it, finish after it (3 min)

**Say:** The pivot is the first step that we can't undo for free. Here it's the supplier's confirmation. The order of the steps follows from that: do everything that's free to undo first, and put the pivot as late as possible. That's why I mark the room as sold before I ask the supplier. If I did it afterwards, a broker outage could let the hold run out, and a guest with a confirmed booking would have no room.

If something fails before the pivot, we go backwards. We void the authorization and put the room back on sale, and nobody has lost anything. If something fails after the pivot, we go forwards. The hotel is expecting a guest, so we try hard to collect the money: again, with a new authorization, or with another card. We cancel the supplier booking only when the last deadline passes, and that deadline must be before the hotel's free-cancellation time.

**Board:**

| Step | Deadline | Clear failure | No answer |
|---|---|---|---|
| 1. Reserve the room, hold for 30 min | 5 s | End; nothing to undo | Send the same key again |
| 2. Authorize the card | 60 s; 15 min if the bank asks the guest | Release the room | Payment settles it and tells us |
| 3. Mark the room as sold | 5 s | The hold has ended: void; nothing is lost | Send the same key again |
| 4. **Confirm with the supplier (pivot)** | 30 s, then look up for 10 min | Void, put the room back on sale | Look up by our reference |
| 5. Collect the money | Before the authorization ends | Retry, authorize again, or ask for a new card | Payment settles it and tells us |

**Decision:** The 30-minute hold only has to cover step 2, and that takes 15 minutes at worst. After step 3, no timer can take the room away.

## 10. Critical flow [37–42 min | 5 min]

**Say:** One order. The API saves it and returns "processing". We reserve the room for thirty minutes and authorize 12,000 baht. Then we mark the room as sold, so no timer can free it any more. All of that can still be undone for free. Now we ask the supplier to confirm, using our own reference. It answers with its number, V-8841. That's the pivot. We save it, collect the money, and mark the order as confirmed.

Now the failure. The supplier doesn't answer for thirty seconds. Maybe it never got the request. Maybe it booked the room and the reply was lost. We mark the step as unknown and look up our reference. If the booking exists, we simply continue. If it's not there, that's still not proof, because our request may be waiting in the supplier's queue. So we cancel that reference first. Once the supplier accepts the cancellation, the booking can't appear later. Only then do we void the card and put the room back on sale. If a supplier can't cancel a booking it hasn't seen, we keep looking until its longest processing time has passed.

**Board:** diagram 2.

![Order sequence with a supplier that does not answer](diagrams/04-sequence.png)

[Editable SVG](diagrams/04-sequence.svg)

**Decision:** Close the door at the supplier before undoing anything on our side.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** Orders don't share data, so I split them by order ID over sixteen shards, and results for one order always go to the same consumer. Workers have no memory, so I add more of them when the results topic falls behind.

Our own services aren't the bottleneck. Suppliers are. At peak we'd have thousands of supplier calls open, and one slow supplier could fill all the slots. So the supplier link gives each supplier its own pool, its own rate limit and its own breaker. When a breaker opens, search stops showing that supplier's rooms as bookable. It's better to hide a room than to accept an order we can't finish.

Watching deadlines is cheap. There are 70,000 open orders over sixteen shards, so each shard looks at an index with about 4,400 rows, once a second.

**Decision:** Split by order. Isolate by supplier. Stop selling what you can't confirm.

## 12. Queues and repeats [46–50 min | 4 min]

**Say:** Commands and results are both delivered at least once. There's no such thing as exactly-once delivery across four services, so each side protects itself. The receiving service remembers the command key. The orchestrator remembers the message ID and checks the expected step.

Order of messages matters only within one order, so results use the order ID as the partition key. If a message can't be processed after five tries, it goes to a dead-letter queue. That queue has an owner and an alert, because each message in it is somebody's booking. After a fix, we send it again through the normal path, and the same checks make that safe.

**Board:**

| Repeat | What makes it harmless |
|---|---|
| The customer clicks twice | `UNIQUE (customer_id, idem_key)` returns the first order |
| A command is sent twice | The service returns its first result for that key. If the supplier link finds only `SENDING`, it looks the booking up |
| A result arrives twice | `inbox` has the message ID already |
| A late result | Accepted while the step is `UNKNOWN`. If the step has already succeeded, it's a repeat. If we've undone it, a cancel or refund step follows |
| Two workers take the same step | The lock on the order lets one go first; the other finds nothing left to do |

**Decision:** Same key for the same attempt. A new attempt, after a clear failure, gets a new key.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** I'd look at failures by asking one question: is there an order that nobody will finish? The table has the main cases.

For signals, the best one is the age of the oldest open order in each state. Averages hide a stuck order; the oldest one doesn't. I'd also watch how often each step fails per supplier, how many orders are waiting for a customer, how many authorizations end within twelve hours without a capture, and the size of the dead-letter queue. I'd page someone when orders after the pivot are older than fifteen minutes, because there we've made a promise to a hotel and to a guest.

**Board:**

| Failure | What happens |
|---|---|
| An orchestrator worker dies in the middle of a step | Nothing was saved, so the message comes back and another worker does it |
| The supplier link dies during a call | `SENDING` was saved before the call, so the next worker looks our reference up and never books again |
| The broker is down | Orders are still accepted and wait in the outbox; steps continue later |
| A supplier is down | Its breaker opens; new orders for it stop; open ones are looked up, then undone |
| An undo step fails | It's a step like any other: saved, retried, visible until it succeeds |
| One database shard fails | Its orders pause for 1–2 minutes, then continue from the saved step |

**Decision:** Undo is also work that can fail. It gets the same states, deadlines and alerts.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** Inside one order, I have strong consistency, because each step is one local transaction. Between services, I have eventual consistency with a plan. For a few seconds, the room is held and the card isn't authorized yet. That's fine, because the plan knows about it. After losing a region, an order can be missing completely. If the customer tries again, it's the same order ID with the same keys. And for the first hour, the supplier link looks up every reference before it books. I don't use one big transaction over all services. The supplier can't take part in it, and our database locks would wait for a hotel's computer.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Orders, steps, outbox | Synchronous standby in a second zone | 0 for a zone loss | 1–2 min per shard |
| Messages in the broker | 3 copies, and a message counts only when at least 2 have it | 0 for a zone loss | Seconds |
| The same data, region lost | Asynchronous copy in a second region | Seconds; we ask Payment and the suppliers for orders that we don't know | 15–30 min |

**Decision:** After a region loss, treat every open step of the last minutes as unknown, and ask the owners before doing anything.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** Each order has a plan saved in a database. One transaction saves the result of a step together with the next command, so a crash never loses an order's place. Each service owns its own data and accepts repeated commands. When a deadline passes, we find out what happened before we act.

My three main decisions are a central coordinator for rooms and money, a pivot that sits as late as possible, and a deadline for every step. The bottleneck is slow suppliers. I isolate each one and stop selling its rooms when it's unhealthy.

The main trade-off is that the coordinator is one more important system. If this were only "save the order and send an email", I'd use simple events and no coordinator. It earns its place because there's money, a room and an outside company in the same order.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to look at orders with two suppliers, or at changing the plan while orders are open?"

**Decision:** End on the rule: undo before the pivot, finish after it.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: the supplier confirmed, but the money can't be collected

**If asked:** "The hotel has confirmed. Now the capture fails. Do you cancel the booking?"

**Answer to speak:** Not yet. We're past the pivot, so I try to finish first. Step one is to be sure that it failed, because it may be unknown. If the bank had a temporary problem, we try again as a new attempt with a new key. If the authorization has ended, we authorize again. If the card is refused, the order moves to "action needed" and we ask the guest for another card. The guest gets a clear deadline, and that deadline is before the hotel's free-cancellation time. If it passes, we cancel the hotel booking, normally for free, tell the guest and close the order. If there's no free cancellation, a person decides, because somebody will pay a fee.

**Deeper explanation:** Example with a free-cancellation limit of 12 January at 18:00:

| Time | State | Action |
|---|---|---|
| 9 Jan 10:00 | Confirmed, capture refused | `ACTION_NEEDED`, message to the guest |
| 10 Jan 10:00 | No new card | Reminder (saved as a deadline, like every other) |
| 12 Jan 12:00 | Our deadline | Cancel at the supplier with the same reference |
| 12 Jan 12:01 | Supplier confirms the cancellation | Put the room back on sale, `CANCELLED`, message to the guest |
| 12 Jan 18:00 | The hotel's limit | Six hours of safety left |

The six hours are there because the supplier may be slow, or down, exactly when we need to cancel. If it's down for longer than that, the fee is ours, not the guest's.

**Trade-off and limits:** For a non-refundable rate there's no safe window. So for those rates I'd collect the money **before** confirming with the supplier. Then a supplier failure costs us a refund, which is cheaper than an unpaid room.

**Likely cross-question:** "So the order of steps can change?" Yes. It's part of the plan and depends on the rate type. The rule stays the same: put the most expensive undo last.

### Follow-up 2: two items, and only one succeeds

**If asked:** "The order has a room and an airport transfer. The room is confirmed, and the transfer fails. What now?"

**Answer to speak:** It depends on what the customer bought. If it was sold as a package, it's all or nothing. If they're separate items in one cart, the customer probably still wants the room. So each order says which rule applies, and we ask at the start, not in the middle of a failure. For a package, I confirm the item that is easy to cancel first and the difficult one last. If the last one fails, I can still cancel the first for free. For separate items, I confirm what I can, collect only for what was confirmed, and tell the customer clearly which part is missing.

**Deeper explanation:** For a package, sort the items by the cost of undoing them:

| Item | Cancellation | Order |
|---|---|---|
| Airport transfer | Free until 24 h before | Confirm first |
| Room, free cancellation | Free for 3 days | Confirm second |
| Non-refundable flight | Never free | Confirm last; this is the pivot |

One authorization covers the whole order. For separate items, capture only the confirmed amount and let the rest go. The rule `captured ≤ authorized` still holds.

**Trade-off and limits:** Confirming one after the other is slower than doing it at the same time. With three suppliers at 5 seconds each, the customer waits 15 seconds. For items with free cancellation, I can confirm them at the same time and keep only the pivot for the end.

**Likely cross-question:** "What if cancelling the first item fails too?" Then it stays an open undo step. It's retried until the supplier accepts, and support sees it. The order stays `CANCELLING`, and the customer reads: "You won't be charged. We're still cancelling the transfer." If there's a fee in the end, it's ours.

### Follow-up 3: the customer cancels in the middle

**If asked:** "The customer presses cancel at the same second that you're waiting for the supplier. What happens?"

**Answer to speak:** The cancel wins the right to stop the plan, but it can't stop a request that's already on its way. So I save "cancel requested" on the order and don't start any new step. The open step must first get an answer. If the supplier says no, we undo and finish. If the supplier says yes, we now have a confirmed booking that nobody wants, so we cancel it under its terms. Before that, we tell the customer if there's a fee. The screen shows "cancelling" during this time. What I'd never do is mark the order as cancelled at once, while a supplier may be about to confirm it.

**Deeper explanation:** Both transactions lock the order's row first, so one of them always waits for the other:

```text
cancel request, one transaction:
  SELECT status FROM orders WHERE order_id = :o FOR UPDATE
  PROCESSING, ACTION_NEEDED or CONFIRMED -> set CANCELLING
  if no step is open: create the first undo step now

supplier's result, one transaction:
  SELECT status FROM orders WHERE order_id = :o FOR UPDATE     -- waits if a cancel is running
  save the result on the step
  PROCESSING -> create the next step      CANCELLING -> create CANCEL_SUPPLIER instead
```

The lock is what makes this safe. If the result only read the status, without the lock, a cancel could commit between that read and the creation of the next step. Then a capture would go out after the customer had cancelled. With the lock, the second transaction always sees what the first one decided.

**Trade-off and limits:** The customer may wait up to ten minutes for a final answer if the supplier is slow. If the rate has free cancellation, we can promise "you won't be charged" immediately, because we know that every outcome is free.

**Likely cross-question:** "And if the money was already collected?" Then the cancellation adds a refund step. Money that has moved is never erased; it moves back as a separate operation.

### Follow-up 4: a new plan while orders are open

**If asked:** "You want to change the order of the steps. There are seventy thousand open orders. How do you deploy?"

**Answer to speak:** Open orders keep the plan they started with. Each order stores its plan version, and the workers know both versions. New orders start with version 8, and old ones finish with version 7. Most orders end within a minute, so after an hour almost none are left on the old plan. I start with one percent of new orders and compare how many reach a good end. If version 8 is worse, I send new orders to version 7 again. Orders that already started on 8 still finish on 8. I remove the old code only when a query shows that no open order uses it.

**Deeper explanation:**

- **Adding a state:** first deploy readers that understand it, then writers that create it. A worker that meets an unknown state must stop and alert, not guess.
- **Changing the database:** add the new column, fill it, use it, and remove the old one later. Each of these is a separate deployment.
- **Fixing a bug in version 7:** if the bug could harm open orders, deploy a corrected version 7 as well. Don't move open orders to 8; their steps may not match.
- **Cancelling later:** a confirmed order can be cancelled months from now, when version 7 is gone. So cancelling isn't part of version 7. It's its own small plan, and it only reads what really happened: the supplier's number and the captured amount.
- **Test:** keep the message history of real orders with private data removed, and replay it against the new version before release.

**Trade-off and limits:** Two versions in the code at the same time is extra work. A limit of two versions, and a date for removing the old one, keeps it under control.

**Likely cross-question:** "What about orders that wait for days?" An order waiting for a new card may stay on version 7 for three days. That's fine. If it had to change, I'd write a one-time conversion for that single state and test it like any migration.

### Follow-up 5: why not events only, or a workflow product?

**If asked:** "Why build this? You could let services react to each other's events, or use something like Temporal."

**Answer to speak:** With events only, each service reacts to the one before it, and nobody owns the whole order. That works for two or three steps. Here, the questions "where is order five?" and "who undoes it?" need one place that knows. A workflow product is a serious option. It gives timers, retries and history without building them. I'd choose it if several teams need long workflows. I'd build it on our database if this is the only one, because the pattern is small: a table of steps, an outbox and a deadline check. What I wouldn't do is a two-phase commit, because an outside supplier can't take part in it.

**Deeper explanation:**

| Option | Good | Cost |
|---|---|---|
| Events only | Loose coupling, no central part | Nobody sees the whole order; undo logic is spread over all services |
| Own coordinator | Full control; uses the database we already run | We build timers, versions and support tools |
| Workflow product | Timers, history, versions, a screen for operators | A new system to run or pay for; workflow code has strict rules |
| Two-phase commit | Looks simple | Locks held during a supplier's call; suppliers don't support it |

A quick test: 50 million steps a day. A service that charges per step is easy to compare. Multiply its price by 50 million before the first meeting.

**Trade-off and limits:** Even with a product, the difficult parts remain ours: which step is the pivot, what each deadline is, and how to look up a supplier booking.

**Likely cross-question:** "Isn't the coordinator a single point of failure?" It's a service with many workers and a replicated database. If it stops, open orders wait and nothing is lost. The bigger danger is that it slowly collects business logic from other teams. I'd keep it to sequence, deadlines and undo.

### Follow-up 6: a supplier is down for two hours

**If asked:** "Your biggest supplier goes down for two hours on a busy evening. Tell me what happens to its orders."

**Answer to speak:** The first minute decides everything. If we keep accepting orders for it, we collect a hundred thousand that we can't confirm. So the breaker opens after about a minute of failures. Search then marks its rooms as not bookable. What's left are the orders that were already open. For those, the confirm step is unknown, so we look them up for ten minutes. When that fails, we still can't be sure, so we tell the guest honestly and offer similar rooms. When the supplier returns, we look up every unknown reference first. Bookings that exist and are still wanted are completed. The others are cancelled. Only then do we open sales again, slowly.

**Deeper explanation:** Suppose this supplier gets 5% of 300 orders a second, which is 15 a second:

| | Breaker after 1 minute | No breaker |
|---|---|---|
| Orders without an answer | 15 × 60 = 900 | 15 × 7,200 = 108,000 |
| Time to look them up at 50/s afterwards | 18 seconds | 36 minutes |
| Blocked customer money at 12,000 baht each | 10.8M baht | 1,296M baht |

The room stays marked as sold while the step is unknown, so nobody else can get it. If a guest takes another room, the old order is marked CANCELLING, and its reference is cancelled when the supplier is back.

**Trade-off and limits:** A breaker that is too nervous costs sales. I'd open it on a clear signal, such as half of at least 50 calls failing within a minute, and test with a few real lookups before closing it.

**Likely cross-question:** "Do you void the card during the outage?" After ten minutes, yes, if the guest chooses another room. That's the one exception to "close the door at the supplier first", and the business decides it. We accept a small risk: if the old booking did exist, we cancel it when the supplier returns, possibly with a fee.

## Sources and provenance

- **Prompt evidence:** the entry linked at the top, read on 23 December 2026 in an authorized browser session. It has no candidate note, so everything beyond "coordinate payment, inventory, vendors and messages" is this answer's choice. See the [evidence ledger](evidence.md#4-order-orchestration).
- **Already in this playbook:** [the payments and orchestration chapter](../08-round3-payments-and-orchestration.md) and [the orchestration walkthrough](../individual-solutions/round3/03-order-orchestration-service.md). This answer keeps their traffic assumption of 10 million orders a day, supplier confirmation as the pivot, and the retry-key rule.
- **Technical background from the playbook's index, not re-read for this answer:** the [saga](https://microservices.io/patterns/data/saga.html) and [transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html) patterns.
- **Tested:** I simulated 60,000 whole orders with crashes, repeated and late messages, broker outages of up to an hour, lost replies, slow suppliers and customers who cancel. All of them ended either as confirmed (one booking, money collected, room sold) or as cancelled (no booking, no money, room free). Without the saved `SENDING`, 712 of 20,000 orders were booked twice. With the room marked as sold only after the supplier's yes, 11 guests lost a confirmed room. The simulation crashes far more often than real life, so read these numbers as proof that the rules matter, not as rates. On PostgreSQL 17, a cancel and a result at the same moment always left exactly one next step.
- **My own reasoning:** the rule for ordering the steps, cancelling the reference before undoing, the deadlines, the outage calculation and the follow-up answers. None of it describes Agoda's real system.
